from __future__ import annotations
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import ORJSONResponse
from pydantic import BaseModel
from typing import Optional, Dict, Any
from datetime import datetime, timedelta, timezone
import random

from database.connection import get_db

KST = timezone(timedelta(hours=9))
UTC = timezone.utc
router = APIRouter()

class EnhanceAttempt(BaseModel):
    guild_id: int
    user_id: int
    username: Optional[str] = None

class ResetPayload(BaseModel):
    guild_id: int
    user_id: Optional[int] = None
    hard: bool = False

COOLDOWN = timedelta(minutes=1)
EXTRA_PENALTY = timedelta(minutes=10)
MAX_LEVEL = 36
ESTHER_LABEL = "에스더"

# 가호: 7회마다
GAHO_THRESHOLD = 7

# 가호 추첨 가중치(퍼센트) — 합계 100
GAHO_WEIGHTS = [
    ("cooldown_plus_10m", 18.0),
    ("level_plus_1",      10.0),
    ("extra_try_once",    15.0),
    ("level_minus_1",     10.0),
    ("pity_plus_20",      20.0),
    ("safe_down",          7.0),
    ("safe_destroy",       5.0),
    ("level_plus_2",       2.5),
    ("level_minus_2",      2.5),
    ("gaho_plus_3",       10.0),
]

# ===== 확률표 =====
RATES: Dict[int, Dict[str, float]] = {
    1:  {"succ": 80.0, "des": 0.0, "down": 0.0, "pity": 12.0},
    2:  {"succ": 75.0, "des": 0.0, "down": 0.0, "pity": 12.0},
    3:  {"succ": 65.0, "des": 0.0, "down": 1.0, "pity": 7.0},
    4:  {"succ": 50.0, "des": 0.0, "down": 1.0, "pity": 7.0},
    5:  {"succ": 40.0, "des": 0.0, "down": 2.0, "pity": 7.0},
    6:  {"succ": 30.0, "des": 0.0, "down": 2.0, "pity": 7.0},
    7:  {"succ": 20.0, "des": 0.0, "down": 2.0, "pity": 7.0},
    8:  {"succ": 18.0, "des": 0.0, "down": 3.0, "pity": 7.0},
    9:  {"succ": 15.0, "des": 0.0, "down": 3.0, "pity": 7.0},

    10: {"succ": 14.0, "des": 0.5, "down": 3.5, "pity": 4.5},
    11: {"succ": 12.0, "des": 0.5, "down": 3.5, "pity": 4.5},
    12: {"succ": 10.0, "des": 0.5, "down": 3.5, "pity": 4.5},
    13: {"succ":  8.5, "des": 0.5, "down": 4.0, "pity": 4.5},
    14: {"succ":  8.5, "des": 0.5, "down": 4.0, "pity": 4.5},
    15: {"succ":  7.0, "des": 0.5, "down": 4.5, "pity": 4.0},
    16: {"succ":  6.0, "des": 0.5, "down": 5.0, "pity": 4.0},
    17: {"succ":  5.0, "des": 0.5, "down": 5.0, "pity": 4.0},
    18: {"succ":  4.5, "des": 0.5, "down": 5.0, "pity": 4.0},
    19: {"succ":  3.0, "des": 0.5, "down": 5.5, "pity": 4.0},

    20: {"succ":  2.5, "des": 0.5, "down": 5.5, "pity": 3.5},
    21: {"succ":  2.0, "des": 1.0, "down": 6.0, "pity": 3.5},
    22: {"succ":  1.8, "des": 1.0, "down": 6.0, "pity": 3.5},
    23: {"succ":  1.2, "des": 1.0, "down": 6.0, "pity": 3.5},
    24: {"succ":  1.0, "des": 1.0, "down": 6.5, "pity": 3.5},
    25: {"succ":  0.5, "des": 1.0, "down": 6.5, "pity": 3.0},

    26: {"succ":  2.0, "des": 1.1, "down": 8.0,  "pity": 3.0},
    27: {"succ":  1.8, "des": 1.2, "down": 8.0,  "pity": 3.0},
    28: {"succ":  1.6, "des": 1.3, "down": 9.0,  "pity": 3.0},
    29: {"succ":  1.5, "des": 1.4, "down": 9.0,  "pity": 3.0},
    30: {"succ":  1.3, "des": 1.5, "down": 10.0, "pity": 3.0},
    31: {"succ":  1.2, "des": 1.6, "down": 10.0, "pity": 3.0},
    32: {"succ":  1.1, "des": 1.7, "down": 12.0, "pity": 3.0},
    33: {"succ":  1.0, "des": 1.8, "down": 12.0, "pity": 3.0},
    34: {"succ":  0.9, "des": 1.9, "down": 14.0, "pity": 3.0},
    35: {"succ":  0.8, "des": 2.0, "down": 14.0, "pity": 3.0},
    36: {"succ":  0.5, "des": 2.0, "down": 15.0, "pity": 3.0},
}

