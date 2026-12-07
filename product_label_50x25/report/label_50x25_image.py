"""Render de la etiqueta 50x25 mm como PNG.

Replica la disposición de la plantilla QWeb (``report_label_50x25``): si se
cambia una, hay que mantener la otra sincronizada.
"""
import io
import logging
import os
from functools import lru_cache

import reportlab
from PIL import Image, ImageDraw, ImageFont

from ..tools import get_available_font_files, get_font_directory

_logger = logging.getLogger(__name__)

DPI = 600
PX_PER_MM = DPI / 25.4
PT_TO_MM = 25.4 / 72
LABEL_WIDTH_MM = 50
LABEL_HEIGHT_MM = 25
PAD_X_MM = 1.5
PAD_TOP_MM = 1.0
PAD_BOTTOM_MM = 0.8
FONT_DIR = os.path.join(os.path.dirname(reportlab.__file__), "fonts")

def _mm(value):
    return int(round(value * PX_PER_MM))


@lru_cache(maxsize=512)
def _get_font_path(family, style):
    """Find the selected TTF, falling back to a close available style."""
    font_files = get_available_font_files()
    family_files = font_files.get(family)
    if family_files:
        style_fallbacks = {
            "normal": ("normal", "bold", "italic", "bold_italic"),
            "bold": ("bold", "normal", "bold_italic", "italic"),
            "italic": ("italic", "normal", "bold_italic", "bold"),
            "bold_italic": ("bold_italic", "bold", "italic", "normal"),
        }
        for fallback_style in style_fallbacks.get(style, ("normal",)):
            filename = family_files.get(fallback_style)
            if filename:
                font_dir, _asset_dir = get_font_directory()
                return os.path.join(font_dir, filename)

    if family == "mono":
        base = "VeraMono"
    elif family in ("serif", "georgia"):
        base = "VeraSe"
    else:
        base = "Vera"

    suffixes = {
        "normal": ".ttf",
        "bold": "Bd.ttf",
        "italic": "It.ttf",
        "bold_italic": "BI.ttf",
    }
    candidates = [base + suffixes.get(style, ".ttf")]
    if style == "bold_italic":
        candidates.extend((base + "Bd.ttf", base + "It.ttf", base + ".ttf"))
    elif style in ("bold", "italic"):
        candidates.append(base + ".ttf")
    candidates.append("Vera.ttf")
    for filename in candidates:
        path = os.path.join(FONT_DIR, filename)
        if os.path.isfile(path):
            return path
    return os.path.join(FONT_DIR, "Vera.ttf")


@lru_cache(maxsize=512)
def _get_font(pt, family="sans", style="normal"):
    size = max(1, _mm(pt * PT_TO_MM))
    path = _get_font_path(family, style)
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        _logger.warning("Fuente %s no disponible; se usa la fuente por defecto.", path)
        return ImageFont.load_default(size)


def _line_height(font, factor=1.2):
    return int(font.size * factor)


def _fit_text(draw, text, max_width, pt, family="sans", style="normal", min_pt=4.0):
    """Reduce la fuente hasta que ``text`` quepa; si no, lo recorta con puntos."""
    font = _get_font(pt, family, style)
    while pt > min_pt and draw.textlength(text, font=font) > max_width:
        pt -= 0.25
        font = _get_font(pt, family, style)
    if draw.textlength(text, font=font) > max_width:
        while text and draw.textlength(text + "...", font=font) > max_width:
            text = text[:-1]
        text = text.rstrip() + "..."
    return text, font


def _wrap(draw, text, font, max_width):
    """Parte ``text`` en líneas que quepan en ``max_width``, respetando saltos de línea."""
    lines = []
    for paragraph in text.splitlines() or [""]:
        current = ""
        for word in paragraph.split():
            candidate = ("%s %s" % (current, word)).strip()
            if not current or draw.textlength(candidate, font=font) <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _draw_lines(draw, lines, x, y, font, bottom):
    """Dibuja ``lines`` sin pasar de ``bottom``; devuelve la nueva posición vertical."""
    step = _line_height(font)
    for line in lines:
        if y + step > bottom:
            break
        draw.text((x, y), line, font=font, fill=0, anchor="lt")
        y += step
    return y


def _get_barcode_image(env, barcode, width, height):
    """EAN-13 con dígitos legibles, generado con el mismo motor que /report/barcode."""
    png = env["ir.actions.report"].barcode(
        "EAN13", barcode, width=width, height=height, humanreadable=1, quiet=0,
    )
    image = Image.open(io.BytesIO(png)).convert("L")
    if image.size != (width, height):
        image = image.resize((width, height), Image.Resampling.LANCZOS)
    return image


