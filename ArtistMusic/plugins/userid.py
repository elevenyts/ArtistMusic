# ==========================================================
# Copyright (c) 2026 ArtistBots
# All Rights Reserved.
#
# Project      : ArtistBots API Telegram Music Bot
# Powered By   : Artist
#
# Channel      : https://t.me/artistbots
# GitHub       : https://github.com/elevenyts/ArtistMusic
# ==========================================================
import html

from pyrogram import StopPropagation, filters, types
from pyrogram.enums import ChatType, ParseMode

from ArtistMusic import app, logger
from ArtistMusic.helpers import utils


def _msg_link(msg: types.Message):
    """message.link is None (or can raise) in private chats / basic groups."""
    try:
        return msg.link
    except Exception:
        return None


def _line(label: str, value, url: str | None = None) -> str:
    title = f'<a href="{url}">{label}</a>' if url else label
    return f"<b>{title}</b> <code>{value}</code>\n"


def _forward_chat(msg: types.Message):
    """Source group/channel of a forwarded message (old + new Kurigram fields), else None."""
    origin = getattr(msg, "forward_origin", None)
    return (
        getattr(msg, "forward_from_chat", None)
        or getattr(origin, "chat", None)          # channel forward
        or getattr(origin, "sender_chat", None)   # group forward (anonymous admin / sent as group)
    )


def _fwd_label(fchat) -> str:
    """Label by source type: group/supergroup -> ɢʀᴏᴜᴘ, everything else (channel) -> ᴄʜᴀɴɴᴇʟ."""
    kind = "ɢʀᴏᴜᴘ" if getattr(fchat, "type", None) in (ChatType.GROUP, ChatType.SUPERGROUP) else "ᴄʜᴀɴɴᴇʟ"
    name = html.escape(getattr(fchat, "title", "") or "")
    return f"ғᴏʀᴡᴀʀᴅᴇᴅ {kind} ɪᴅ ({name}):"


def _forward_user(msg: types.Message):
    """Original sender of a forwarded message (user), else None."""
    origin = getattr(msg, "forward_origin", None)
    return getattr(msg, "forward_from", None) or getattr(origin, "sender_user", None)


def _forward_hidden_name(msg: types.Message):
    """Name only (no ID) when the sender hid their account via forward privacy."""
    origin = getattr(msg, "forward_origin", None)
    return getattr(msg, "forward_sender_name", None) or getattr(origin, "sender_user_name", None)


def _user_card(user) -> str:
    name = html.escape(" ".join(filter(None, [user.first_name, getattr(user, "last_name", None)])) or "ᴜɴᴋɴᴏᴡɴ")
    uname = getattr(user, "username", None)
    text = f"<b>ɴᴀᴍᴇ:</b> <code>{name}</code>\n"
    text += f"<b>ᴜsᴇʀɴᴀᴍᴇ:</b> <code>{'@' + uname if uname else 'ɴᴏɴᴇ'}</code>\n"
    text += f"<b>ᴜsᴇʀ ɪᴅ:</b> <code>{user.id}</code>\n"
    text += f'<b>ᴍᴇɴᴛɪᴏɴ:</b> <a href="tg://user?id={user.id}">{name}</a>\n'
    return text


@app.on_message(filters.private & filters.forwarded & ~app.bl_users, group=-5)
async def auto_forward_id(client, message: types.Message):
    """Forward a group/channel message to the bot's DM -> only name + ID is sent back.

    Runs before every other handler and stops propagation, so a forwarded text like
    "/play ..." or "/start" can never trigger any other automatic reply.
    """
    fchat = _forward_chat(message)
    fuser = None if fchat else _forward_user(message)
    hidden = None if (fchat or fuser) else _forward_hidden_name(message)
    if fchat or fuser or hidden:
        if fchat:
            text = _line(_fwd_label(fchat), fchat.id)
        elif fuser:
            text = _user_card(fuser)
        else:
            text = f"<b>ɴᴀᴍᴇ:</b> <code>{html.escape(hidden)}</code>\n<b>ᴜsᴇʀ ɪᴅ:</b> <code>ʜɪᴅᴅᴇɴ (ꜰᴏʀᴡᴀʀᴅ ᴘʀɪᴠᴀᴄʏ)</code>\n"
        try:
            # quote=False -> plain message, not a reply to the forwarded post
            await utils.reply(message, text=text, quote=False, parse_mode=ParseMode.HTML)
        except Exception as e:
            logger.warning(f"auto forward id failed: {e}")
    raise StopPropagation


@app.on_message(filters.command("id") & ~app.bl_users)
async def getid(client, message: types.Message):
    chat = message.chat
    reply = message.reply_to_message

    text = _line("ᴍᴇssᴀɢᴇ ɪᴅ:", message.id, _msg_link(message))

    # from_user is None for anonymous admins / channel posts
    if message.from_user:
        uid = message.from_user.id
        text += _line("ʏᴏᴜʀ ɪᴅ:", uid, f"tg://user?id={uid}")
    elif message.sender_chat:
        text += _line("sᴇɴᴅᴇʀ ᴄʜᴀᴛ ɪᴅ:", message.sender_chat.id)

    # /id @username  or  /id 123456789
    if len(message.command) > 1:
        arg = message.command[1].strip()
        if arg.lstrip("-").isdigit():
            arg = int(arg)
        try:
            user = await client.get_users(arg)
            text += _line("ᴜsᴇʀ ɪᴅ:", user.id, f"tg://user?id={user.id}")
        except Exception:
            try:
                target = await client.get_chat(arg)
                text += _line("ᴄʜᴀᴛ ɪᴅ:", target.id)
            except Exception:
                return await utils.reply(
                    message,
                    text="ᴛʜɪs ᴜsᴇʀ ᴏʀ ᴄʜᴀᴛ ᴅᴏᴇsɴ'ᴛ ᴇxɪsᴛ.",
                    quote=True,
                )

    # chat.username is None for private groups -> no link in that case
    chat_url = f"https://t.me/{chat.username}" if getattr(chat, "username", None) else None
    text += _line("ᴄʜᴀᴛ ɪᴅ:", chat.id, chat_url) + "\n"

    if reply:
        text += _line("ʀᴇᴘʟɪᴇᴅ ᴍᴇssᴀɢᴇ ɪᴅ:", reply.id, _msg_link(reply))
        if reply.from_user:
            rid = reply.from_user.id
            text += _line("ʀᴇᴘʟɪᴇᴅ ᴜsᴇʀ ɪᴅ:", rid, f"tg://user?id={rid}")
        elif reply.sender_chat:
            text += _line("ʀᴇᴘʟɪᴇᴅ ᴄʜᴀᴛ/ᴄʜᴀɴɴᴇʟ ɪᴅ:", reply.sender_chat.id)

        # forwarded message: old (forward_from_chat) and new (forward_origin) Kurigram fields
        origin = getattr(reply, "forward_origin", None)
        # channel forward -> origin.chat ; group (anonymous admin / sent as group) forward -> origin.sender_chat
        fchat = _forward_chat(reply)
        fuser = getattr(reply, "forward_from", None) or getattr(origin, "sender_user", None)
        if fchat:
            text += "\n" + _line(_fwd_label(fchat), fchat.id)
        if fuser:
            text += _line("ғᴏʀᴡᴀʀᴅᴇᴅ ᴜsᴇʀ ɪᴅ:", fuser.id, f"tg://user?id={fuser.id}")

    try:
        await utils.reply(message, text=text, quote=True, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.warning(f"/id reply failed in {chat.id}: {e}")
