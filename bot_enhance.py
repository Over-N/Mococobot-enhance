from __future__ import annotations
import discord
from discord.ext import commands
from core.http_client import http_client
from typing import Optional, Tuple

COLOR_PRIMARY = discord.Color.gold()
COLOR_OK = discord.Color.green()
COLOR_WARN = discord.Color.orange()
COLOR_ERR = discord.Color.red()

EMO_HAMMER = "⚒️"
EMO_DIAMOND = "💎"
EMO_SPARK = "✨"
EMO_FIRE = "🔥"
EMO_DOWN = "🔻"
EMO_SHIELD = "🛡️"
EMO_HOURGLASS = "⏳"
EMO_TROPHY = "🏆"
EMO_CRYSTAL_BALL = "🔮"
EMO_SCROLL = "📜"
EMO_LOCK = "🔒"

def _fmt_secs(secs: int) -> str:
    secs = max(0, int(secs))
    m, s = divmod(secs, 60)
    h, m = divmod(m, 60)
    if h: return f"{h}시간 {m}분 {s}초"
    if m: return f"{m}분 {s}초"
    return f"{s}초"

def _fmt_rates(r: dict | None) -> str | None:
    if not r:
        return None
    try:
        s = r.get("success"); d = r.get("destroy"); dn = r.get("down"); f = r.get("fail")
        parts = []
        if isinstance(s, (int, float)): parts.append(f"성공 **{s:.1f}%**")
        if isinstance(d, (int, float)): parts.append(f"파괴 **{d:.1f}%**")
        if isinstance(dn,(int, float)): parts.append(f"하락 **{dn:.1f}%**")
        if isinstance(f, (int, float)): parts.append(f"실패 **{f:.1f}%**")
        return " · ".join(parts) if parts else None
    except Exception:
        return None

def _gaho_stack_text(gaho: dict | None) -> str:
    if not isinstance(gaho, dict):
        return "0/7"
    ready = bool(gaho.get("ready"))
    cnt = int(gaho.get("count") or 0)
    cur = 7 if ready else max(0, min(7, cnt))
    return f"{cur}/7"

def _gaho_stack_text_from_count(cnt: int) -> str:
    try:
        c = int(cnt)
    except Exception:
        c = 0
    return f"{max(0, min(7, c))}/7"

def _level_icon_url(level: int) -> str:
    if level >= 26: return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_10_81.png"
    if level >= 25: return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_105.png"
    if level >= 23: return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_104.png"
    if level >= 20: return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_103.png"
    if level >= 17: return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_102.png"
    if level >= 14: return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_101.png"
    if level >= 11: return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_100.png"
    if level >= 9:  return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_99.png"
    if level >= 5:  return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_98.png"
    if level >= 3:  return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_97.png"
    return "https://cdn-lostark.game.onstove.com/efui_iconatlas/use/use_12_96.png"

def _set_author_with_pity(embed: discord.Embed, level_label: str, level: int, pity_pct: float) -> None:
    try:
        embed.set_author(
            name=f"{level_label} · 장기백 {pity_pct:.0f}%",
            icon_url=_level_icon_url(int(level)),
        )
    except Exception:
        pass

def _outcome_color(outcome: str) -> discord.Color:
    return {
        "success": COLOR_OK,
        "pity_forced": COLOR_OK,
        "fail": COLOR_WARN,
        "down": COLOR_WARN,
        "destroy": COLOR_ERR,
        "already_max": COLOR_PRIMARY,
        "destroy_prevented": COLOR_OK,
        "down_prevented": COLOR_OK,
    }.get(outcome, COLOR_PRIMARY)

def _outcome_title(outcome: str) -> str:
    return {
        "success": "✨ 강화 성공!",
        "pity_forced": "💎 장기백 확정 성공!",
        "fail": "🛡️ 강화 실패",
        "down": "🔻 등급 하락",
        "destroy": "🔥 장비 파괴",
        "already_max": "💎 최종 단계",
        "destroy_prevented": "🛡️ 파괴 무효!",
        "down_prevented": "🛡️ 하락 무효!",
    }.get(outcome, "결과")