ESTHER_EX_LABELS: Dict[int, str] = {
    26: "에스더",
    27: "에스더 + 1",
    28: "에스더 + 2",
    29: "에스더 + 3",
    30: "에스더 + 4",
    31: "에스더 + 5",
    32: "에스더 + 6",
    33: "에스더 + 6 (엘라)",
    34: "에스더 + 7 (엘라)",
    35: "에스더 + 8 (엘라)",
    36: "에스더 + 8 (엘라 × 2)",
}

def _level_label(level: int) -> str:
    if level >= 26:
        return ESTHER_EX_LABELS.get(level, "에스더")
    return f"{level}강"

def _now_utc() -> datetime:
    return datetime.now(UTC)

def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if not dt:
        return None
    if isinstance(dt, str):
        try:
            if dt.endswith("Z"):
                dt = dt.replace("Z", "+00:00")
            dt = datetime.fromisoformat(dt)
        except Exception:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)

def _cooldown_until(last_attempt: Optional[datetime], penalty_until: Optional[datetime]) -> Optional[datetime]:
    la = _to_utc(last_attempt)
    pu = _to_utc(penalty_until)
    t1 = (la + COOLDOWN) if la else None
    if t1 and pu:
        return max(t1, pu)
    return t1 or pu

def _cooldown_remain(last_attempt: Optional[datetime], penalty_until: Optional[datetime]) -> int:
    until = _cooldown_until(last_attempt, penalty_until)
    if not until:
        return 0
    remain = until - _now_utc()
    return max(0, int(remain.total_seconds()))

def _get_or_init_state(guild_id: int, user_id: int, username: Optional[str]) -> Dict[str, Any]:
    with get_db() as db:
        rows = db.execute(
            "SELECT guild_id, user_id, username, level, pity, last_attempt, "
            "gaho_count, gaho_ready, cooldown_penalty_until, gaho_extra_try, gaho_shield, gaho_down_shield "
            "FROM enhance_state WHERE guild_id=? AND user_id=? LIMIT 1",
            (guild_id, user_id),
        )
        if rows:
            st = rows[0]
            if username and (st.get("username") or "") != (username[:100]):
                db.execute(
                    "UPDATE enhance_state SET username=? WHERE guild_id=? AND user_id=?",
                    (username[:100], guild_id, user_id),
                )
                db.commit()
            st.setdefault("gaho_shield", 0)
            st.setdefault("gaho_down_shield", 0)
            return st

        db.execute(
            "INSERT INTO enhance_state (guild_id, user_id, username, level, pity, gaho_count, gaho_ready, gaho_extra_try, gaho_shield, gaho_down_shield) "
            "VALUES (?, ?, ?, 1, 0, 0, 0, 0, 0, 0)",
            (guild_id, user_id, (username or "")[:100]),
        )
        db.commit()
        return {
            "guild_id": guild_id,
            "user_id": user_id,
            "username": (username or "")[:100],
            "level": 1,
            "pity": 0.0,
            "last_attempt": None,
            "gaho_count": 0,
            "gaho_ready": 0,
            "cooldown_penalty_until": None,
            "gaho_extra_try": 0,
            "gaho_shield": 0,
            "gaho_down_shield": 0,
        }

