# ==========================================================
# Copyright (c) 2026 ArtistBots
# All Rights Reserved.
#
# Project      : ArtistBots API Telegram Music Bot
# Powered By   : Artist
# Channel      : https://t.me/artistbots
# ==========================================================
#
# Plugin   : Pin / unpin
# Location : ArtistMusic/Artistbots/grouphandler.py
#
#   /pin /unpin (reply)
# ==========================================================

from pyrogram import filters
from pyrogram.errors import RPCError
from pyrogram.types import Message

from ArtistMusic import app

from ._common import esc, has_privilege

_G = filters.group & ~app.bl_users


async def _allowed(client, message: Message, right: str) -> bool:
    """Caller must hold `right`; replies with the reason otherwise."""
    if not message.from_user:
        await message.reply_text("<blockquote><b>υηʜɪᴅє ʏσυʀ ᴧᴄᴄσυηᴛ ᴛσ υsє ᴛʜɪs ᴄσϻϻᴧηᴅ.</b></blockquote>")
        return False
    if not await has_privilege(client, message.chat.id, message.from_user.id, right):
        await message.reply_text(f"<blockquote>🚫  <b>ʏσυ ʟᴧᴄᴋ ᴛʜє</b> <code>{right}</code> <b>ᴘєʀϻɪssɪση.</b></blockquote>")
        return False
    return True


async def _fail(message: Message, e: Exception):
    await message.reply_text(f"<b>ғᴧɪʟєᴅ:</b> <code>{esc(str(e))}</code>")


@app.on_message(filters.command("pin") & _G)
async def pin_message(client, message: Message):
    if not await _allowed(client, message, "can_pin_messages"):
        return
    if not message.reply_to_message:
        return await message.reply_text("<b>ʀєᴘʟʏ ᴛσ ᴧ ϻєssᴧɢє ᴛσ ᴘɪη ɪᴛ.</b>")
    try:
        await client.pin_chat_message(message.chat.id, message.reply_to_message.id)
        await message.reply_text("<b>ᴘɪηηєᴅ! ✅</b>")
    except RPCError as e:
        await _fail(message, e)


@app.on_message(filters.command("unpin") & _G)
async def unpin_message(client, message: Message):
    if not await _allowed(client, message, "can_pin_messages"):
        return
    if not message.reply_to_message:
        return await message.reply_text("<b>ʀєᴘʟʏ ᴛσ ᴧ ϻєssᴧɢє ᴛσ υηᴘɪη ɪᴛ.</b>")
    try:
        await client.unpin_chat_message(message.chat.id, message.reply_to_message.id)
        await message.reply_text("<b>υηᴘɪηηєᴅ! ✅</b>")
    except RPCError as e:
        await _fail(message, e)
