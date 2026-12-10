import io
import re
from pathlib import Path

import qrcode
from django.conf import settings
from django.core.files.base import ContentFile
from django.urls import reverse
from PIL import Image, ImageDraw, ImageFont

ORANGE = '#FF6B00'
LIGHT_ORANGE = '#FFA366'
GREEN = '#008000'
LIGHT_GREEN = '#4CAF50'


def _load_sporty_font(size: int) -> ImageFont.ImageFont:
    """Load a bold italic/oblique sans-serif font with cross-platform fallbacks."""
    font_candidates = [
        'arialbi.ttf',
        'segoeuiz.ttf',
        'calibriz.ttf',
        'DejaVuSans-BoldOblique.ttf',
        'LiberationSans-BoldItalic.ttf',
        'arialbd.ttf',
        'DejaVuSans-Bold.ttf',
    ]
    search_dirs = [
        Path('C:/Windows/Fonts'),
        Path('/usr/share/fonts/truetype/dejavu'),
        Path('/usr/share/fonts/truetype/liberation'),
    ]

    for font_name in font_candidates:
        try:
            return ImageFont.truetype(font_name, size=size)
        except OSError:
            pass
        for font_dir in search_dirs:
            candidate = font_dir / font_name
            if candidate.exists():
                try:
                    return ImageFont.truetype(str(candidate), size=size)
                except OSError:
                    pass

    return ImageFont.load_default(size=size)


def _draw_speed_arrow(
    draw: ImageDraw.ImageDraw,
    x_start: int,
    x_end: int,
    y_center: int,
    color: str,
) -> None:
    """Draw sleek horizontal speed dashes leading into a right-pointing arrow."""
    # Trailing speed dashes on the left
    draw.rectangle([(x_start, y_center - 2), (x_start + 16, y_center + 2)], fill=color)
    draw.rectangle([(x_start + 24, y_center - 2), (x_start + 54, y_center + 2)], fill=color)

    # Main shaft + angled arrowhead pointing right
    shaft_start = x_start + 64
    shaft_end = x_end - 22
    arrow_points = [
        (shaft_start, y_center - 2),
        (shaft_end, y_center - 2),
        (shaft_end - 6, y_center - 7),
        (x_end, y_center),
        (shaft_end - 6, y_center + 7),
        (shaft_end, y_center + 2),
        (shaft_start, y_center + 2),
    ]
    draw.polygon(arrow_points, fill=color)


def generate_vehicle_qr_sticker(vehicle, request=None) -> str:
    """
    Generate a two-tone Orange & Green automotive SPACE MALL QR sticker PNG
    with no shop, vehicle, or owner text, and save it to vehicle.qr_code.
    """
    verify_path = reverse('verify_vehicle', args=[vehicle.qr_token])
    base_url = getattr(
        settings,
        'PUBLIC_BASE_URL',
        'https://mikhilab.pythonanywhere.com',
    ).rstrip('/')
    verify_url = f'{base_url}{verify_path}'

    width = 600
    height = 620
    outer_radius = 28
    border_width = 12
    inner_radius = 18

    # 2x supersampled card frame for smooth anti-aliased rounded split border
    scale = 2
    sw, sh = width * scale, height * scale
    outer_mask = Image.new('L', (sw, sh), 0)
    ImageDraw.Draw(outer_mask).rounded_rectangle(
        [(0, 0), (sw - 1, sh - 1)],
        radius=outer_radius * scale,
        fill=255,
    )

    border_canvas = Image.new('RGBA', (sw, sh), (0, 0, 0, 0))
    border_draw = ImageDraw.Draw(border_canvas)
    # Top & Left in Orange (#FF6B00), Bottom & Right in Green (#008000)
    border_draw.polygon([(0, 0), (sw - 1, 0), (0, sh - 1)], fill=ORANGE)
    border_draw.polygon([(sw - 1, 0), (sw - 1, sh - 1), (0, sh - 1)], fill=GREEN)

    # White interior card
    inner_box = [
        (border_width * scale, border_width * scale),
        (sw - 1 - border_width * scale, sh - 1 - border_width * scale),
    ]
    border_draw.rounded_rectangle(
        inner_box,
        radius=inner_radius * scale,
        fill='#FFFFFF',
    )
    border_canvas.putalpha(outer_mask)

    sticker = border_canvas.resize((width, height), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(sticker)

    # Top Header Logo: speed arrows + bold sporty italic "SPACE MALL"
    header_font = _load_sporty_font(44)
    space_text = 'SPACE'
    mall_text = 'MALL'

    space_bbox = draw.textbbox((0, 0), space_text, font=header_font)
    mall_bbox = draw.textbbox((0, 0), mall_text, font=header_font)
    space_w = space_bbox[2] - space_bbox[0]
    mall_w = mall_bbox[2] - mall_bbox[0]
    word_gap = 14
    total_text_w = space_w + word_gap + mall_w

    text_x = (width - total_text_w) // 2
    text_y = 54

    _draw_speed_arrow(draw, text_x - 16, text_x + total_text_w + 16, 40, ORANGE)
    draw.text((text_x, text_y), space_text, font=header_font, fill=ORANGE)
    draw.text((text_x + space_w + word_gap, text_y), mall_text, font=header_font, fill=GREEN)
    _draw_speed_arrow(draw, text_x - 16, text_x + total_text_w + 16, 114, GREEN)

    # Decorative diagonal side stripes inside left (Orange) & right (Green) inner edges
    left_edge = border_width
    right_edge = width - border_width - 1

    draw.polygon(
        [(left_edge, 215), (left_edge + 36, 180), (left_edge + 36, 232), (left_edge, 267)],
        fill=ORANGE,
    )
    draw.polygon(
        [(left_edge, 287), (left_edge + 36, 252), (left_edge + 36, 304), (left_edge, 339)],
        fill=LIGHT_ORANGE,
    )

    draw.polygon(
        [(right_edge - 36, 180), (right_edge, 215), (right_edge, 267), (right_edge - 36, 232)],
        fill=GREEN,
    )
    draw.polygon(
        [(right_edge - 36, 252), (right_edge, 287), (right_edge, 339), (right_edge - 36, 304)],
        fill=LIGHT_GREEN,
    )

    # Centered crisp black-and-white scannable QR code with clean white padding
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=1,
        border=2,
    )
    qr.add_data(verify_url)
    qr.make(fit=True)
    qr_raw = qr.make_image(fill_color='#000000', back_color='#FFFFFF').convert('RGB')

    module_scale = max(1, 390 // qr_raw.width)
    qr_size = qr_raw.width * module_scale
    qr_resized = qr_raw.resize((qr_size, qr_size), Image.Resampling.NEAREST)

    qr_x = (width - qr_size) // 2
    qr_y = 148 + (430 - qr_size) // 2
    sticker.paste(qr_resized, (qr_x, qr_y))

    buffer = io.BytesIO()
    sticker.save(buffer, format='PNG')
    buffer.seek(0)

    safe_vehicle_number = re.sub(r'[^A-Za-z0-9_-]', '_', vehicle.vehicle_number.strip())
    filename = f'qr_{safe_vehicle_number}.png'

    if vehicle.qr_code:
        vehicle.qr_code.delete(save=False)

    vehicle.qr_code.save(filename, ContentFile(buffer.getvalue()), save=False)
    vehicle.__class__.objects.filter(pk=vehicle.pk).update(qr_code=vehicle.qr_code.name)

    return vehicle.qr_code.name
