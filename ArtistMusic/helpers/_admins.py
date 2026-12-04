# ==========================================================
# Copyright (c) 2026 ArtistBots
# All Rights Reserved.
#
# Project      : ArtistBots API Telegram Music Bot
# Powered By   : Artist
# Type         : API Based Telegram Music Bot
#
# Bot          : @ArtistApibot
# Channel      : https://t.me/artistbots
# GitHub       : https://github.com/elevenyts/ArtistMusic
#
# Unauthorized copying, modification, or redistribution
# of this source code without permission is prohibited.
# ==========================================================

from functools import wraps
from types import SimpleNamespace

from pyrogram import StopPropagation, enums, types
from pyrogram.errors import ChatSendPlainForbidden, ChatWriteForbidden

from ArtistMusic import app, db


ANON_ADMIN_NAME = "ᴧηση ᴧᴅϻɪη"


def is_anon_admin(m) -> bool:
    """
    True when a message was sent by an admin using "Remain Anonymous"
    (i.e. "as the group itself"). Telegram then sends from_user=None and
    sender_chat = the group. Only real admins can do this, so it's trusted.
    A channel posting into the group has a different sender_chat.id and is
    NOT treated as an anonymous admin.
    """
    if not isinstance(m, types.Message):
        return False
    sc = getattr(m, "sender_chat", None)
    return bool(not m.from_user and sc and sc.id == m.chat.id)


def get_requester(m):
    """Return an object with .id and .mention for the person who ran a command."""
    if m.from_user:
        return m.from_user
    return SimpleNamespace(
        id=m.chat.id,
        mention=ANON_ADMIN_NAME,
        first_name=ANON_ADMIN_NAME,
        username=None,
    )


def admin_check(func):
    @wraps(func)
    async def wrapper(_, update: types.Message | types.CallbackQuery, *args, **kwargs):
        async def reply(text):
            if isinstance(update, types.Message):
                try:
                    return await update.reply_text(text)
                except (ChatSendPlainForbidden, ChatWriteForbidden):
                    return
            else:
                return await update.answer(text, show_alert=True)

        if is_anon_admin(update):
            return await func(_, update, *args, **kwargs)

        if not update.from_user:
            return

        chat_id = (
            update.chat.id
            if isinstance(update, types.Message)
            else update.message.chat.id
        )
        user_id = update.from_user.id

        admins = await db.get_admins(chat_id)

        if user_id in app.sudoers:
            return await func(_, update, *args, **kwargs)

        if user_id not in admins:
            try:
                return await reply(update.lang["user_no_perms"])
            except (ChatSendPlainForbidden, ChatWriteForbidden):
                return

        return await func(_, update, *args, **kwargs)

    return wrapper


def can_manage_vc(func):
    @wraps(func)
    async def wrapper(_, update: types.Message | types.CallbackQuery, *args, **kwargs):
        chat_id = (
            update.chat.id
            if isinstance(update, types.Message)
            else update.message.chat.id
        )

        if is_anon_admin(update):
            return await func(_, update, *args, **kwargs)

        if not update.from_user:
            return

        user_id = update.from_user.id

        if user_id in app.sudoers:
            return await func(_, update, *args, **kwargs)

        if await db.is_auth(chat_id, user_id):
            return await func(_, update, *args, **kwargs)

        admins = await db.get_admins(chat_id)
        if user_id in admins:
            return await func(_, update, *args, **kwargs)

        if isinstance(update, types.Message):
            try:
                return await update.reply_text(update.lang["user_no_perms"])
            except (ChatSendPlainForbidden, ChatWriteForbidden):
                return
        else:
            return await update.answer(update.lang["user_no_perms"], show_alert=True)

    return wrapper


async def can_manage_vc_channel(chat_id: int, user_id: int) -> bool:
    """Check if user can manage VC in channel mode"""
    if user_id in app.sudoers:
        return True
    
    if await db.is_auth(chat_id, user_id):
        return True
    
    admins = await db.get_admins(chat_id)
    return user_id in admins


async def is_admin(chat_id: int, user_id: int) -> bool:
    if user_id in await db.get_admins(chat_id):
        return True
    try:
        member = await app.get_chat_member(chat_id, user_id)
        return member.status in [
            enums.ChatMemberStatus.ADMINISTRATOR,
            enums.ChatMemberStatus.OWNER,
        ]
    except:
        raise StopPropagation


async def reload_admins(chat_id: int) -> list[int]:
    try:
        admins = [
            admin
            async for admin in app.get_chat_members(
                chat_id, filter=enums.ChatMembersFilter.ADMINISTRATORS
            )
            if not admin.user.is_bot
        ]
        return [admin.user.id for admin in admins]
    except:
        return []


async def is_admin_callback(query: types.CallbackQuery) -> bool:
    if not query.from_user:
        return False
    
    user_id = query.from_user.id
    chat_id = query.message.chat.id
    
    if user_id in app.sudoers:
        return True
    
    admins = await db.get_admins(chat_id)
    return user_id in admins
