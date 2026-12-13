"""Update the supplied fields of an existing task."""

import math
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from commands.create_task import VALID_PRIORITIES
from database import get_pool
from formatting import format_hours, parse_iso_date, send_chunked


class EditTask(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.guild_only()
    @app_commands.command(name="edit-task", description="Update or reassign an existing task.")
    @app_commands.describe(
        task_id="ID of the task to edit.",
        deadline="New deadline in YYYY-MM-DD format.",
        estimated_hours="Positive estimated hours.",
    )
    async def edit_task(
        self,
        interaction: discord.Interaction,
        task_id: int,
        title: str | None = None,
        description: str | None = None,
        assignee: discord.Member | None = None,
        priority: Literal["Low", "Medium", "High"] | None = None,
        deadline: str | None = None,
        estimated_hours: float | None = None,
    ):
        try:
            if title is not None and not title.strip():
                raise ValueError("Task title cannot be empty.")
            if priority is not None and priority not in VALID_PRIORITIES:
                raise ValueError("Choose Low, Medium or High.")
            if deadline is not None:
                deadline = parse_iso_date(deadline)
            if estimated_hours is not None and (
                not math.isfinite(estimated_hours) or estimated_hours <= 0
            ):
                raise ValueError("Estimated hours must be a positive number.")
            fields = {
                "title": title.strip() if title is not None else None,
                "description": description.strip() if description is not None else None,
                "assignee_id": assignee.id if assignee else None,
                "priority": priority,
                "deadline": deadline,
                "estimated_hours": estimated_hours,
            }
            updates = {key: value for key, value in fields.items() if value is not None}
            if not updates:
                raise ValueError("Supply at least one field to edit.")
        except ValueError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return

        # Column names come from the fixed mapping above. Bind every user value.
        assignments = ", ".join(
            f"{column} = ${index}" for index, column in enumerate(updates, start=2)
        )
        async with get_pool().acquire() as db:
            result = await db.fetchrow(
                f"UPDATE tasks SET {assignments} WHERE id = $1 RETURNING id",
                task_id, *updates.values(),
            )
        if result is None:
            await interaction.response.send_message(
                f"Task #{task_id} does not exist.", ephemeral=True
            )
            return

        changes = [f"Updated task #{task_id}."]
        if estimated_hours is not None:
            changes.append(f"Estimated hours: {format_hours(estimated_hours)}")
        await send_chunked(interaction, changes)


async def setup(bot):
    await bot.add_cog(EditTask(bot))
