import discord
from discord.ext import commands
import json
import re
import os
import datetime
from ai_handler import AIHandler

# --- Configuration ------------------------------------------------------------
DISCORD_TOKEN      = os.getenv("DISCORD_TOKEN", "YOUR_DISCORD_TOKEN_HERE")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "YOUR_OPENROUTER_API_KEY_HERE")

EMBED_COLOR       = discord.Color.from_str("#5865F2")
EMBED_COLOR_ERROR = discord.Color.from_str("#ED4245")
EMBED_COLOR_OK    = discord.Color.from_str("#57F287")

# --- Bot Setup ----------------------------------------------------------------
intents = discord.Intents.default()
intents.message_content = True
intents.members         = True
intents.guilds          = True

bot = commands.Bot(command_prefix="!", intents=intents)
ai  = AIHandler(api_key=OPENROUTER_API_KEY)


# --- Embed helpers ------------------------------------------------------------

def _base_embed(color: discord.Color, invoker: discord.Member | None = None) -> discord.Embed:
    embed = discord.Embed(color=color, timestamp=datetime.datetime.utcnow())
    if invoker:
        embed.set_author(
            name=invoker.display_name,
            icon_url=invoker.display_avatar.url,
        )
    return embed


def _describe_action(action_type: str, action: dict) -> str:
    mapping = {
        "mute_member":       lambda a: f"Mute **{a.get('member')}**",
        "unmute_member":     lambda a: f"Unmute **{a.get('member')}**",
        "kick_member":       lambda a: f"Kick **{a.get('member')}**",
        "ban_member":        lambda a: f"Ban **{a.get('member')}**",
        "unban_member":      lambda a: f"Unban **{a.get('member')}**",
        "timeout_member":    lambda a: f"Timeout **{a.get('member')}** for {a.get('minutes', '?')}m",
        "delete_messages":   lambda a: f"Delete {a.get('count', '?')} messages in **#{a.get('channel')}**",
        "create_channel":    lambda a: f"Create {a.get('kind', 'text')} channel **#{a.get('name')}**",
        "delete_channel":    lambda a: f"Delete channel **#{a.get('name')}**",
        "rename_channel":    lambda a: f"Rename **#{a.get('name')}** → **#{a.get('new_name')}**",
        "create_role":       lambda a: f"Create role **@{a.get('name')}**",
        "delete_role":       lambda a: f"Delete role **@{a.get('name')}**",
        "assign_role":       lambda a: f"Assign **@{a.get('role')}** to **{a.get('member')}**",
        "remove_role":       lambda a: f"Remove **@{a.get('role')}** from **{a.get('member')}**",
        "rename_server":     lambda a: f"Rename server → **{a.get('name')}**",
        "set_slowmode":      lambda a: f"Slowmode {a.get('seconds', 0)}s in **#{a.get('channel')}**",
        "lock_channel":      lambda a: f"Lock **#{a.get('channel')}**",
        "unlock_channel":    lambda a: f"Unlock **#{a.get('channel')}**",
        "send_message":      lambda a: f"Send message to **#{a.get('channel')}**",
        "change_theme":      lambda a: f"Apply **{a.get('theme')}** theme",
        "search_messages":   lambda a: (
            f"Search **#{a.get('channel', 'current')}** — "
            + (f"by `{a.get('member')}`" if a.get("member") else f"for `{a.get('query')}`")
        ),
        "fetch_messages":    lambda a: f"Fetch last {a.get('count', 20)} messages from **#{a.get('channel', 'current')}**",
        "search_members":    lambda a: f"Search members for `{a.get('query') or a.get('role')}`",
        "view_member":       lambda a: f"View profile of **{a.get('member')}**",
        "dm_member":         lambda a: f"DM **{a.get('member')}**",
        "create_category":   lambda a: f"Create category **{a.get('name')}**",
        "delete_category":   lambda a: f"Delete category **{a.get('name')}**",
        "rename_category":   lambda a: f"Rename category **{a.get('name')}** → **{a.get('new_name')}**",
        "move_channel":      lambda a: f"Move **#{a.get('channel')}** → category **{a.get('category') or 'none'}**",
    }
    fn = mapping.get(action_type)
    return fn(action) if fn else f"Run `{action_type}`"


def progress_embed(
    actions: list[dict],
    results: list[tuple[str, bool, str | None]],
    invoker: discord.Member,
) -> discord.Embed:
    completed       = len(results)
    total           = len(actions)

    embed = _base_embed(EMBED_COLOR, invoker)
    embed.title = f"[{completed}/{total}]" if total else None

    lines = []
    for msg, success, _reason in results:
        lines.append(f"`{'[+]' if success else '[-]'}` {msg}")
    for action in actions[completed:]:
        lines.append(f"`[ ]` {_describe_action(action.get('type', ''), action)}  *(pending)*")

    embed.description = "\n".join(lines) if lines else None
    return embed


