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
import os
import re
import asyncio
import aiohttp
from PIL import (
    Image,
    ImageDraw,
    ImageEnhance,
    ImageFilter,
    ImageFont,
    ImageStat,
)
from ArtistMusic import config
from ArtistMusic.helpers import Track

SIZE = (1280, 720)
BRAND_TEXT = "ArtistBots"
WATERMARK_CORNER = "top-right"   # top-left | top-right | bottom-left | bottom-right
WHITE = (255, 255, 255, 255)
SOFT_WHITE = (255, 255, 255, 190)
RED_COLOR = (230, 57, 53, 255)
ACCENT_COLOR = (255, 196, 61, 255)

# all bundled assets live in ArtistMusic/Artist_assets/
ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Artist_assets")
FONT_DIR = os.path.join(ASSETS_DIR, "fonts")

# fonts (bundled first, system fallbacks after)
BOLD_FONTS = [
    os.path.join(FONT_DIR, "Raleway-Bold.ttf"),
    os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf"),
]
LIGHT_FONTS = [
    os.path.join(FONT_DIR, "Inter-Light.ttf"),
    os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf"),
]
# used when title has Hindi / CJK / other non-latin characters
UNICODE_FONTS = [
    # bundled Hindi / Devanagari-capable font (works even if the server has no system fonts)
    os.path.join(FONT_DIR, "FreeSansBold.ttf"),
    "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf"),
]


def _load_font(paths, size):
    for p in paths:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _is_latin(text: str) -> bool:
    return all(ord(c) < 0x250 or not c.isalpha() for c in text)


def _fit_text(draw, text, font, max_w):
    """Trim text with an ellipsis so it fits in max_w pixels."""
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    if " " in text:  # prefer cutting at a word boundary
        text = text.rsplit(" ", 1)[0]
    return text.rstrip(" -|,(") + "…"


def _wrap_two_lines(draw, text, font, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
        if len(lines) == 2:
            break
    if len(lines) < 2 and cur:
        lines.append(cur)
    lines = lines[:2]
    # anything left over (or a single huge word) gets an ellipsis on the last line
    if " ".join(lines) != text.strip() and lines:
        lines[-1] = _fit_text(draw, lines[-1] + " …", font, max_w)
    return [_fit_text(draw, ln, font, max_w) for ln in lines] or [""]


def _rounded_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
    return m


def _dominant_accent(img: Image.Image):
    """Pick a vivid accent colour from the cover (used for progress bar / glow)."""
    small = img.convert("RGB").resize((48, 48))
    small = ImageEnhance.Color(small).enhance(2.0)
    best, best_score = (255, 196, 61), -1
    for (r, g, b) in small.getdata():
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / (mx + 1)
        score = sat * (mx / 255)
        if score > best_score and mx > 110:
            best, best_score = (r, g, b), score
    return best


class Thumbnail:
    def __init__(self):
        self.title_font = _load_font(BOLD_FONTS, 54)
        self.title_font_uni = _load_font(UNICODE_FONTS, 50)
        self.artist_font = _load_font(LIGHT_FONTS, 34)
        self.small_font = _load_font(BOLD_FONTS, 26)
        self.brand_font = _load_font(BOLD_FONTS, 28)
        self.tag_font = _load_font(BOLD_FONTS, 22)
        self.info_font = _load_font(BOLD_FONTS, 30)
        self.line_font = _load_font(LIGHT_FONTS, 27)
        self.time_font = _load_font(BOLD_FONTS, 28)
        self.uni_small = _load_font(UNICODE_FONTS, 28)

    async def save_thumb(self, output_path: str, url: str):
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as resp:
                with open(output_path, "wb") as f:
                    f.write(await resp.read())
        return output_path

    async def generate(self, song: Track, size=SIZE) -> str:
        try:
            temp = f"cache/temp_{song.id}.jpg"
            output = f"cache/{song.id}_v4.jpg"
            if os.path.exists(output):
                return output
            await self.save_thumb(temp, song.thumbnail)
            return await asyncio.get_event_loop().run_in_executor(
                None,
                self._generate_sync,
                temp,
                output,
                song,
                size
            )
        except Exception:
            return config.DEFAULT_THUMB

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _strip_bars(img: Image.Image) -> Image.Image:
        """Drop solid black letterbox bars (YouTube hqdefault is 4:3 with bars top/bottom)."""
        g = img.convert("L")
        w, h = g.size
        thr = 12

        def dark_row(y):
            return max(g.crop((0, y, w, y + 1)).getdata()) <= thr

        top = 0
        while top < h // 4 and dark_row(top):
            top += 1
        bottom = h
        while bottom > h - h // 4 and dark_row(bottom - 1):
            bottom -= 1
        if top > 2 or (h - bottom) > 2:
            return img.crop((0, top, w, bottom))
        return img

    @staticmethod
    def _to_16_9(img: Image.Image, size) -> Image.Image:
        """Centre-crop to 16:9 (no blur, no padding), then resize to the output size."""
        w, h = img.size
        target = size[0] / size[1]
        if w / h > target:            # too wide -> trim the sides
            nw = int(h * target)
            left = (w - nw) // 2
            img = img.crop((left, 0, left + nw, h))
        else:                         # too tall -> trim top/bottom
            nh = int(w / target)
            top = (h - nh) // 2
            img = img.crop((0, top, w, top + nh))
        return img.resize(size, Image.LANCZOS)

    def _draw_watermark(self, img: Image.Image):
        """Small bot-name watermark pill in one corner (see WATERMARK_CORNER)."""
        img = img.convert("RGBA")
        W, H = img.size
        draw = ImageDraw.Draw(img, "RGBA")
        tw = draw.textlength(BRAND_TEXT, font=self.tag_font)
        pad_x, h, dot, margin = 14, 38, 10, 22
        pw = int(tw + pad_x * 2 + dot + 8)
        x0 = margin if "left" in WATERMARK_CORNER else W - margin - pw
        y0 = margin if "top" in WATERMARK_CORNER else H - margin - h
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(
            (x0, y0, x0 + pw, y0 + h), radius=h // 2, fill=(0, 0, 0, 120))
        img.alpha_composite(layer)
        draw = ImageDraw.Draw(img, "RGBA")
        cy = y0 + h // 2
        draw.ellipse((x0 + pad_x, cy - dot // 2, x0 + pad_x + dot, cy + dot // 2), fill=RED_COLOR)
        draw.text((x0 + pad_x + dot + 8, cy), BRAND_TEXT, font=self.tag_font, fill=WHITE, anchor="lm")
        return img.convert("RGB")

    # --------------------------------------------------------------- main
    def _generate_sync(self, temp: str, output: str, song: Track, size=SIZE) -> str:
        try:
            with Image.open(temp) as temp_img:
                cover = temp_img.convert("RGB")

            cover = self._strip_bars(cover)
            frame = self._to_16_9(cover, size)
            frame = self._draw_watermark(frame)
            frame.save(output, quality=95)
            try:
                os.remove(temp)
            except OSError:
                pass
            return output
        except Exception:
            return config.DEFAULT_THUMB