def _rates_for_level(level: int) -> Dict[str, float]:
    base = RATES.get(level) or {"succ": 1.0, "des": 5.0, "down": 10.0, "pity": 2.0}
    succ = float(base["succ"])
    des = float(base["des"])
    # 실하락 = down - down/3 = down*2/3
    down_raw = float(base["down"])
    down = max(0.0, down_raw - (down_raw / 3.0))
    fail = max(0.0, 100.0 - (succ + des + down))
    return {
        "success": succ,
        "destroy": des,
        "down": down,
        "fail": fail,
        "pity_gain": float(base["pity"]),
    }

def _effective_rates(level: int, pity: float) -> Dict[str, float]:
    if level >= MAX_LEVEL:
        return {"success": 0.0, "destroy": 0.0, "down": 0.0, "fail": 0.0, "pity_gain": 0.0}
    if pity >= 100.0:
        return {"success": 100.0, "destroy": 0.0, "down": 0.0, "fail": 0.0, "pity_gain": 0.0}
    return _rates_for_level(level)

def _weighted_choice(weight_pairs):
    r = random.random() * sum(w for _, w in weight_pairs)
    acc = 0.0
    for key, w in weight_pairs:
        acc += w
        if r < acc:
            return key, w
    return weight_pairs[-1][0], weight_pairs[-1][1]

@router.get("/state")
async def get_state(guild_id: int, user_id: int):
    st = _get_or_init_state(guild_id, user_id, None)
    level = int(st["level"]); pity = float(st["pity"])
    cd_remain = _cooldown_remain(st.get("last_attempt"), st.get("cooldown_penalty_until"))
    return ORJSONResponse({
        "guild_id": guild_id,
        "user_id": user_id,
        "username": st.get("username"),
        "level": level,
        "level_label": _level_label(level),
        "pity": pity,
        "cooldown_remain_sec": cd_remain,
        "max_level_label": ESTHER_LABEL,
        "current_rates": _effective_rates(level, pity),
        "gaho": {
            "ready": bool(st.get("gaho_ready")),
            "count": int(st.get("gaho_count") or 0),
            "shield": int(st.get("gaho_shield") or 0),
            "down_shield": int(st.get("gaho_down_shield") or 0),
        },
    })

