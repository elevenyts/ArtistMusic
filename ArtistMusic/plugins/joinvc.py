# ==========================================================
#  /joinvc  /leavevc  -- sudo/owner only
#
#  Park the assistant in the voice chat of one group, or of EVERY group
#  the bot is in, so it is already "sitting" in the VC.
#
#  Usage (owner / sudo):
#     /joinvc              in bot DM  -> every group the bot is in
#                          in a group -> only that group
#     /joinvc all          every group (works from anywhere)
#     /joinvc <chat_id>    one specific group (e.g. -1001234567890)
#     /leavevc [all|id]    same targets, makes the assistant leave the VC
#
#  Notes
#   * A voice chat must already be running in the group. Assistants are
#     normally not admins, so they cannot start one.
#   * The assistant streams silence while parked. When someone uses /play
#     the existing play_media() flow leaves + rejoins with the real song.
#   * Parked chats are NOT added to db.active_calls, so /play still starts
#     playing immediately instead of "adding to queue".
# ==========================================================
import asyncio
import os
import tempfile

from pyrogram import enums, errors, filters, types
from pytgcalls import exceptions as tg_exceptions
from pytgcalls import types as tg_types

from ArtistMusic import app, config, db, logger

SILENCE_FILE = os.path.join(tempfile.gettempdir(), "artistmusic_silence.wav")
JOIN_TIMEOUT = 45      # seconds to wait for one VC join
DELAY_BETWEEN = 1.5    # seconds between groups (flood protection)
PROGRESS_EVERY = 10    # edit the progress message every N groups

PARKED: set[int] = set()     # chats where an assistant is parked (idle)
_running = False             # only one bulk job at a time


# ---------------------------------------------------------------- helpers
async def _ensure_silence_file() -> None:
    """Create a tiny silent wav (looped forever by ffmpeg) if missing."""
    if os.path.exists(SILENCE_FILE) and os.path.getsize(SILENCE_FILE) > 0:
        return
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
        "-t", "5", "-c:a", "pcm_s16le", SILENCE_FILE,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, err = await proc.communicate()
    if proc.returncode != 0 or not os.path.exists(SILENCE_FILE):
        raise RuntimeError(f"ffmpeg failed: {err.decode(errors='ignore')[:150]}")


def _silent_stream() -> tg_types.MediaStream:
    return tg_types.MediaStream(
        media_path=SILENCE_FILE,
        audio_parameters=tg_types.AudioQuality.LOW,
        audio_flags=tg_types.MediaStream.Flags.REQUIRED,
        video_flags=tg_types.MediaStream.Flags.IGNORE,
        ffmpeg_parameters="-stream_loop -1",   # never ends -> no StreamEnded
    )


async def _ensure_assistant_in_chat(chat_id: int) -> None:
    """Make sure the assistant account is a member of the group."""
    ub = await db.get_client(chat_id)
    if ub is None:
        raise RuntimeError("no assistant available")
    ub_id = getattr(ub, "id", None) or ub.me.id

    try:
        member = await app.get_chat_member(chat_id, ub_id)
        if member.status in (enums.ChatMemberStatus.BANNED,
                             enums.ChatMemberStatus.RESTRICTED):
            await app.unban_chat_member(chat_id, ub_id)
        else:
            return                       # already inside
    except errors.UserNotParticipant:
        pass

    chat = await app.get_chat(chat_id)
    if chat.username:
        link = chat.username
    else:
        link = chat.invite_link or await app.export_chat_invite_link(chat_id)

    try:
        await ub.join_chat(link)
    except errors.UserAlreadyParticipant:
        pass
    except errors.InviteRequestSent:
        await app.approve_chat_join_request(chat_id, ub_id)
    await ub.resolve_peer(chat_id)


async def _is_connected(pt, chat_id: int) -> bool:
    """Is this assistant really connected to the chat's VC right now?"""
    try:
        return bool(await pt.get_call(chat_id))
    except Exception:
        return False


async def _join_one(chat_id: int) -> tuple[str, str]:
    """
    Park the assistant in one chat's VC.
    Returns (status, detail): status in joined | already | no_vc | failed
    """
    if chat_id in db.active_calls:
        return "already", "playing music"

    # PARKED can go stale (VC closed, song ended, bot restarted) -> verify
    if chat_id in PARKED:
        try:
            if await _is_connected(await db.get_assistant(chat_id), chat_id):
                return "already", "parked"
        except Exception:
            pass
        PARKED.discard(chat_id)

    try:
        await _ensure_assistant_in_chat(chat_id)
    except errors.ChatAdminRequired:
        return "failed", "bot needs admin (invite users) to add assistant"
    except errors.FloodWait as e:
        await asyncio.sleep(min(e.value, 60))
        return "failed", f"FloodWait {e.value}s"
    except Exception as e:
        return "failed", f"assistant join: {type(e).__name__}"

    pt = await db.get_assistant(chat_id)
    for attempt in range(2):
        try:
            await asyncio.wait_for(
                pt.play(
                    chat_id=chat_id,
                    stream=_silent_stream(),
                    config=tg_types.GroupCallConfig(auto_start=False),
                ),
                timeout=JOIN_TIMEOUT,
            )
            PARKED.add(chat_id)
            return "joined", ""
        except tg_exceptions.NoActiveGroupCall:
            return "no_vc", "no voice chat running"
        except errors.FloodWait as e:
            await asyncio.sleep(min(e.value, 60))
        except asyncio.TimeoutError:
            return "failed", "timeout"
        except Exception as e:
            msg = str(e)
            if "GROUPCALL_INVALID" in msg or "NoActiveGroupCall" in type(e).__name__:
                return "no_vc", "no voice chat running"
            if attempt == 0:
                await asyncio.sleep(2)
                continue
            return "failed", f"{type(e).__name__}"
    return "failed", "unknown"