def final_embed(
    results: list[tuple[str, bool, str | None]],
    invoker: discord.Member,
) -> discord.Embed:
    total     = len(results)
    successes = sum(1 for _, ok, _ in results if ok)
    failures  = total - successes

    if failures == 0:
        color = EMBED_COLOR_OK
        title = f"[+] All {total} action(s) completed" if total else None
    elif successes == 0:
        color = EMBED_COLOR_ERROR
        title = f"[-] All {total} action(s) failed"
    else:
        color = EMBED_COLOR
        title = f"{successes} succeeded, {failures} failed"

    embed = _base_embed(color, invoker)
    embed.title = title
    lines = [f"`{'[+]' if ok else '[-]'}` {msg}" for msg, ok, _ in results]
    embed.description = "\n".join(lines) if lines else None

    # Failure reasons — shown at the bottom after everything else
    failed = [(msg, reason) for msg, ok, reason in results if not ok and reason]
    if failed:
        reason_lines = [f"`[-]` **{msg}** — {reason}" for msg, reason in failed]
        embed.add_field(name="Why did these fail?", value="\n".join(reason_lines), inline=False)

    return embed


def error_embed(message: str, invoker: discord.Member) -> discord.Embed:
    embed = _base_embed(EMBED_COLOR_ERROR, invoker)
    embed.title = "[-] Error"
    embed.description = message
    return embed


THINKING_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

def thinking_embed(
    invoker: discord.Member,
    query_labels: list[str] | None = None,
) -> discord.Embed:
    """
    Shown while Yatell is working (AI call in progress or running query rounds).
    query_labels: short titles for each query being executed right now.
    """
    embed = _base_embed(EMBED_COLOR, invoker)
    embed.title = "Thinking..."
    if query_labels:
        lines = [f"`[~]` {label}  *— fetching...*" for label in query_labels]
        embed.description = "\n".join(lines)
    else:
        embed.description = "*Processing your instruction...*"
    return embed


# --- Action Executor ----------------------------------------------------------