@router.post("/try") #강화 시도
async def enhance_try(payload: EnhanceAttempt):
    guild_id = payload.guild_id
    user_id = payload.user_id
    username = (payload.username or "").strip() or None

    st = _get_or_init_state(guild_id, user_id, username)
    if st["level"] >= MAX_LEVEL:
        return ORJSONResponse({
            "ok": True,
            "outcome": "already_max",
            "message": f"이미 {ESTHER_LABEL}입니다.",
            "state": {
                "level": st["level"],
                "level_label": _level_label(st["level"]),
                "pity": float(st["pity"]),
                "cooldown_remain_sec": 0,
            },
            "gaho": {
                "ready": bool(st.get("gaho_ready")),
                "count": int(st.get("gaho_count") or 0),
                "shield": int(st.get("gaho_shield") or 0),
                "down_shield": int(st.get("gaho_down_shield") or 0),
            },
        })

    now_utc = _now_utc()
    extra_try_flag = int(st.get("gaho_extra_try") or 0) > 0
    remain = _cooldown_remain(st.get("last_attempt"), st.get("cooldown_penalty_until"))
    used_extra_try = extra_try_flag and (remain > 0)
    if remain > 0 and not extra_try_flag:
        raise HTTPException(status_code=429, detail={"message": "강화 대기 중입니다.", "cooldown_remain_sec": remain})

    cur_level: int = int(st["level"])
    pity: float = float(st["pity"])
    shield: int = int(st.get("gaho_shield") or 0)
    down_shield: int = int(st.get("gaho_down_shield") or 0)
    rates_before = _effective_rates(cur_level, pity)

    if pity >= 100.0:
        new_level = min(MAX_LEVEL, cur_level + 1)
        pity_after = max(0.0, pity - 100.0)
        outcome = "pity_forced"
        roll = -1.0
        # 가호 카운트
        new_gaho_count = (int(st.get("gaho_count") or 0) + 1)
        became_ready = new_gaho_count >= GAHO_THRESHOLD

        with get_db() as db:
            db.execute(
                "UPDATE enhance_state "
                "SET level=?, pity=?, last_attempt=?, username=COALESCE(?, username), "
                "gaho_count=?, gaho_ready=?, gaho_extra_try=? "
                "WHERE guild_id=? AND user_id=?",
                (
                    new_level, pity_after, now_utc, (username[:100] if username else None),
                    (0 if became_ready else new_gaho_count),
                    (1 if became_ready else 0),
                    (0 if used_extra_try else int(st.get('gaho_extra_try') or 0)),
                    guild_id, user_id,
                ),
            )
            db.execute(
                "INSERT INTO enhance_log (guild_id,user_id,before_level,after_level,pity_before,pity_after,outcome,roll) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (guild_id, user_id, cur_level, new_level, pity, pity_after, outcome, roll),
            )
            db.commit()

        rates_after = _effective_rates(new_level, pity_after)
        return ORJSONResponse({
            "ok": True,
            "outcome": outcome,
            "roll": roll,
            "rates_before": rates_before,
            "rates_after": rates_after,
            "state": {
                "level": new_level,
                "level_label": _level_label(new_level),
                "pity": pity_after,
                "cooldown_remain_sec": int(COOLDOWN.total_seconds()),
            },
            "gaho": {
                "ready": bool(became_ready),
                "count": 0 if became_ready else new_gaho_count,
                "shield": shield,
                "down_shield": down_shield,
            },
        })

    # 기본 확률 시도
    base = RATES.get(cur_level) or {"succ": 1.0, "des": 5.0, "down": 10.0, "pity": 2.0}
    succ = float(base["succ"]); des = float(base["des"])
    # down에서 1/3만큼 차감
    down_raw = float(base["down"]); down = max(0.0, down_raw - (down_raw / 3.0))
    pity_gain = float(base["pity"])
    fail = max(0.0, 100.0 - (succ + des + down))

    roll = random.random() * 100.0
    outcome = "fail"
    lvl_after = cur_level
    pity_after = pity
    destroy_reset = False
    destroy_prevented = False
    shield_after = shield

    boundary_succ = succ
    boundary_des = succ + des
    boundary_down = succ + des + down

    if roll < boundary_succ:
        outcome = "success"
        lvl_after = min(MAX_LEVEL, cur_level + 1)
        pity_after = 0.0
    elif roll < boundary_des:
        # 파괴: 방지권이 있으면 무효처리
        if shield > 0:
            outcome = "destroy_prevented"
            lvl_after = cur_level
            pity_after = pity  # 무효
            destroy_reset = False
            destroy_prevented = True
            shield_after = shield - 1
        else:
            outcome = "destroy"
            lvl_after = 1
            pity_after = 0.0
            destroy_reset = True
    elif roll < boundary_down:
        # 하락 방지권이 있으면 무효
        if down_shield > 0:
            outcome = "down_prevented"
            lvl_after = cur_level
            pity_after = min(100.0, pity + pity_gain)
            down_shield -= 1
        else:
            outcome = "down"
            lvl_after = max(1, cur_level - 1)
            pity_after = min(100.0, pity + pity_gain)
    else:
        outcome = "fail"
        lvl_after = cur_level
        pity_after = min(100.0, pity + pity_gain)

    # 가호 카운트 체크
    new_gaho_count = (int(st.get("gaho_count") or 0) + 1)
    became_ready = new_gaho_count >= GAHO_THRESHOLD

    with get_db() as db:
        db.execute(
            "UPDATE enhance_state "
            "SET level=?, pity=?, last_attempt=?, username=COALESCE(?, username), "
            "gaho_count=?, gaho_ready=?, gaho_extra_try=?, gaho_shield=?, gaho_down_shield=? "
            "WHERE guild_id=? AND user_id=?",
            (
                lvl_after, pity_after, now_utc, (username[:100] if username else None),
                (0 if became_ready else new_gaho_count),
                (1 if became_ready else 0),
                (0 if used_extra_try else int(st.get('gaho_extra_try') or 0)),
                shield_after,
                down_shield,
                guild_id, user_id,
            ),
        )
        db.execute(
            "INSERT INTO enhance_log (guild_id,user_id,before_level,after_level,pity_before,pity_after,outcome,roll) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (guild_id, user_id, cur_level, lvl_after, pity, pity_after, outcome, round(roll, 3)),
        )
        db.commit()

    rates_after = _effective_rates(lvl_after, pity_after)

    return ORJSONResponse({
        "ok": True,
        "outcome": outcome,
        "destroy_prevented": destroy_prevented,
        "down_prevented": (outcome == "down_prevented"),
        "roll": round(roll, 3),
        "rates_before": rates_before,
        "rates_after": rates_after,
        "state": {
            "level": lvl_after,
            "level_label": _level_label(lvl_after),
            "pity": pity_after,
            "cooldown_remain_sec": int(COOLDOWN.total_seconds()),
            "max_level_label": ESTHER_LABEL,
        },
        "destroy_reset": destroy_reset,
        "gaho": {
            "ready": bool(became_ready),
            "count": 0 if became_ready else new_gaho_count,
            "shield": shield_after,
            "down_shield": down_shield,
        },
    })

