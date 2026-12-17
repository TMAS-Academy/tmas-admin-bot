"""Report past-due work, with optional daily reminders."""

import logging
import os
from datetime import UTC, datetime, time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from database import get_pool
from formatting import send_chunked, split_message

logger = logging.getLogger(__name__)


async def overdue_lines():
    today = datetime.now(UTC).date().isoformat()
    async with get_pool().acquire() as db:
        rows = await db.fetch(
            """
            SELECT p.id, p.name, t.id, t.title, t.assignee_id, t.deadline
            FROM tasks t JOIN projects p ON p.id = t.project_id
            WHERE t.status <> 'Completed' AND t.deadline < $1
            ORDER BY p.name, p.id, t.deadline, t.id
            """,
            today,
        )

    lines = []
    previous = None
    for project_id, name, task_id, title, owner, deadline in rows:
        if project_id != previous:
            lines.append(f"**{discord.utils.escape_mentions(name)} (#{project_id})**")
            previous = project_id
        lines.append(f"#{task_id} {discord.utils.escape_mentions(title)} | <@{owner}> | due {deadline}")
    return lines


class OverdueTasks(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.channel_id = os.getenv("OVERDUE_CHANNEL_ID", "").strip()

    async def cog_load(self):
        if self.channel_id:
            if not self.channel_id.isdecimal() or int(self.channel_id) <= 0:
                logger.warning("Invalid OVERDUE_CHANNEL_ID. Daily reminders disabled.")
                return
            self.remind.start()

    def cog_unload(self):
        self.remind.cancel()

    @app_commands.guild_only()
    @app_commands.command(name="overdue-tasks", description="List overdue open tasks by project.")
    async def overdue_tasks(self, interaction: discord.Interaction):
        lines = await overdue_lines()
        await send_chunked(interaction, lines or ["No overdue tasks."])

    @tasks.loop(time=time(9, tzinfo=UTC))
    async def remind(self):
        guild = self.bot.get_guild(self.bot.guild_id)
        channel = guild and guild.get_channel(int(self.channel_id))
        if not isinstance(channel, discord.TextChannel):
            logger.warning("Overdue reminder channel unavailable in configured server.")
            return
        try:
            for chunk in split_message(await overdue_lines()):
                await channel.send(chunk, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            logger.exception("Could not send daily overdue report")

    @remind.before_loop
    async def wait_for_connection(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(OverdueTasks(bot))
