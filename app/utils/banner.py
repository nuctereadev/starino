from __future__ import annotations

import os
import tempfile
from pathlib import Path

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except Exception:  # pragma: no cover - optional dependency
    arabic_reshaper = None
    get_display = None

import qrcode
from PIL import Image, ImageDraw, ImageFont

_FONT_CANDIDATES = [
    "C:/Windows/Fonts/tahoma.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
]


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in _FONT_CANDIDATES:
        if os.path.exists(candidate):
            try:
                return ImageFont.truetype(candidate, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _persian(text: str) -> str:
    if arabic_reshaper is None or get_display is None:
        return text
    try:
        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


async def generate_referral_banner(
    *,
    user_first_name: str,
    referral_link: str,
    invited: int,
    qualified: int,
    tagline: str,
) -> str:
    width, height = 900, 420
    image = Image.new("RGB", (width, height), "#0f172a")
    draw = ImageDraw.Draw(image)
    # Gradient-ish blocks
    draw.rectangle((0, 0, width, 90), fill="#1e293b")
    draw.rectangle((0, height - 70, width, height), fill="#1e293b")

    title_font = _font(42)
    body_font = _font(26)
    small_font = _font(20)

    draw.text((40, 24), _persian("استارینو — دعوت از دوستان"), font=title_font, fill="#f8fafc")
    draw.text((40, 110), _persian(f"دعوت‌کننده: {user_first_name}"), font=body_font, fill="#e2e8f0")
    draw.text((40, 155), _persian(f"دعوت‌شده: {invited} | واجد شرایط: {qualified}"), font=body_font, fill="#e2e8f0")
    draw.text((40, 200), _persian(tagline or "خرید امن خدمات تلگرام"), font=body_font, fill="#94a3b8")
    draw.text((40, 260), _persian("لینک دعوت:"), font=small_font, fill="#cbd5e1")
    draw.text((40, 290), referral_link, font=small_font, fill="#38bdf8")

    qr = qrcode.make(referral_link or "https://t.me")
    qr = qr.resize((150, 150))
    image.paste(qr, (width - 190, 120))

    draw.text((40, height - 45), _persian("تولیدشده توسط استارینو"), font=small_font, fill="#64748b")

    from uuid import uuid4 as _u

    output = Path(tempfile.gettempdir()) / f"starino_banner_{_u().hex}.png"
    image.save(output, format="PNG")
    return str(output)