@router.get("/next_rates")
async def get_next_rates(guild_id: int, user_id: int):
    st = _get_or_init_state(guild_id, user_id, None)
    level = int(st["level"]); pity = float(st["pity"])

    if level >= MAX_LEVEL:
        return ORJSONResponse({
            "already_max": True,
            "level": level,
            "level_label": _level_label(level),
            "pity": pity,
        })

    rates = _effective_rates(level, pity)
    rates.update({
        "level": level,
        "level_label": _level_label(level),
        "pity": pity,
    })
    return ORJSONResponse(rates)

@router.get("/rates")
async def get_rates(level: int = Query(..., ge=1, le=MAX_LEVEL-1)):
    if level >= MAX_LEVEL:
        return ORJSONResponse({
            "already_max": True,
            "level": level,
            "level_label": _level_label(level),
        })
    return ORJSONResponse(_rates_for_level(level))

@router.get("/gaho/state")
async def gaho_state(guild_id: int, user_id: int):
    st = _get_or_init_state(guild_id, user_id, None)
    return ORJSONResponse({
        "ready": bool(st.get("gaho_ready")),
        "count": int(st.get("gaho_count") or 0),
        "shield": int(st.get("gaho_shield") or 0),
        "down_shield": int(st.get("gaho_down_shield") or 0),
    })

@router.post("/gaho/skip")
async def gaho_skip(payload: EnhanceAttempt):
    st = _get_or_init_state(payload.guild_id, payload.user_id, payload.username)
    if not st.get("gaho_ready"):
        raise HTTPException(status_code=400, detail="가호를 사용할 수 있는 상태가 아닙니다.")
    with get_db() as db:
        db.execute(
            "UPDATE enhance_state SET gaho_ready=0, gaho_count=0 WHERE guild_id=? AND user_id=?",
            (payload.guild_id, payload.user_id),
        )
        db.commit()
    return ORJSONResponse({"ok": True, "skipped": True})

