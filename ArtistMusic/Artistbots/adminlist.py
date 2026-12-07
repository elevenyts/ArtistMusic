# ==========================================================
# Copyright (c) 2026 ArtistBots
# All Rights Reserved.
#
# Project      : ArtistBots API Telegram Music Bot
# Powered By   : Artist
# Channel      : https://t.me/artistbots
# ==========================================================
#
# Plugin   : Admin list
# Location : ArtistMusic/Artistbots/adminlist.py
#
#   /staff | /admins | /adminlist     - list the group's admins
#   (/bots already exists in ArtistMusic - not duplicated here)
# ==========================================================

import asyncio
import html

from pyrogram import StopPropagation, enums, filters
from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import ChannelInvalid, ChatAdminRequired, FloodWait
from pyrogram.types import Message

from ArtistMusic import app


def _mention_html(user) -> str:
    name = html.escape((user.first_name or "υsєʀ").strip())
    return f'<a href="tg://user?id={user.id}">{name}</a>'


# group=-1 + StopPropagation: ArtistMusic's /admin mention plugin matches any text
# containing "/admin" (so it would also fire on /admins and /adminlist).
@app.on_message(filters.command(["admins", "staff", "adminlist"]) & filters.group & ~app.bl_users, group=-1)
async def list_admins(client, message: Message):
    text = f"<b>👑  ᴧᴅϻɪηs σғ {html.escape(message.chat.title or 'ᴛʜɪs ᴄʜᴧᴛ')}:</b>\n\n"
    try:
        async for m in client.get_chat_members(message.chat.id, filter=enums.ChatMembersFilter.ADMINISTRATORS):
            if not m.user or m.user.is_bot:
                continue
            line = f"👤 {_mention_html(m.user)}"
            if m.custom_title:
                line += f" — <code>{html.escape(m.custom_title)}</code>"
            if m.status == ChatMemberStatus.OWNER:
                line = "👑 " + line
            text += line + "\n"
        await message.reply_text(text)
    except FloodWait as e:
        await asyncio.sleep(e.value)
    except (ChannelInvalid, ChatAdminRequired):
        await message.reply_text("<blockquote>➠  <b>ɪ ηєєᴅ ᴧᴅϻɪη ʀɪɢʜᴛs ᴛσ ʟɪsᴛ ᴧᴅϻɪηs ʜєʀє.</b></blockquote>")
    raise StopPropagation