class ActionExecutor:
    def __init__(
        self,
        guild: discord.Guild,
        invoker: discord.Member,
        context_channel: discord.TextChannel | None = None,
    ):
        self.guild            = guild
        self.invoker          = invoker
        self._context_channel = context_channel

    # ------------------------------------------------------------------
    # Query executor (used by AIHandler for mid-turn data fetching)
    # ------------------------------------------------------------------

    async def execute_query(self, action: dict) -> str:
        """Execute a single query_ action and return a human-readable string."""
        t = action.get("type", "")
        if t == "query_member_info":
            return await self._query_member_info(action)
        elif t == "query_channel_info":
            return await self._query_channel_info(action)
        elif t == "query_recent_messages":
            return await self._query_recent_messages(action)
        elif t == "query_members_with_role":
            return await self._query_members_with_role(action)
        elif t == "query_category_info":
            return await self._query_category_info(action)
        else:
            raise ValueError(f"Unknown query type: `{t}`")

    async def _query_member_info(self, action: dict) -> str:
        member = await self._resolve_member(action.get("member", ""))
        if not member:
            return f"Member `{action.get('member')}` not found."
        roles   = [r.name for r in member.roles if r.name != "@everyone"]
        joined  = member.joined_at.strftime("%Y-%m-%d") if member.joined_at else "unknown"
        created = member.created_at.strftime("%Y-%m-%d")
        status  = str(member.status).capitalize() if hasattr(member, "status") else "Unknown"
        return (
            f"Name: {member.display_name} ({member.name})\n"
            f"ID: {member.id}\n"
            f"Status: {status}\n"
            f"Joined server: {joined}\n"
            f"Account created: {created}\n"
            f"Roles: {', '.join(roles) if roles else 'none'}"
        )

    async def _query_channel_info(self, action: dict) -> str:
        channel = self._get_channel_or_current(action.get("channel"))
        category = channel.category.name if channel.category else "none"
        extra = ""
        if isinstance(channel, discord.TextChannel):
            extra = f"\nSlowmode: {channel.slowmode_delay}s\nTopic: {channel.topic or '(none)'}"
        return (
            f"Channel: #{channel.name}\n"
            f"ID: {channel.id}\n"
            f"Type: {str(channel.type)}\n"
            f"Category: {category}{extra}"
        )

    async def _query_recent_messages(self, action: dict) -> str:
        channel = self._get_channel_or_current(action.get("channel"))
        count   = min(int(action.get("count", 20)), 50)
        msgs    = []
        async for m in channel.history(limit=count):
            msgs.append(m)
        if not msgs:
            return f"No messages in #{channel.name}."
        lines = [f"Last {len(msgs)} messages in #{channel.name}:"]
        for m in reversed(msgs):
            ts      = m.created_at.strftime("%H:%M")
            preview = m.content[:120].replace("\n", " ") or "*[no text]*"
            lines.append(f"  {m.author.display_name} [{ts}]: {preview}")
        return "\n".join(lines)

    async def _query_members_with_role(self, action: dict) -> str:
        role = self._resolve_role(action.get("role", ""))
        if not role:
            return f"Role `{action.get('role')}` not found."
        members = [m for m in self.guild.members if role in m.roles and not m.bot]
        if not members:
            return f"No members have the **{role.name}** role."
        lines = [f"Members with role {role.name}:"]
        for m in members[:30]:
            lines.append(f"  {m.display_name} ({m.name}) — ID: {m.id}")
        if len(members) > 30:
            lines.append(f"  ...and {len(members) - 30} more")
        return "\n".join(lines)

    async def _query_category_info(self, action: dict) -> str:
        name = (action.get("category") or "").lower().strip()
        cat  = discord.utils.find(lambda c: c.name.lower() == name, self.guild.categories)
        if not cat:
            return f"Category `{action.get('category')}` not found."
        channels = [f"  #{c.name} ({str(c.type)})" for c in cat.channels]
        return (
            f"Category: {cat.name}\n"
            f"ID: {cat.id}\n"
            f"Position: {cat.position}\n"
            f"Channels ({len(channels)}):\n" + ("\n".join(channels) if channels else "  (none)")
        )

    # ------------------------------------------------------------------
    # Real action executor
    # ------------------------------------------------------------------

    async def execute_live(
        self,
        actions: list[dict],
        status_message: discord.Message,
    ) -> list[tuple[str, bool, str | None]]:
        results: list[tuple[str, bool, str | None]] = []

        for action in actions:
            await status_message.edit(embed=progress_embed(actions, results, self.invoker))
            action_label = _describe_action(action.get("type", ""), action)
            try:
                result_text = await self._dispatch(action)
                results.append((result_text, True, None))
            except discord.Forbidden:
                results.append((action_label, False, "Missing permission"))
            except discord.HTTPException as e:
                results.append((action_label, False, e.text[:120] if e.text else "Discord HTTP error"))
            except Exception as e:
                results.append((action_label, False, str(e)[:120]))

        return results

    async def _dispatch(self, action: dict) -> str:
        t = action.get("type", "").lower()
        dispatch_map = {
            "mute_member":        self._mute_member,
            "unmute_member":      self._unmute_member,
            "kick_member":        self._kick_member,
            "ban_member":         self._ban_member,
            "unban_member":       self._unban_member,
            "timeout_member":     self._timeout_member,
            "delete_messages":    self._delete_messages,
            "create_channel":     self._create_channel,
            "delete_channel":     self._delete_channel,
            "rename_channel":     self._rename_channel,
            "create_role":        self._create_role,
            "delete_role":        self._delete_role,
            "assign_role":        self._assign_role,
            "remove_role":        self._remove_role,
            "rename_server":      self._rename_server,
            "change_server_icon": self._change_server_icon,
            "set_slowmode":       self._set_slowmode,
            "lock_channel":       self._lock_channel,
            "unlock_channel":     self._unlock_channel,
            "send_message":       self._send_message,
            "change_theme":       self._change_theme,
            "search_messages":    self._search_messages,
            "fetch_messages":     self._fetch_messages,
            "search_members":     self._search_members,
            "view_member":        self._view_member,
            "dm_member":          self._dm_member,
            "create_category":    self._create_category,
            "delete_category":    self._delete_category,
            "rename_category":    self._rename_category,
            "move_channel":       self._move_channel,
        }
        handler = dispatch_map.get(t)
        if handler:
            return await handler(action)
        return f"Unknown action type: `{t}`"

    # -- Helpers ---------------------------------------------------------------

    async def _resolve_member(self, name: str) -> discord.Member | None:
        if not name:
            return None
        name_lower = name.lower().strip()
        for m in self.guild.members:
            if m.name.lower() == name_lower or m.display_name.lower() == name_lower:
                return m
        return None

    def _resolve_channel(self, name: str):
        if not name:
            return None
        name_lower = name.lower().strip().replace(" ", "-")
        for c in self.guild.channels:
            if c.name.lower() == name_lower:
                return c
        return None

    def _resolve_role(self, name: str) -> discord.Role | None:
        if not name:
            return None
        name_lower = name.lower().strip()
        for r in self.guild.roles:
            if r.name.lower() == name_lower:
                return r
        return None

    def _resolve_category(self, name: str) -> discord.CategoryChannel | None:
        if not name:
            return None
        name_lower = name.lower().strip()
        return discord.utils.find(
            lambda c: c.name.lower() == name_lower, self.guild.categories
        )

    def _get_channel_or_current(self, name: str | None):
        """Resolve a channel by name, falling back to the command's origin channel."""
        if name:
            ch = self._resolve_channel(name)
            if ch:
                return ch
        return self._context_channel or self.guild.text_channels[0]

    # -- Member Actions --------------------------------------------------------

    async def _mute_member(self, action: dict) -> str:
        member = await self._resolve_member(action["member"])
        if not member:
            raise ValueError(f"Member `{action['member']}` not found")
        muted_role = discord.utils.get(self.guild.roles, name="Muted")
        if not muted_role:
            muted_role = await self.guild.create_role(name="Muted")
            for channel in self.guild.channels:
                await channel.set_permissions(muted_role, send_messages=False, speak=False)
        await member.add_roles(muted_role, reason=f"Muted by {self.invoker} via AI bot")
        return f"Muted **{member.display_name}**"

    async def _unmute_member(self, action: dict) -> str:
        member = await self._resolve_member(action["member"])
        if not member:
            raise ValueError(f"Member `{action['member']}` not found")
        muted_role = discord.utils.get(self.guild.roles, name="Muted")
        if muted_role and muted_role in member.roles:
            await member.remove_roles(muted_role, reason=f"Unmuted by {self.invoker} via AI bot")
        return f"Unmuted **{member.display_name}**"

    async def _kick_member(self, action: dict) -> str:
        member = await self._resolve_member(action["member"])
        if not member:
            raise ValueError(f"Member `{action['member']}` not found")
        reason = action.get("reason", "No reason provided")
        await member.kick(reason=f"{reason} | By {self.invoker} via AI bot")
        return f"Kicked **{member.display_name}** — reason: {reason}"

    async def _ban_member(self, action: dict) -> str:
        member = await self._resolve_member(action["member"])
        if not member:
            raise ValueError(f"Member `{action['member']}` not found")
        reason      = action.get("reason", "No reason provided")
        delete_days = int(action.get("delete_message_days", 0))
        await self.guild.ban(
            member,
            reason=f"{reason} | By {self.invoker} via AI bot",
            delete_message_days=delete_days,
        )
        return f"Banned **{member.display_name}** — reason: {reason}"

    async def _unban_member(self, action: dict) -> str:
        username = action["member"]
        async for ban_entry in self.guild.bans():
            if ban_entry.user.name.lower() == username.lower():
                await self.guild.unban(ban_entry.user)
                return f"Unbanned **{ban_entry.user.name}**"
        raise ValueError(f"No banned user named `{username}` found")

    async def _timeout_member(self, action: dict) -> str:
        member = await self._resolve_member(action["member"])
        if not member:
            raise ValueError(f"Member `{action['member']}` not found")
        minutes = int(action.get("minutes", 10))
        until   = discord.utils.utcnow() + datetime.timedelta(minutes=minutes)
        await member.timeout(until, reason=f"Timed out by {self.invoker} via AI bot")
        return f"Timed out **{member.display_name}** for {minutes} minute(s)"

    async def _view_member(self, action: dict) -> str:
        member = await self._resolve_member(action.get("member", ""))
        if not member:
            raise ValueError(f"Member `{action.get('member')}` not found")
        roles   = [r.name for r in member.roles if r.name != "@everyone"]
        joined  = member.joined_at.strftime("%Y-%m-%d") if member.joined_at else "unknown"
        created = member.created_at.strftime("%Y-%m-%d")
        status  = str(member.status).capitalize() if hasattr(member, "status") else "Unknown"
        role_str = ", ".join(roles) if roles else "none"
        return (
            f"**{member.display_name}** (`{member.name}`)\n"
            f"ID: `{member.id}` | Status: {status}\n"
            f"Joined: {joined} | Created: {created}\n"
            f"Roles: {role_str}"
        )

    async def _dm_member(self, action: dict) -> str:
        member = await self._resolve_member(action.get("member", ""))
        if not member:
            raise ValueError(f"Member `{action.get('member')}` not found")
        content = action.get("content", "").strip()
        if not content:
            raise ValueError("No message content provided for DM")
        try:
            await member.send(content)
        except discord.Forbidden:
            raise ValueError(f"Cannot DM **{member.display_name}** — they may have DMs disabled")
        return f"Sent DM to **{member.display_name}**"

    # -- Channel Actions -------------------------------------------------------

    async def _delete_messages(self, action: dict) -> str:
        channel = self._get_channel_or_current(action.get("channel"))
        count   = int(action.get("count", 10))
        deleted = await channel.purge(limit=count)
        return f"Deleted {len(deleted)} messages in **#{channel.name}**"

    async def _create_channel(self, action: dict) -> str:
        name          = action["name"].lower().replace(" ", "-")
        kind          = action.get("kind", "text").lower()
        category_name = action.get("category")
        category      = self._resolve_category(category_name) if category_name else None
        if kind == "voice":
            ch = await self.guild.create_voice_channel(name, category=category)
        else:
            ch = await self.guild.create_text_channel(name, category=category)
        cat_str = f" in **{category.name}**" if category else ""
        return f"Created {kind} channel **#{ch.name}**{cat_str}"

    async def _delete_channel(self, action: dict) -> str:
        channel = self._resolve_channel(action["name"])
        if not channel:
            raise ValueError(f"Channel `{action['name']}` not found")
        if self._context_channel and channel.id == self._context_channel.id:
            raise ValueError(
                f"Cannot delete **#{channel.name}** — that's the channel this command was sent in"
            )
        await channel.delete(reason=f"Deleted by {self.invoker} via AI bot")
        return f"Deleted channel **#{action['name']}**"

    async def _rename_channel(self, action: dict) -> str:
        channel = self._resolve_channel(action["name"])
        if not channel:
            raise ValueError(f"Channel `{action['name']}` not found")
        new_name = action["new_name"].lower().replace(" ", "-")
        await channel.edit(name=new_name)
        return f"Renamed **#{action['name']}** → **#{new_name}**"

    async def _set_slowmode(self, action: dict) -> str:
        channel = self._get_channel_or_current(action.get("channel"))
        seconds = int(action.get("seconds", 0))
        await channel.edit(slowmode_delay=seconds)
        return f"Set slowmode to {seconds}s in **#{channel.name}**"

    async def _lock_channel(self, action: dict) -> str:
        channel   = self._get_channel_or_current(action.get("channel"))
        overwrite = channel.overwrites_for(self.guild.default_role)
        overwrite.send_messages = False
        await channel.set_permissions(self.guild.default_role, overwrite=overwrite)
        return f"Locked **#{channel.name}**"

    async def _unlock_channel(self, action: dict) -> str:
        channel   = self._get_channel_or_current(action.get("channel"))
        overwrite = channel.overwrites_for(self.guild.default_role)
        overwrite.send_messages = None
        await channel.set_permissions(self.guild.default_role, overwrite=overwrite)
        return f"Unlocked **#{channel.name}**"

    # -- Category Actions ------------------------------------------------------

    async def _create_category(self, action: dict) -> str:
        name = action["name"].strip()
        cat  = await self.guild.create_category(name, reason=f"Created by {self.invoker} via AI bot")
        return f"Created category **{cat.name}**"

    async def _delete_category(self, action: dict) -> str:
        cat = self._resolve_category(action["name"])
        if not cat:
            raise ValueError(f"Category `{action['name']}` not found")
        await cat.delete(reason=f"Deleted by {self.invoker} via AI bot")
        return f"Deleted category **{action['name']}**"

    async def _rename_category(self, action: dict) -> str:
        cat = self._resolve_category(action["name"])
        if not cat:
            raise ValueError(f"Category `{action['name']}` not found")
        new_name = action["new_name"].strip()
        await cat.edit(name=new_name)
        return f"Renamed category **{action['name']}** → **{new_name}**"

    async def _move_channel(self, action: dict) -> str:
        channel       = self._resolve_channel(action["channel"])
        category_name = action.get("category")
        if not channel:
            raise ValueError(f"Channel `{action['channel']}` not found")
        if category_name:
            cat = self._resolve_category(category_name)
            if not cat:
                raise ValueError(f"Category `{category_name}` not found")
            await channel.edit(category=cat, reason=f"Moved by {self.invoker} via AI bot")
            return f"Moved **#{channel.name}** → **{cat.name}**"
        else:
            await channel.edit(category=None, reason=f"Ungrouped by {self.invoker} via AI bot")
            return f"Removed **#{channel.name}** from its category"

    # -- Role Actions ----------------------------------------------------------

    async def _create_role(self, action: dict) -> str:
        name      = action["name"]
        color_hex = action.get("color", "#99aab5")
        color     = discord.Color(int(color_hex.lstrip("#"), 16))
        role      = await self.guild.create_role(
            name=name, color=color, reason=f"Created by {self.invoker} via AI bot"
        )
        return f"Created role **@{role.name}**"

    async def _delete_role(self, action: dict) -> str:
        role = self._resolve_role(action["name"])
        if not role:
            raise ValueError(f"Role `{action['name']}` not found")
        await role.delete(reason=f"Deleted by {self.invoker} via AI bot")
        return f"Deleted role **@{action['name']}**"

    async def _assign_role(self, action: dict) -> str:
        member = await self._resolve_member(action["member"])
        role   = self._resolve_role(action["role"])
        if not member:
            raise ValueError(f"Member `{action['member']}` not found")
        if not role:
            raise ValueError(f"Role `{action['role']}` not found")
        await member.add_roles(role, reason=f"Assigned by {self.invoker} via AI bot")
        return f"Assigned **@{role.name}** to **{member.display_name}**"

    async def _remove_role(self, action: dict) -> str:
        member = await self._resolve_member(action["member"])
        role   = self._resolve_role(action["role"])
        if not member:
            raise ValueError(f"Member `{action['member']}` not found")
        if not role:
            raise ValueError(f"Role `{action['role']}` not found")
        await member.remove_roles(role, reason=f"Removed by {self.invoker} via AI bot")
        return f"Removed **@{role.name}** from **{member.display_name}**"

    # -- Server Actions --------------------------------------------------------

    async def _rename_server(self, action: dict) -> str:
        await self.guild.edit(name=action["name"])
        return f"Renamed server → **{action['name']}**"

    async def _change_server_icon(self, action: dict) -> str:
        import aiohttp
        url = action.get("url")
        if not url:
            raise ValueError("No icon URL provided")
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as resp:
                image_data = await resp.read()
        await self.guild.edit(icon=image_data)
        return "Changed server icon"

    async def _send_message(self, action: dict) -> str:
        channel = self._get_channel_or_current(action.get("channel"))
        text_content  = action.get("content") or ""
        embed_title   = action.get("embed_title")
        embed_body    = action.get("embed_description") or action.get("embed_body")
        if embed_title or embed_body:
            embed = discord.Embed(
                title       = embed_title or discord.utils.MISSING,
                description = embed_body  or discord.utils.MISSING,
                color       = discord.Color.from_str("#5865F2"),
            )
            await channel.send(content=text_content or None, embed=embed)
        else:
            await channel.send(text_content)
        return f"Sent message to **#{channel.name}**"

    async def _change_theme(self, action: dict) -> str:
        theme   = action.get("theme", "custom")
        results = []

        for role_cfg in action.get("roles", []):
            try:
                name = role_cfg.get("name", "")
                if name and not discord.utils.get(self.guild.roles, name=name):
                    color_hex = role_cfg.get("color", "#99aab5")
                    color     = discord.Color(int(color_hex.lstrip("#"), 16))
                    await self.guild.create_role(name=name, color=color)
                    results.append(f"created role {name}")
            except Exception:
                pass

        for ch_cfg in action.get("channels", []):
            try:
                ch = self._resolve_channel(ch_cfg.get("old", ""))
                if ch and ch_cfg.get("new"):
                    await ch.edit(name=ch_cfg["new"])
                    results.append(f"renamed #{ch_cfg['old']} → #{ch_cfg['new']}")
            except Exception:
                pass

        for cat_cfg in action.get("categories", []):
            try:
                cat = self._resolve_category(cat_cfg.get("old", ""))
                if cat and cat_cfg.get("new"):
                    await cat.edit(name=cat_cfg["new"])
                    results.append(f"renamed category {cat_cfg['old']} → {cat_cfg['new']}")
            except Exception:
                pass

        if action.get("server_name"):
            try:
                await self.guild.edit(name=action["server_name"])
                results.append(f"renamed server → {action['server_name']}")
            except Exception:
                pass

        summary = ", ".join(results) if results else "no changes were made"
        return f"Applied **{theme}** theme: {summary}"

    # -- Search / Fetch Actions ------------------------------------------------

    async def _search_messages(self, action: dict) -> str:
        channel     = self._get_channel_or_current(action.get("channel"))
        raw_query   = (action.get("query") or "").lower().strip()
        raw_member  = (action.get("member") or "").strip()
        limit       = int(action.get("limit", 500))
        max_results = int(action.get("max_results", 10))

        if not raw_query and not raw_member:
            raise ValueError("Provide a keyword (query) or a member name to search messages")

        target_member = None
        if raw_member:
            target_member = await self._resolve_member(raw_member)
            if not target_member:
                raw_lower = raw_member.lower()
                for m in self.guild.members:
                    if raw_lower in m.name.lower() or raw_lower in m.display_name.lower():
                        target_member = m
                        break

        matches = []
        async for msg in channel.history(limit=limit):
            if target_member:
                member_match = msg.author.id == target_member.id
            elif raw_member:
                raw_lower    = raw_member.lower()
                member_match = (
                    raw_lower in msg.author.name.lower() or
                    raw_lower in msg.author.display_name.lower()
                )
            else:
                member_match = True

            query_match = (not raw_query) or (raw_query in msg.content.lower())
            if member_match and query_match:
                matches.append(msg)
            if len(matches) >= max_results:
                break

        label = target_member.display_name if target_member else raw_member

        if not matches:
            parts = []
            if raw_member:
                parts.append(f"by `{label}`")
            if raw_query:
                parts.append(f"containing `{raw_query}`")
            return f"No messages found in **#{channel.name}** {' '.join(parts)}"

        header_parts = []
        if raw_member:
            header_parts.append(f"by `{label}`")
        if raw_query:
            header_parts.append(f"containing `{raw_query}`")
        lines = [f"Found {len(matches)} message(s) in **#{channel.name}** {' '.join(header_parts)}:"]
        for msg in matches:
            ts      = msg.created_at.strftime("%Y-%m-%d %H:%M")
            preview = msg.content[:100].replace("\n", " ") or "*[no text content]*"
            lines.append(f"• **{msg.author.display_name}** [{ts}]: {preview}")
        return "\n".join(lines)

    async def _fetch_messages(self, action: dict) -> str:
        channel  = self._get_channel_or_current(action.get("channel"))
        count    = min(int(action.get("count", 20)), 50)
        messages = []
        async for msg in channel.history(limit=count):
            messages.append(msg)
        if not messages:
            return f"No messages found in **#{channel.name}**"
        lines = [f"Last {len(messages)} messages in **#{channel.name}**:"]
        for msg in reversed(messages):
            ts      = msg.created_at.strftime("%H:%M")
            preview = msg.content[:100].replace("\n", " ") or "*[no text content]*"
            lines.append(f"• **{msg.author.display_name}** [{ts}]: {preview}")
        return "\n".join(lines)

    async def _search_members(self, action: dict) -> str:
        query       = (action.get("query") or "").lower().strip()
        role_filter = (action.get("role") or "").lower().strip()
        if not query and not role_filter:
            raise ValueError("Provide a name query or role to search members")

        results = []
        for m in self.guild.members:
            if m.bot:
                continue
            name_match = query and (query in m.name.lower() or query in m.display_name.lower())
            role_match = role_filter and any(role_filter in r.name.lower() for r in m.roles)
            if name_match or role_match:
                results.append(m)

        if not results:
            desc = f"`{query}`" if query else f"role `{role_filter}`"
            return f"No members found matching {desc}"

        lines = [f"Found {len(results)} member(s):"]
        for m in results[:15]:
            roles    = [r.name for r in m.roles if r.name != "@everyone"]
            role_str = f" — {', '.join(roles)}" if roles else ""
            lines.append(f"• **{m.display_name}** (`{m.name}`){role_str}")
        if len(results) > 15:
            lines.append(f"*...and {len(results) - 15} more*")
        return "\n".join(lines)