@router.post("/gaho/draw")
async def gaho_draw(payload: EnhanceAttempt):
    guild_id = payload.guild_id; user_id = payload.user_id
    st = _get_or_init_state(guild_id, user_id, payload.username)
    if not st.get("gaho_ready"):
        raise HTTPException(status_code=400, detail="가호를 사용할 수 있는 상태가 아닙니다.")

    effect_key, weight = _weighted_choice(GAHO_WEIGHTS)
    level = int(st["level"]); pity = float(st["pity"])
    extra_try = int(st.get("gaho_extra_try") or 0)
    penalty_until = st.get("cooldown_penalty_until")
    shield = int(st.get("gaho_shield") or 0)
    down_shield = int(st.get("gaho_down_shield") or 0)

    now_utc = _now_utc()
    applied: Dict[str, Any] = {}
    next_gaho_count = 0

    if effect_key == "cooldown_plus_10m":
        applied = {"type": effect_key, "desc": "10분 쿨타임 증가"}
        penalty_until = max(_cooldown_until(st.get("last_attempt"), penalty_until) or now_utc, now_utc) + EXTRA_PENALTY

    elif effect_key == "level_plus_1":
        applied = {"type": effect_key, "desc": "1강 증가"}
        level = min(MAX_LEVEL, level + 1)

    elif effect_key == "level_plus_2":
        applied = {"type": effect_key, "desc": "2강 증가"}
        level = min(MAX_LEVEL, level + 2)

    elif effect_key == "extra_try_once":
        applied = {"type": effect_key, "desc": "바로 한 번 더 기회"}
        extra_try = 1

    elif effect_key == "level_minus_1":
        if level == 1:
            applied = {"type": effect_key, "desc": "정말 아쉽게도 더이상 낮아질 구간이 없어 -1강은 하지 않았어요. 파이팅!"}
        else:
            applied = {"type": effect_key, "desc": "1강 하락"}
            level = max(1, level - 1)

    elif effect_key == "level_minus_2":
        if level == 1:
            applied = {"type": effect_key, "desc": "정말 아쉽게도 더이상 낮아질 구간이 없어 -2강은 하지 않았어요. 파이팅!"}
        else:
            applied = {"type": effect_key, "desc": "2강 하락"}
            level = 1 if level == 2 else max(1, level - 2)

    elif effect_key == "pity_plus_20":
        applied = {"type": effect_key, "desc": "장기백 +20"}
        pity = min(100.0, pity + 20.0)

    elif effect_key == "safe_destroy":
        applied = {"type": effect_key, "desc": "파괴 방지권 +1 (스택)"}
        shield += 1

    elif effect_key == "safe_down":
        applied = {"type": effect_key, "desc": "하락 방지권 +1 (스택)"}
        down_shield += 1

    elif effect_key == "gaho_plus_3":
        applied = {"type": effect_key, "desc": "가호 스택 +3"}
        # 임계값(GAHO_THRESHOLD=7) 직전까지는 문제없으나, UX상 과도한 선지급 방지하려면 min 사용 가능
        next_gaho_count = min(GAHO_THRESHOLD - 1, 3)

    with get_db() as db:
        db.execute(
            "UPDATE enhance_state "
            "SET level=?, pity=?, gaho_ready=0, gaho_count=?, gaho_extra_try=?, cooldown_penalty_until=?, "
            "gaho_shield=?, gaho_down_shield=?, username=COALESCE(?, username) "
            "WHERE guild_id=? AND user_id=?",
            (
                level, pity, next_gaho_count, extra_try, penalty_until,
                shield, down_shield, (payload.username[:100] if payload.username else None),
                guild_id, user_id
            ),
        )
        db.execute(
            "INSERT INTO enhance_gaho_log (guild_id,user_id,effect,weight) VALUES (?,?,?,?)",
            (guild_id, user_id, effect_key, weight),
        )
        db.commit()

    return ORJSONResponse({
        "ok": True,
        "effect": applied,
        "state": {
            "level": level,
            "level_label": _level_label(level),
            "pity": pity,
            "cooldown_remain_sec": _cooldown_remain(st.get("last_attempt"), penalty_until),
            "gaho_count": next_gaho_count,
            "gaho_shield": shield,
            "gaho_down_shield": down_shield,
        }
    })