def _draw_header(draw, width, values):
    pad = _mm(PAD_X_MM)
    y = _mm(PAD_TOP_MM)
    text, font = _fit_text(
        draw, values["title"], width - 2 * pad,
        values["title_font_size"], values["title_font_family"],
        values["title_font_style"],
    )
    draw.text((width // 2, y), text, font=font, fill=0, anchor="mt")
    y += _line_height(font, 1.1) + _mm(0.3)
    thickness = max(1, _mm(0.2))
    draw.rectangle([pad, y, width - pad, y + thickness - 1], fill=0)
    return y + thickness


def _draw_general(env, image, draw, values):
    width, height = image.size
    pad = _mm(PAD_X_MM)
    inner = width - 2 * pad
    bottom = height - _mm(PAD_BOTTOM_MM)

    y = _draw_header(draw, width, values) + _mm(0.4)
    meta_font = _get_font(
        6.5, values["meta_font_family"], values["meta_font_style"],
    )
    draw.text((pad + inner * 0.25, y), "%s %s" % (values.get("lot_caption", "Lote:"), values["lot_name"]),
              font=meta_font, fill=0, anchor="mt")
    draw.text((pad + inner * 0.75, y), "%s %s" % (values.get("expiry_caption", "F.V:"), values["expiry_text"]),
              font=meta_font, fill=0, anchor="mt")
    y += _line_height(meta_font) + _mm(0.4)

    column_width = int(inner * 0.44) - _mm(1)
    legal_font = _get_font(
        4.8, values["legal_font_family"], values["legal_font_style"],
    )
    text_y = y
    for legal_text in (values["invima_registry"], values["distributor"]):
        if legal_text:
            lines = _wrap(draw, legal_text.upper(), legal_font, column_width)
            text_y = _draw_lines(draw, lines, pad, text_y, legal_font, bottom)
    if values["custom_text"]:
        custom_font = _get_font(
            4.2, values["custom_font_family"], values["custom_font_style"],
        )
        lines = _wrap(draw, values["custom_text"], custom_font, column_width)
        _draw_lines(draw, lines, pad, text_y + _mm(1), custom_font, bottom)

    barcode_width = int(inner * 0.56)
    barcode_height = max(_mm(5), min(_mm(14), bottom - y))
    barcode = _get_barcode_image(env, values["barcode"], barcode_width, barcode_height)
    image.paste(barcode, (width - pad - barcode_width, bottom - barcode_height))
    if values.get("approx_weight"):
        weight_font = _get_font(
            4.5, values["legal_font_family"], values["legal_font_style"],
        )
        draw.text(
            (pad, bottom), values["approx_weight"],
            font=weight_font, fill=0, anchor="lb",
        )


def _draw_simple(env, image, draw, values):
    width, height = image.size
    pad = _mm(PAD_X_MM)
    inner = width - 2 * pad
    bottom = height - _mm(PAD_BOTTOM_MM)

    y = _draw_header(draw, width, values)
    if values["simple_text"]:
        y += _mm(0.5)
        text, font = _fit_text(
            draw, values["simple_text"], inner, 6.5,
            values["simple_text_font_family"], values["simple_text_font_style"],
        )
        draw.text((width // 2, y), text, font=font, fill=0, anchor="mt")
        y += _line_height(font) + _mm(0.5)
    y += _mm(0.3)

    barcode_height = max(_mm(5), bottom - y)
    barcode = _get_barcode_image(env, values["barcode"], inner, barcode_height)
    image.paste(barcode, (pad, y))


def render_label_png(env, values, target_dpi=None, preview_mode=False):
    """Genera el PNG de la etiqueta a partir de los valores del reporte.

    Args:
        env: entorno de Odoo (se usa para generar el código de barras).
        values (dict): resultado de ``_get_report_values`` del reporte.
        target_dpi (int, opcional): resolución de salida; por defecto usa 600 DPI.
        preview_mode (bool): omite la rotación para mantener el preview horizontal.

    Returns:
        bytes: imagen PNG; si ``values['rotate']`` es verdadero, girada 90° (horario).
    """
    if target_dpi is not None and target_dpi <= 0:
        raise ValueError("target_dpi debe ser mayor que cero.")

    image = Image.new("L", (_mm(LABEL_WIDTH_MM), _mm(LABEL_HEIGHT_MM)), 255)
    draw = ImageDraw.Draw(image)
    if values.get("label_type") == "simple":
        _draw_simple(env, image, draw, values)
    else:
        _draw_general(env, image, draw, values)
    if values.get("rotate") and not preview_mode:
        image = image.rotate(-90, expand=True)

    save_dpi = DPI
    if target_dpi is not None and target_dpi != DPI:
        ratio = target_dpi / DPI
        new_size = (int(image.width * ratio), int(image.height * ratio))
        image = image.resize(new_size, Image.Resampling.LANCZOS)
        save_dpi = target_dpi

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", dpi=(save_dpi, save_dpi))
    return buffer.getvalue()