# --- Bot Events ---------------------------------------------------------------

@bot.event
@bot.event
async def on_ready():
    print(f"[+] Bot is online as {bot.user} (ID: {bot.user.id})")
    await bot.change_presence(activity=discord.Activity(
        type=discord.ActivityType.watching,
        name="for AI commands"
    ))
    print("[+] Ready")


@bot.command(name="switch")
async def switch_command(ctx: commands.Context):
    embed = _base_embed(EMBED_COLOR, ctx.author)
    embed.title = "AI Model"
    routed = getattr(ai, "_last_routed_model", None)
    routed_line = ("\nLast routed to: `" + routed + "`") if routed else ""
    embed.description = (
        "Mode: **" + ai.model_name + "**" + routed_line + "\n\n"
        "OpenRouter automatically picks the best available free model for each request."
    )
    await ctx.send(embed=embed)

@bot.command(name="model")
async def model_command(ctx: commands.Context):
    embed = _base_embed(EMBED_COLOR, ctx.author)
    embed.title = "AI Model"
    routed = getattr(ai, "_last_routed_model", None)
    routed_line = ("\nLast routed to: `" + routed + "`") if routed else ""
    embed.description = (
        "Mode: **" + ai.model_name + "**" + routed_line + "\n\n"
        "OpenRouter automatically picks the best available free model for each request."
    )
    await ctx.send(embed=embed)