@router.get("/leaderboard")
async def enhance_leaderboard(
    guild_id: int,
    mode: str = Query("level", pattern="^(level|success)$"),
    limit: int = Query(20, ge=1, le=50),
):
    with get_db() as db:
        if mode == "level":
            rows = db.execute(
                """
                SELECT user_id,
                       COALESCE(username, CAST(user_id AS CHAR)) AS username,
                       level,
                       pity
                  FROM enhance_state
                 WHERE guild_id = ?
                 ORDER BY level DESC, pity DESC, user_id ASC
                 LIMIT ?
                """,
                (guild_id, limit),
            ) or []
            return ORJSONResponse([
                {"user_id": r["user_id"], "username": r["username"], "level": r["level"], "pity": float(r["pity"])}
                for r in rows
            ])

        rows = db.execute(
            """
            SELECT l.user_id,
                   COALESCE(MAX(s.username), CAST(l.user_id AS CHAR)) AS username,
                   SUM(CASE WHEN l.outcome IN ('success','pity_forced') THEN 1 ELSE 0 END) AS success_count
              FROM enhance_log l
              LEFT JOIN enhance_state s
                     ON s.guild_id = l.guild_id AND s.user_id = l.user_id
             WHERE l.guild_id = ?
             GROUP BY l.user_id
             ORDER BY success_count DESC, l.user_id ASC
             LIMIT ?
            """,
            (guild_id, limit),
        ) or []
        return ORJSONResponse([
            {"user_id": r["user_id"], "username": r["username"], "success_count": int(r["success_count"] or 0)}
            for r in rows
        ])

@router.post("/reset")
async def reset_states(payload: ResetPayload):
    guild_id = payload.guild_id
    user_id = payload.user_id
    hard = bool(payload.hard)

    with get_db() as db:
        if user_id is not None:
            if hard:
                db.execute("DELETE FROM enhance_state WHERE guild_id=? AND user_id=?", (guild_id, user_id))
                db.execute(
                    "INSERT INTO enhance_state (guild_id, user_id, username, level, pity, gaho_count, gaho_ready, gaho_extra_try, gaho_shield, gaho_down_shield) "
                    "VALUES (?, ?, '', 1, 0, 0, 0, 0, 0, 0)",
                    (guild_id, user_id),
                )
            else:
                db.execute(
                    "UPDATE enhance_state "
                    "SET level=1, pity=0, last_attempt=NULL, gaho_count=0, gaho_ready=0, gaho_extra_try=0, cooldown_penalty_until=NULL, "
                    "gaho_shield=0, gaho_down_shield=0 "
                    "WHERE guild_id=? AND user_id=?",
                    (guild_id, user_id),
                )
        else:
            if hard:
                db.execute("DELETE FROM enhance_state WHERE guild_id=?", (guild_id,))
            else:
                db.execute(
                    "UPDATE enhance_state "
                    "SET level=1, pity=0, last_attempt=NULL, gaho_count=0, gaho_ready=0, gaho_extra_try=0, cooldown_penalty_until=NULL, "
                    "gaho_shield=0, gaho_down_shield=0 "
                    "WHERE guild_id=?",
                    (guild_id,),
                )
        db.commit()

    return ORJSONResponse({"ok": True, "guild_id": guild_id, "user_id": user_id, "hard": hard})
