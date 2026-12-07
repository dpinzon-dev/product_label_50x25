from odoo import _, api, fields, models
from odoo.exceptions import UserError
from markupsafe import Markup

from ..tools import (
    FONT_DEFAULTS, FONT_STYLE_CHOICES, MAX_COPIES, get_font_css_family,
    get_font_face_css, is_valid_ean13,
)

LABEL_TYPES = ("general", "simple")
DEFAULT_PREVIEW_BARCODE = "2900000000650"  # EAN-13 de muestra válido


class ReportLabel50x25(models.AbstractModel):
    _name = "report.product_label_50x25.report_label_50x25"
    _description = "Reporte etiqueta 50x25 mm"

    # ---------- helpers ----------

    @api.model
    def _get_title_font_size(self, title, label_type):
        """Tamaño de fuente (pt) del título según su longitud."""
        length = len(title)
        if label_type == "simple":
            sizes = ((12, 13), (16, 11), (22, 9), (30, 7.5))
            default = 6
        else:
            sizes = ((16, 9), (24, 7.5), (34, 6.5))
            default = 5.5
        for max_length, size in sizes:
            if length <= max_length:
                return size
        return default

    @api.model
    def _font_style(self, family, style):
        css_family = get_font_css_family(family)
        valid_styles = {choice[0] for choice in FONT_STYLE_CHOICES}
        if style not in valid_styles:
            style = "normal"
        css_weight = "bold" if "bold" in style else "normal"
        css_style = "italic" if "italic" in style else "normal"
        return "font-family: %s; font-weight: %s; font-style: %s;" % (
            css_family, css_weight, css_style,
        )

    @api.model
    def _apply_fonts(self, values, data):
        for section in ("title", "meta", "legal", "custom", "simple_text"):
            family_name = "%s_font_family" % section
            style_name = "%s_font_style" % section
            family = data.get(family_name) or FONT_DEFAULTS[family_name]
            style = data.get(style_name) or FONT_DEFAULTS[style_name]
            values[family_name] = family
            values[style_name] = style
            values["%s_style" % section] = self._font_style(family, style)
        values["title_style"] = "font-size: %spt; %s" % (
            values["title_font_size"], values["title_style"],
        )
        return values

    @api.model
    def _build_values(self, docids, data, product, barcode, title, label_type, rotate, quantity):
        """Construye el dict de valores a partir de datos ya validados."""
        try:
            expiry_date = fields.Date.to_date(data.get("expiry_date"))
        except (TypeError, ValueError):
            expiry_date = False

        title = (data.get("label_title") or "").strip() or title
        values = {
            "doc_ids": docids,
            "doc_model": "product.product",
            "label_type": label_type,
            "rotate": rotate,
            "page_width": 25 if rotate else 50,
            "page_height": 50 if rotate else 25,
            "title": title,
            "title_font_size": self._get_title_font_size(title, label_type),
            "approx_weight": (data.get("approx_weight") or "").strip(),
            "barcode": barcode,
            "lot_name": (data.get("lot_name") or "").strip(),
            "expiry_text": expiry_date.strftime("%d/%m/%Y") if expiry_date else "",
            "lot_caption": _("Lote:"),
            "expiry_caption": _("F.V:"),
            "simple_text": (data.get("simple_text") or "").strip(),
            "invima_registry": (data.get("invima_registry") or "").strip(),
            "distributor": (data.get("distributor") or "").strip(),
            "custom_text": (data.get("custom_text") or "").strip(),
            "copies": range(max(1, min(quantity, MAX_COPIES))),
            "css_fonts": Markup(get_font_face_css()),
        }
        return self._apply_fonts(values, data)

    # ---------- API oficial del reporte ----------

    @api.model
    def _get_report_values(self, docids, data=None):
        data = data or {}
        try:
            product_id = int(data.get("product_id") or 0)
            quantity = int(data.get("quantity") or 1)
        except (TypeError, ValueError) as err:
            raise UserError(_("Parámetros de impresión inválidos.")) from err

        product = self.env["product.product"].browse(product_id).exists()
        if not product:
            raise UserError(_("El producto de la etiqueta ya no existe."))
        barcode = product.barcode
        if not is_valid_ean13(barcode):
            raise UserError(_(
                "El producto «%(product)s» no tiene un código EAN-13 válido.",
                product=product.display_name,
            ))
        label_type = data.get("label_type")
        if label_type not in LABEL_TYPES:
            label_type = "general"
        title = product.with_context(display_default_code=False).display_name
        return self._build_values(
            docids, data, product, barcode, title, label_type,
            bool(data.get("rotate")), quantity,
        )

    # ---------- API para previsualización (tolerante) ----------

    @api.model
    def _get_preview_values(self, data):
        """Versión lenient para el preview del wizard (no lanza excepciones)."""
        data = data or {}
        try:
            product_id = int(data.get("product_id") or 0)
        except (TypeError, ValueError):
            product_id = 0
        product = self.env["product.product"].browse(product_id).exists()
        barcode = product.barcode if product and is_valid_ean13(product.barcode) else ""
        if not barcode:
            barcode = DEFAULT_PREVIEW_BARCODE
        title = (
            product.with_context(display_default_code=False).display_name
            if product else _("Producto de ejemplo")
        )
        label_type = data.get("label_type")
        if label_type not in LABEL_TYPES:
            label_type = "general"
        # Rellenamos placeholders de lo obligatorio para que el preview siempre rinda.
        data.setdefault("lot_name", "---")
        data.setdefault("expiry_date", False)
        return self._build_values(
            [], data, product, barcode, title, label_type,
            bool(data.get("rotate")), 1,
        )