@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    is_dm      = isinstance(message.channel, discord.DMChannel)
    is_mention = bot.user in message.mentions

    if not (is_dm or is_mention):
        await bot.process_commands(message)
        return

    content = message.content
    if is_mention:
        content = re.sub(r"<@!?\d+>", "", content).strip()

    if not content:
        embed = _base_embed(EMBED_COLOR, message.author)
        embed.description = (
            "Tell me what you would like me to do.\n"
            "Example: `show me messages from Alice` or `mute JohnDoe`"
        )
        await message.reply(embed=embed)
        return

    if is_dm:
        await message.reply(embed=error_embed(
            "Please mention me inside a server so I know which server to act on.",
            message.author,
        ))
        return

    guild   = message.guild
    channel = message.channel

    # Determine category context
    category = channel.category if hasattr(channel, "category") else None

    # Send the initial "thinking" embed immediately so the user sees feedback
    status_msg = await message.reply(embed=thinking_embed(message.author))

    # --- Build rich server context ---
    server_context = build_server_context(guild, invoker=message.author)

    # Hardcoded per-message context: the full who/where/what
    server_context["current_channel"] = {
        "id":            channel.id,
        "name":          channel.name,
        "type":          str(channel.type),
        "category_id":   category.id   if category else None,
        "category_name": category.name if category else None,
    }
    server_context["invoker"] = {
        "id":           message.author.id,
        "name":         message.author.name,
        "display_name": message.author.display_name,
        "discriminator": str(message.author.discriminator),
        "roles": [r.name for r in message.author.roles if r.name != "@everyone"],
        "is_guild_owner": message.author.id == guild.owner_id,
    }
    server_context["guild"] = {
        "id":         guild.id,
        "name":       guild.name,
        "owner_id":   guild.owner_id,
        "member_count": guild.member_count,
    }

    # Last 10 messages before this one (oldest first) for reference resolution
    recent = []
    async for m in channel.history(limit=10, before=message):
        recent.append({
            "author_id":       m.author.id,
            "username":        m.author.name,          # unique @handle
            "display_name":    m.author.display_name,  # server nickname or global name
            "content":         m.content[:300],
            "is_bot":          m.author.bot,
            "timestamp":       m.created_at.strftime("%H:%M"),
        })
    recent.reverse()
    if recent:
        server_context["recent_messages"] = recent

    # Build the executor so we can pass its query handler into AI
    executor = ActionExecutor(
        guild=guild,
        invoker=message.author,
        context_channel=channel,
    )

    async def on_query_start(queries: list[dict]) -> None:
        """Update the live embed to show what Yatell is currently querying."""
        labels = [q.get("label") or q.get("type", "Querying...") for q in queries]
        await status_msg.edit(embed=thinking_embed(message.author, query_labels=labels))

    try:
        actions = await ai.parse_actions(
            user_instruction=content,
            server_context=server_context,
            query_executor=executor.execute_query,
            on_query_start=on_query_start,
        )
    except Exception as e:
        await status_msg.edit(embed=error_embed(f"AI error: {str(e)}", message.author))
        return

    if not actions:
        await status_msg.edit(embed=error_embed(
            "Could not determine any actions from your instruction. Please be more specific.",
            message.author,
        ))
        return

    # Separate conversational replies from real actions
    reply_actions  = [a for a in actions if a.get("type") == "reply_to_invoker"]
    real_actions   = [a for a in actions if a.get("type") != "reply_to_invoker"]
    reply_text     = "\n".join(a.get("content", "") for a in reply_actions).strip()

    if not real_actions:
        # Pure conversational reply — just update the status embed directly
        embed = _base_embed(EMBED_COLOR, message.author)
        embed.description = reply_text or "*(no response)*"
        await status_msg.edit(embed=embed)
        await bot.process_commands(message)
        return

    # Show initial progress embed (all actions pending)
    await status_msg.edit(embed=progress_embed(real_actions, [], message.author))

    results = await executor.execute_live(real_actions, status_msg)
    fe = final_embed(results, message.author)
    if reply_text:
        fe.add_field(name="Yatell", value=reply_text, inline=False)
    await status_msg.edit(embed=fe)

    await bot.process_commands(message)