async def _leave_one(chat_id: int) -> bool:
    if chat_id in db.active_calls:       # real music is playing, don't touch
        return False
    try:
        pt = await db.get_assistant(chat_id)
        await pt.leave_call(chat_id, close=False)
    except Exception:
        pass
    PARKED.discard(chat_id)
    return True


async def _all_group_ids() -> list[int]:
    skip = {app.logger, *config.EXCLUDED_CHATS}
    return [c for c in await db.get_chats() if c < 0 and c not in skip]


def _parse_target(m: types.Message) -> tuple[str, int | None]:
    """-> ("all", None) | ("one", chat_id) | ("bad", None)"""
    arg = m.command[1].lower() if len(m.command) > 1 else ""
    if arg == "all":
        return "all", None
    if arg:
        try:
            return "one", int(arg)
        except ValueError:
            return "bad", None
    if m.chat.type == enums.ChatType.PRIVATE:
        return "all", None
    return "one", m.chat.id


async def _safe_edit(msg: types.Message, text: str) -> None:
    try:
        await msg.edit_text(text)
    except Exception:
        pass


# --------------------------------------------------------------- /joinvc
@app.on_message(filters.command(["joinvc"]) & app.sudo_filter)
async def _joinvc(_, m: types.Message):
    global _running
    if m.chat.type != enums.ChatType.PRIVATE:
        try:
            await m.delete()
        except Exception:
            pass

    mode, target = _parse_target(m)
    if mode == "bad":
        return await m.reply_text(
            "<blockquote><b>Usage</b>\n"
            "/joinvc — DM: all groups · group: this group\n"
            "/joinvc all — all groups\n"
            "/joinvc -100xxxxxxxxxx — one group</blockquote>"
        )
    if _running:
        return await m.reply_text(
            "<blockquote>⏳ Another /joinvc or /leavevc job is already running.</blockquote>"
        )

    try:
        await _ensure_silence_file()
    except Exception as e:
        return await m.reply_text(f"<blockquote>❌ {e}</blockquote>")

    chats = await _all_group_ids() if mode == "all" else [target]
    if not chats:
        return await m.reply_text("<blockquote>No groups found.</blockquote>")

    sent = await m.reply_text(
        f"<blockquote>🎧 Assistant joining voice chats…\nGroups: <b>{len(chats)}</b></blockquote>"
    )

    _running = True
    stats = {"joined": 0, "already": 0, "no_vc": 0, "failed": 0}
    failures: list[str] = []
    try:
        for i, cid in enumerate(chats, 1):
            status, detail = await _join_one(cid)
            stats[status] += 1
            if status == "failed" and len(failures) < 10:
                failures.append(f"<code>{cid}</code> — {detail}")
            if len(chats) > 1 and i % PROGRESS_EVERY == 0:
                await _safe_edit(
                    sent,
                    f"<blockquote>🎧 Progress: <b>{i}/{len(chats)}</b>\n"
                    f"✅ {stats['joined']}  ⏭ {stats['already']}  "
                    f"🔇 {stats['no_vc']}  ❌ {stats['failed']}</blockquote>",
                )
            if i < len(chats):
                await asyncio.sleep(DELAY_BETWEEN)
    finally:
        _running = False

    text = (
        "<blockquote><b>🎧 Assistant VC join — done</b>\n\n"
        f"✅ Joined: <b>{stats['joined']}</b>\n"
        f"⏭ Already in VC: <b>{stats['already']}</b>\n"
        f"🔇 No voice chat running: <b>{stats['no_vc']}</b>\n"
        f"❌ Failed: <b>{stats['failed']}</b></blockquote>"
    )
    if failures:
        text += "\n<blockquote expandable>" + "\n".join(failures) + "</blockquote>"
    await _safe_edit(sent, text)
    logger.info(f"/joinvc finished: {stats}")


# -------------------------------------------------------------- /leavevc
@app.on_message(filters.command(["leavevc"]) & app.sudo_filter)
async def _leavevc(_, m: types.Message):
    global _running
    if m.chat.type != enums.ChatType.PRIVATE:
        try:
            await m.delete()
        except Exception:
            pass

    mode, target = _parse_target(m)
    if mode == "bad":
        return await m.reply_text(
            "<blockquote><b>Usage</b>\n/leavevc [all | chat_id]</blockquote>"
        )
    if _running:
        return await m.reply_text(
            "<blockquote>⏳ Another /joinvc or /leavevc job is already running.</blockquote>"
        )

    chats = list(PARKED) if mode == "all" else [target]
    if not chats:
        return await m.reply_text("<blockquote>Assistant is not parked in any VC.</blockquote>")

    _running = True
    left = 0
    try:
        for cid in chats:
            if await _leave_one(cid):
                left += 1
            await asyncio.sleep(0.5)
    finally:
        _running = False

    await m.reply_text(
        f"<blockquote>👋 Assistant left <b>{left}</b> voice chat(s).</blockquote>"
    )
