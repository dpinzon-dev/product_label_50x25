from odoo import _, api, fields, models

from ..tools import (
    FONT_DEFAULTS, FONT_STYLE_CHOICES, get_default_font_family,
    get_font_selection,
)

CONFIG_TEXT_FIELDS = ("invima_registry", "distributor", "custom_text")
CONFIG_FONT_FIELDS = tuple(FONT_DEFAULTS)
CONFIG_FIELDS = CONFIG_TEXT_FIELDS + CONFIG_FONT_FIELDS + ("rotate",)


class Label50x25Config(models.Model):
    """Datos generales de la etiqueta, compartidos por todos los productos."""

    _name = "label.50x25.config"
    _description = "Datos generales de la etiqueta 50x25"
    _rec_name = "company_id"

    company_id = fields.Many2one(
        "res.company", string="Compañía", required=True, index=True,
        ondelete="cascade", default=lambda self: self.env.company,
    )
    invima_registry = fields.Char(string="Registro INVIMA")
    distributor = fields.Char(string="Distribuidor")
    custom_text = fields.Text(string="Texto personalizado")
    rotate = fields.Boolean(string="Rotar 90°")
    title_font_family = fields.Selection(
        selection="get_font_selection", string="Familia (Título)",
        default=FONT_DEFAULTS["title_font_family"],
    )
    title_font_style = fields.Selection(
        FONT_STYLE_CHOICES, string="Estilo (Título)", default="bold",
    )
    meta_font_family = fields.Selection(
        selection="get_font_selection", string="Familia (Lote/F.V)",
        default=FONT_DEFAULTS["meta_font_family"],
    )
    meta_font_style = fields.Selection(
        FONT_STYLE_CHOICES, string="Estilo (Lote/F.V)", default="bold",
    )
    legal_font_family = fields.Selection(
        selection="get_font_selection", string="Familia (Legales)",
        default=FONT_DEFAULTS["legal_font_family"],
    )
    legal_font_style = fields.Selection(
        FONT_STYLE_CHOICES, string="Estilo (Legales)", default="normal",
    )
    custom_font_family = fields.Selection(
        selection="get_font_selection", string="Familia (Texto personalizado)",
        default=FONT_DEFAULTS["custom_font_family"],
    )
    custom_font_style = fields.Selection(
        FONT_STYLE_CHOICES, string="Estilo (Texto personalizado)", default="normal",
    )
    simple_text_font_family = fields.Selection(
        selection="get_font_selection", string="Familia (Texto simple)",
        default=FONT_DEFAULTS["simple_text_font_family"],
    )
    simple_text_font_style = fields.Selection(
        FONT_STYLE_CHOICES, string="Estilo (Texto simple)", default="bold",
    )

    _company_uniq = models.Constraint(
        "UNIQUE(company_id)",
        "Solo puede existir una configuración de etiqueta por compañía.",
    )

    @api.model
    def get_font_selection(self):
        return get_font_selection()

    @api.model
    def _get_default_custom_text(self):
        return _("Consérvese fresco y seco.")

    @api.model
    def _get_label_defaults(self, company=None):
        """Devuelve los datos generales guardados (o valores iniciales).

        No crea registros: solo lee, para poder usarse desde ``default_get``.
        """
        company = company or self.env.company
        config = self.search([("company_id", "=", company.id)], limit=1)
        if not config:
            defaults = {
                "invima_registry": False,
                "distributor": False,
                "custom_text": self._get_default_custom_text(),
                "rotate": False,
            }
            defaults.update(FONT_DEFAULTS)
            return defaults
        # Fallback para configuraciones preexistentes sin fuentes guardadas.
        result = {name: config[name] for name in CONFIG_FIELDS}
        for name in CONFIG_FONT_FIELDS:
            if not result[name]:
                result[name] = FONT_DEFAULTS[name]
        available_families = {name for name, _label in get_font_selection()}
        for name in CONFIG_FONT_FIELDS:
            if name.endswith("_font_family") and result[name] not in available_families:
                result[name] = get_default_font_family()
        return result

    @api.model
    def _save_label_defaults(self, company, values):
        """Crea o actualiza (upsert) los datos generales de la compañía."""
        vals = {name: values.get(name) or False for name in CONFIG_FIELDS}
        for name in CONFIG_FONT_FIELDS:
            if not vals[name]:
                vals[name] = FONT_DEFAULTS[name]
        config = self.search([("company_id", "=", company.id)], limit=1)
        if config:
            config.write(vals)
        else:
            config = self.create({"company_id": company.id, **vals})
        return config