def build_server_context(guild: discord.Guild, invoker: discord.Member | None = None) -> dict:
    """
    Build a structured snapshot of the server for the AI.
    Invoker / channel context is added inline in on_message so we always
    have the real message object available.
    """
    categories = []
    for cat in guild.categories:
        categories.append({
            "id":       cat.id,
            "name":     cat.name,
            "channels": [c.name for c in cat.channels],
        })

    channels = []
    for c in guild.channels:
        entry = {
            "name":          c.name,
            "id":            c.id,
            "type":          str(c.type),
            "category_id":   c.category_id,
            "category_name": c.category.name if c.category else None,
        }
        channels.append(entry)

    ctx = {
        "server_name": guild.name,
        "members": [
            {
                "name":         m.name,
                "display_name": m.display_name,
                "id":           m.id,
                "roles":        [r.name for r in m.roles if r.name != "@everyone"],
            }
            for m in guild.members if not m.bot
        ][:50],
        "channels":    channels[:40],
        "categories":  categories,
        "roles": [
            {"name": r.name, "id": r.id}
            for r in guild.roles if not r.managed and r.name != "@everyone"
        ][:20],
    }
    return ctx


# --- Run ----------------------------------------------------------------------
if __name__ == "__main__":
    bot.run(DISCORD_TOKEN)