class GahoDecisionView(discord.ui.View):
    def __init__(self, cog: "EnhanceCog", guild_id: int, user_id: int, invoker_id: int):
        super().__init__(timeout=None)
        self.cog = cog
        self.guild_id = guild_id
        self.user_id = user_id
        self.invoker_id = invoker_id

    async def _check_user(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.invoker_id:
            await interaction.response.send_message("🔒 이 버튼은 명령어 실행자만 사용할 수 있어요.", ephemeral=True)
            return False
        return True

    async def _clear_pending(self, message: Optional[discord.Message]):
        self.cog._pending_gaho.pop((self.guild_id, self.user_id), None)
        if message:
            try: await message.edit(view=None)
            except Exception: pass

    @discord.ui.button(label="뽑기", style=discord.ButtonStyle.success, emoji="🎲")
    async def draw(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not await self._check_user(interaction): return
        try:
            resp = await http_client.post(
                "/enhance/gaho/draw",
                json={"guild_id": self.guild_id, "user_id": self.user_id, "username": interaction.user.display_name},
                timeout=10.0,
            )
        except Exception as e:
            await interaction.response.send_message(f"❌ 가호 뽑기 실패\n```{e}```", ephemeral=True); return

        if not resp or resp.status_code != 200:
            await interaction.response.send_message("❌ 가호 뽑기 실패", ephemeral=True)
            await self._clear_pending(interaction.message); return

        data = resp.json() or {}
        eff = (data.get("effect") or {}).get("desc", "효과 적용")
        st = data.get("state") or {}
        level_label = st.get("level_label", "?강")
        cur_level = int(st.get("level") or 1)
        pity_pct = float(st.get("pity") or 0.0)
        cd = int(st.get("cooldown_remain_sec") or 0)
        shield = int(st.get("gaho_shield") or st.get("shield") or 0)
        down_shield = int(st.get("gaho_down_shield") or st.get("down_shield") or 0)
        gaho_count = int(st.get("gaho_count") or 0)
        stack_txt = _gaho_stack_text_from_count(gaho_count)

        try:
            base_embed = interaction.message.embeds[0]
        except Exception:
            base_embed = discord.Embed(title="📜 선조의 가호", color=COLOR_PRIMARY)

        _set_author_with_pity(base_embed, level_label, cur_level, pity_pct)

        base_embed.add_field(
            name="📜 선조의 가호 — 결과",
            value=(
                f"- 효과: **{eff}**\n"
                f"- 현재: **{level_label}**\n"
                f"- 가호 스택: `{stack_txt}`\n"
                f"- 파괴 방지권: `x{shield}` · 하락 방지권: `x{down_shield}`"
            ),
            inline=False,
        )
        if cd > 0:
            base_embed.add_field(name="쿨타임", value=f"⏳ `{_fmt_secs(cd)}` 남음", inline=False)

        await interaction.response.edit_message(embed=base_embed, view=None)
        await self._clear_pending(None)

    @discord.ui.button(label="넘기기", style=discord.ButtonStyle.secondary, emoji="⏭️")
    async def skip(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not await self._check_user(interaction): return
        try:
            resp = await http_client.post(
                "/enhance/gaho/skip",
                json={"guild_id": self.guild_id, "user_id": self.user_id, "username": interaction.user.display_name},
                timeout=10.0,
            )
        except Exception as e:
            await interaction.response.send_message(f"❌ 가호 넘기기 실패\n```{e}```", ephemeral=True); return

        if not resp or resp.status_code != 200:
            await interaction.response.send_message("❌ 가호 넘기기 실패", ephemeral=True)
            await self._clear_pending(interaction.message); return

        try:
            base_embed = interaction.message.embeds[0]
        except Exception:
            base_embed = discord.Embed(title="📜 선조의 가호", color=COLOR_PRIMARY)

        base_embed.add_field(
            name="📜 선조의 가호",
            value="**넘김 처리** 되었습니다.\n- 가호 스택: `0/7`",
            inline=False,
        )
        await interaction.response.edit_message(embed=base_embed, view=None)
        await self._clear_pending(None)

class EnhanceCog(commands.Cog):
    def __init__(self, bot: commands.AutoShardedBot):
        self.bot = bot
        self._pending_gaho: dict[Tuple[int, int], int] = {}

    @discord.slash_command(name="강화", description="내 무기 강화를 시도하거나 상태를 확인합니다.")
    @discord.option("내상태확인", description="강화 시도 대신 현재 상태만 확인해요.", type=bool, required=False, default=False)
    async def enhance_main(self, ctx: discord.ApplicationContext, 내상태확인: bool = False):
        guild_id = ctx.guild_id
        user = ctx.user or ctx.author
        user_id = user.id
        username = user.display_name

        if 내상태확인:
            if not guild_id:
                return await ctx.respond("❌ 서버 내에서만 사용할 수 있어요.", ephemeral=True)
            try:
                resp = await http_client.get("/enhance/state", params={"guild_id": guild_id, "user_id": user_id}, timeout=10.0)
                if not resp or resp.status_code != 200:
                    return await ctx.respond(f"❌ 상태 조회 실패 (코드 {getattr(resp,'status_code',None)})", ephemeral=True)

                data = resp.json() or {}
                level_label = data.get("level_label", "?강")
                pity_pct = float(data.get("pity") or 0.0)
                cooldown = int(data.get("cooldown_remain_sec") or 0)
                current_rates = data.get("current_rates")
                gaho = data.get("gaho") or {}
                cur_level = int(data.get("level") or 1)
                shield = int((gaho or {}).get("shield") or 0)
                down_shield = int((gaho or {}).get("down_shield") or 0)

                embed = discord.Embed(
                    title="⚒️ 내 강화 상태",
                    description="",
                    color=COLOR_PRIMARY,
                )
                _set_author_with_pity(embed, level_label, cur_level, pity_pct)

                if isinstance(current_rates, dict):
                    rt = _fmt_rates(current_rates)
                    if rt: embed.add_field(name="🔮 현재 강화 확률", value=rt, inline=False)
                if cooldown > 0:
                    embed.add_field(name="쿨타임", value=f"⏳ `{_fmt_secs(cooldown)}` 남음", inline=False)

                stack_txt = _gaho_stack_text(gaho)
                if gaho.get("ready"):
                    embed.add_field(
                        name="📜 선조의 가호",
                        value=(
                            f"**지금 사용 가능** — `{stack_txt}`\n"
                            f"- 파괴 방지권 `x{shield}` · 하락 방지권 `x{down_shield}`\n"
                            "`/강화`로 결과 임베드에서 **뽑기/넘기기** 버튼 선택"
                        ),
                        inline=False,
                    )
                else:
                    embed.add_field(
                        name="📜 선조의 가호",
                        value=f"`{stack_txt}` 진행 중 · 파괴 방지권 `x{shield}` · 하락 방지권 `x{down_shield}`",
                        inline=False,
                    )

                try: embed.set_thumbnail(url=user.display_avatar.url)
                except Exception: pass
                embed.set_footer(text="MococoBot")
                return await ctx.respond(embed=embed, ephemeral=True)

            except Exception as e:
                return await ctx.respond(f"❌ 오류가 발생했어요.\n```{e}```", ephemeral=True)

        # ---- 강화 시도 ----
        if not guild_id:
            return await ctx.respond("❌ 서버 내에서만 사용할 수 있어요.", ephemeral=True)

        pending_key = (guild_id, user_id)
        if pending_key in self._pending_gaho:
            try:
                await http_client.post("/enhance/gaho/skip", json={"guild_id": guild_id, "user_id": user_id, "username": username}, timeout=10.0)
            except Exception: pass
            self._pending_gaho.pop(pending_key, None)

        try:
            resp = await http_client.post("/enhance/try", json={"guild_id": guild_id, "user_id": user_id, "username": username}, timeout=10.0)

            if resp is not None and resp.status_code == 429:
                detail = {}
                try: detail = resp.json().get("detail") or {}
                except Exception: pass
                remain = int(detail.get("cooldown_remain_sec") or 0)
                msg = detail.get("message") or "강화 대기 중입니다."
                embed = discord.Embed(title=f"⏳ {msg}", description=f"다음 시도까지 `{_fmt_secs(remain)}`", color=COLOR_WARN)
                embed.set_footer(text="MococoBot")
                return await ctx.respond(embed=embed, ephemeral=True)

            if not resp or resp.status_code != 200:
                return await ctx.respond(f"❌ 강화 요청 실패 (코드 {getattr(resp,'status_code',None)})", ephemeral=True)

            data = resp.json() or {}
            outcome = data.get("outcome", "fail")
            destroy_prevented = bool(data.get("destroy_prevented"))
            down_prevented = bool(data.get("down_prevented"))
            state = data.get("state") or {}
            rates_before = data.get("rates_before") or data.get("rates") or {}
            rates_after = data.get("rates_after") or {}
            gaho = data.get("gaho") or {}

            level_label = state.get("level_label", "?강")
            pity_pct = float(state.get("pity") or 0.0)
            cur_level = int(state.get("level") or 1)

            effective_outcome = "destroy_prevented" if destroy_prevented else ("down_prevented" if down_prevented else outcome)
            pub_embed = discord.Embed(
                title=_outcome_title(effective_outcome),
                description="",
                color=_outcome_color(effective_outcome),
            )
            _set_author_with_pity(pub_embed, level_label, cur_level, pity_pct)

            prob_map = {"success": rates_before.get("success"), "destroy": rates_before.get("destroy"),
                        "down": rates_before.get("down"), "fail": rates_before.get("fail")}
            prob = prob_map.get(outcome)
            if destroy_prevented:
                pub_embed.add_field(
                    name="이번 시도",
                    value="*파괴 방지권을 보유하고 있어요. 해당 기능을 사용하여 파괴를 무효했어요.*",
                    inline=False,
                )
            elif down_prevented:
                pub_embed.add_field(
                    name="이번 시도",
                    value="*하락 방지권을 보유하고 있어요. 해당 기능을 사용하여 하락을 무효했어요.*",
                    inline=False,
                )
            elif outcome == "pity_forced":
                pub_embed.add_field(name="이번 시도", value="💎 **장기백 100% 확정 성공!**", inline=False)
            elif outcome != "already_max" and isinstance(prob, (int, float)):
                ptxt = f"**{prob:.1f}%**"
                if outcome == "success":
                    pub_embed.add_field(name="이번 시도", value=f"{ptxt} 확률로 강화에 **성공**했어요!", inline=False)
                elif outcome == "destroy":
                    pub_embed.add_field(name="이번 시도", value=f"{ptxt} 확률로 장비가 **파괴**되어 1강으로 초기화됐어요.", inline=False)
                elif outcome == "down":
                    pub_embed.add_field(name="이번 시도", value=f"{ptxt} 확률로 등급이 **하락**했어요.", inline=False)
                elif outcome == "fail":
                    pub_embed.add_field(name="이번 시도", value=f"{ptxt} 확률로 강화에 **실패**했어요.", inline=False)

            before_txt = _fmt_rates(rates_before)
            after_txt = _fmt_rates(rates_after)
            if effective_outcome in ("success", "pity_forced", "destroy", "down", "destroy_prevented", "down_prevented"):
                if before_txt: pub_embed.add_field(name="🔮 이번 시도 확률", value=before_txt, inline=False)
                if after_txt:  pub_embed.add_field(name="🔮 다음 시도 확률", value=after_txt, inline=False)
            elif outcome == "fail":
                if before_txt: pub_embed.add_field(name="🔮 이번 시도 확률", value=before_txt, inline=False)

            try: pub_embed.set_thumbnail(url=user.display_avatar.url)
            except Exception: pass
            pub_embed.set_footer(text=f"{ctx.user.display_name} • MococoBot")

            stack_txt = _gaho_stack_text(gaho)
            shield = int((gaho or {}).get("shield") or 0)
            down_shield = int((gaho or {}).get("down_shield") or 0)
            if gaho.get("ready"):
                pub_embed.add_field(
                    name="📜 선조의 가호",
                    value=(
                        f"**사용 가능!** — `{stack_txt}`\n"
                        f"- 파괴 방지권 `x{shield}` · 하락 방지권 `x{down_shield}`\n"
                        "아래 버튼으로 **뽑기** 또는 **넘기기**를 선택하세요."
                    ),
                    inline=False,
                )
                view = GahoDecisionView(self, guild_id=guild_id, user_id=user_id, invoker_id=user_id)
            else:
                pub_embed.add_field(
                    name="📜 선조의 가호",
                    value=f"`{stack_txt}` 진행 중 · 파괴 방지권 `x{shield}` · 하락 방지권 `x{down_shield}`",
                    inline=False,
                )
                view = None

            sent = await ctx.respond(embed=pub_embed, view=view, ephemeral=False)

            if view is not None:
                try:
                    msg = await sent.original_response()
                    self._pending_gaho[(guild_id, user_id)] = msg.id
                except Exception:
                    self._pending_gaho[(guild_id, user_id)] = 1
            return

        except Exception as e:
            return await ctx.respond(f"❌ 오류가 발생했어요.\n```{e}```", ephemeral=True)

    @discord.slash_command(name="강화초기화", description="강화 상태 초기화합니다. (관리자 전용)")
    @discord.default_permissions(administrator=True)
    @discord.option("대상", description="지정하면 해당 유저만 초기화. 비워두면 길드 전체 초기화.", type=discord.Member, required=False, default=None)
    async def enhance_reset(self, ctx: discord.ApplicationContext, 대상: discord.Member | None = None):
        if not ctx.guild_id: return await ctx.respond("❌ 서버 내에서만 사용할 수 있어요.", ephemeral=True)
        perms = getattr(ctx.user, "guild_permissions", None)
        if not perms or not (perms.administrator or perms.manage_guild):
            return await ctx.respond("❌ 이 명령어는 관리자만 사용할 수 있어요.", ephemeral=True)

        guild_id = ctx.guild_id
        target_user_id = 대상.id if 대상 else None
        try:
            payload = {"guild_id": guild_id}
            if target_user_id is not None: payload["user_id"] = int(target_user_id)
            resp = await http_client.post("/enhance/reset", json=payload, timeout=10.0)
            if not resp or resp.status_code != 200:
                return await ctx.respond(f"❌ 초기화 실패 (코드 {getattr(resp,'status_code',None)})", ephemeral=True)

            data = resp.json() or {}
            user_id = data.get("user_id")
            title = "⚒️ 강화 초기화 완료"
            desc = f"- 대상: **<@{user_id}>**\n" if user_id else "- 대상: **서버 전체**\n"
            embed = discord.Embed(title=title, description=desc, color=COLOR_PRIMARY)
            embed.set_footer(text="MococoBot")
            return await ctx.respond(embed=embed, ephemeral=True)

        except Exception as e:
            return await ctx.respond(f"❌ 오류가 발생했어요.\n```{e}```", ephemeral=True)

    @discord.slash_command(name="강화랭킹", description="강화 랭킹을 확인합니다. (기간 없음)")
    @discord.option("종류", description="랭킹 기준을 선택하세요.", type=str, required=False, default="레벨", choices=["레벨", "성공수"])
    async def enhance_rank(self, ctx: discord.ApplicationContext, 종류: str = "레벨"):
        if not ctx.guild_id:
            return await ctx.respond("❌ 서버 내에서만 사용할 수 있어요.", ephemeral=True)

        mode = "level" if 종류 == "레벨" else "success"
        try:
            resp = await http_client.get("/enhance/leaderboard", params={"guild_id": ctx.guild_id, "mode": mode, "limit": 20}, timeout=10.0)
            if not resp or resp.status_code != 200:
                return await ctx.respond(f"❌ 랭킹 조회 실패 (코드 {getattr(resp,'status_code',None)})", ephemeral=True)

            rows = resp.json() or []
            if not rows: return await ctx.respond("📭 랭킹 데이터가 아직 없어요.", ephemeral=False)

            medals = ["🥇", "🥈", "🥉"]
            lines = []
            if mode == "level":
                for i, r in enumerate(rows, start=1):
                    prefix = medals[i-1] if i <= 3 else f"`{i:2d}`"
                    name = r.get("username") or str(r.get("user_id"))
                    lvl = int(r.get("level") or 1)
                    pity_pct = float(r.get("pity") or 0.0)
                    lines.append(f"{prefix} **{name}** — **{lvl}강** · 장기백 **{pity_pct:.0f}%**")
                title = "🏆 강화 랭킹 — 현재 최고 레벨"
            else:
                for i, r in enumerate(rows, start=1):
                    prefix = medals[i-1] if i <= 3 else f"`{i:2d}`"
                    name = r.get("username") or str(r.get("user_id"))
                    cnt = int(r.get("success_count") or 0)
                    lines.append(f"{prefix} **{name}** — 성공 **{cnt}회**")
                title = "🏆 강화 랭킹 — 누적 성공 수"

            embed = discord.Embed(title=title, description="\n".join(lines), color=COLOR_PRIMARY)
            embed.set_footer(text="상위 20명까지 표시됩니다.")
            return await ctx.respond(embed=embed, ephemeral=False)

        except Exception as e:
            return await ctx.respond(f"❌ 오류가 발생했어요。\n```{e}```", ephemeral=True)

def setup(bot: commands.AutoShardedBot):
    bot.add_cog(EnhanceCog(bot))
