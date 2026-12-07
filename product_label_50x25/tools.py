"""Utilidades compartidas por el asistente y el reporte de etiquetas."""
import logging
import os
import re
from functools import lru_cache
from urllib.parse import quote

import odoo.modules.module

_logger = logging.getLogger(__name__)
MAX_COPIES = 500

FONT_STYLE_CHOICES = [
    ("normal", "Normal"),
    ("bold", "Negrita"),
    ("italic", "Cursiva"),
    ("bold_italic", "Negrita y Cursiva"),
]


@lru_cache(maxsize=1)
def get_font_directory():
    module_path = odoo.modules.module.get_module_path("product_label_50x25")
    if not module_path:
        return None
    relative_paths = (
        os.path.join("static", "src", "fonts"),
        os.path.join("static", "fonts"),
    )
    for relative_path in relative_paths:
        font_dir = os.path.join(module_path, relative_path)
        if os.path.isdir(font_dir) and any(
            filename.lower().endswith(".ttf") for filename in os.listdir(font_dir)
        ):
            return font_dir, relative_path.replace(os.sep, "/")
    return None


@lru_cache(maxsize=1)
def get_available_font_files():
    """Return discovered font files keyed by family and normalized style."""
    directory = get_font_directory()
    if not directory:
        return {}
    font_dir, _asset_dir = directory
    font_files = {}

    filenames = sorted(
        os.listdir(font_dir),
        key=lambda filename: "variablefont" not in filename.lower(),
    )
    for filename in filenames:
        if not filename.lower().endswith(".ttf"):
            continue
        stem = os.path.splitext(filename)[0]
        variable_match = re.fullmatch(
            r"(.+?)(?:[-_](Italic))?[-_]VariableFont(?:[-_].*)?",
            stem,
            flags=re.IGNORECASE,
        )
        if variable_match:
            family = variable_match.group(1).replace("_", " ").strip()
            italic = bool(variable_match.group(2))
            styles = ("italic", "bold_italic") if italic else ("normal", "bold")
            family_files = font_files.setdefault(family, {})
            for style in styles:
                family_files[style] = filename
            continue

        family, separator, style_name = stem.rpartition("-")
        if not separator:
            family, separator, style_name = stem.rpartition("_")
        family = family.replace("_", " ").strip()
        style_key = re.sub(r"[\s_-]", "", style_name).lower()
        if (
            not separator
            or not family
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]*", family)
        ):
            _logger.warning("Se omite el archivo de fuente con nombre no válido: %s", filename)
            continue
        if style_key in ("regular", "normal"):
            style = "normal"
        elif style_key in ("bold", "black", "extrabold", "semibold", "heavy"):
            style = "bold"
        elif style_key == "italic":
            style = "italic"
        elif style_key in ("bolditalic", "blackitalic", "extrabolditalic", "semibolditalic"):
            style = "bold_italic"
        else:
            style = None
        if not style:
            _logger.warning("Se omite el archivo de fuente con estilo no reconocido: %s", filename)
            continue
        family_files = font_files.setdefault(family, {})
        family_files[style] = filename
        if style == "bold":
            family_files.setdefault("normal", filename)

    for family_files in font_files.values():
        if "normal" not in family_files:
            family_files["normal"] = next(iter(family_files.values()))
    return font_files


@lru_cache(maxsize=1)
def get_available_fonts():
    """Return available font styles by family, with Odoo built-in fallbacks."""
    font_files = get_available_font_files()
    if font_files:
        return {
            family: tuple(sorted(styles))
            for family, styles in font_files.items()
        }
    return {"sans": ("normal", "bold"), "mono": ("normal", "bold")}


def get_default_font_family():
    fonts = get_available_fonts()
    if not get_available_font_files():
        return "sans"
    return "Roboto" if "Roboto" in fonts else sorted(fonts)[0]


def get_font_selection():
    """Return font-family choices for Odoo Selection fields."""
    fonts = get_available_fonts()
    if not get_available_font_files():
        return [("sans", "Sans (Odoo Built-in)"), ("mono", "Monoespaciada (Odoo Built-in)")]
    return [
        (family, re.sub(r"([a-z])([A-Z])", r"\1 \2", family))
        for family in sorted(fonts)
    ]


def get_font_css_family(family):
    """Build safe CSS family text from a scanned family or built-in fallback."""
    if family == "mono" and not get_available_font_files():
        return "'Courier New', Courier, monospace"
    if family == "sans" and not get_available_font_files():
        return "Arial, Helvetica, sans-serif"
    if family in get_available_font_files():
        return "'%s', sans-serif" % family
    return "'%s', sans-serif" % get_default_font_family()


def get_font_face_css():
    """Build @font-face declarations only for discovered font files."""
    styles_css = {
        "normal": ("normal", "normal"),
        "bold": ("bold", "normal"),
        "italic": ("normal", "italic"),
        "bold_italic": ("bold", "italic"),
    }
    directory = get_font_directory()
    if not directory:
        return ""
    _font_dir, asset_dir = directory
    declarations = []
    for family, styles in get_available_font_files().items():
        variable_files = {
            filename for filename in styles.values()
            if "variablefont" in filename.lower()
        }
        for filename in sorted(variable_files):
            font_style = "italic" if "italic" in filename.lower() else "normal"
            declarations.append(
                "@font-face { font-family: '%s'; "
                "src: url('/product_label_50x25/%s/%s'); "
                "font-weight: 100 900; font-style: %s; }"
                % (family, asset_dir, quote(filename), font_style)
            )
        for style, filename in styles.items():
            if filename in variable_files:
                continue
            weight, font_style = styles_css[style]
            declarations.append(
                "@font-face { font-family: '%s'; "
                "src: url('/product_label_50x25/%s/%s'); "
                "font-weight: %s; font-style: %s; }"
                % (family, asset_dir, quote(filename), weight, font_style)
            )
    return "\n".join(declarations)


_DEFAULT_FAMILY = get_default_font_family()
FONT_DEFAULTS = {
    "title_font_family": _DEFAULT_FAMILY,
    "title_font_style": "bold",
    "meta_font_family": _DEFAULT_FAMILY,
    "meta_font_style": "bold",
    "legal_font_family": _DEFAULT_FAMILY,
    "legal_font_style": "normal",
    "custom_font_family": _DEFAULT_FAMILY,
    "custom_font_style": "normal",
    "simple_text_font_family": _DEFAULT_FAMILY,
    "simple_text_font_style": "bold",
}


def is_valid_ean13(value):
    """Indica si ``value`` es un EAN-13 válido (13 dígitos y dígito de control)."""
    if not value or not isinstance(value, str):
        return False
    value = value.strip()
    if len(value) != 13 or not value.isdigit():
        return False
    digits = [int(char) for char in value]
    total = sum(digit * (3 if index % 2 else 1) for index, digit in enumerate(digits[:12]))
    return (10 - total % 10) % 10 == digits[12]