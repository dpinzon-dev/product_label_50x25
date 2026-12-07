import base64
import json
import logging
import re
from urllib.parse import urlencode

from odoo import Command, _, api, fields, models
from odoo.exceptions import ValidationError

from ..models.label_50x25_config import CONFIG_FIELDS, CONFIG_TEXT_FIELDS
from ..measurement import (
    DEFAULT_MEASUREMENT, MEASUREMENT_FIELDS, MEASUREMENT_UNITS,
    format_measurement, parse_measurement,
)
from ..report.label_50x25_image import render_label_png
from ..tools import (
    FONT_DEFAULTS, FONT_STYLE_CHOICES, MAX_COPIES, get_font_selection,
    is_valid_ean13,
)

_logger = logging.getLogger(__name__)

# Modelo abstracto del reporte (el que expone _get_report_values / _get_preview_values).
REPORT_MODEL = "report.product_label_50x25.report_label_50x25"
# Nombre del template QWeb registrado en report/label_50x25_report.xml
# (lo usa /report/html/<template> y /report/pdf/<template>).
REPORT_TEMPLATE = "product_label_50x25.report_label_50x25"


class Label50x25Wizard(models.TransientModel):
    """Asistente independiente para imprimir/descargar la etiqueta 50x25 mm."""

    _name = "label.50x25.wizard"
    _description = "Asistente de etiqueta 50x25 mm"

    company_id = fields.Many2one(
        "res.company", string="Compañía", required=True, readonly=True,
        default=lambda self: self.env.company,
    )
    label_type = fields.Selection(
        [("general", "General"), ("simple", "Simple")],
        string="Tipo de etiqueta", required=True, compute="_compute_label_type",
        store=True, readonly=False, precompute=True,
    )
    product_id = fields.Many2one(
        "product.product", string="Producto", domain="[('barcode', '!=', False)]",
    )
    barcode = fields.Char(string="Código de barras", related="product_id.barcode")
    barcode_is_valid = fields.Boolean(compute="_compute_barcode_is_valid")
    quantity = fields.Integer(string="Copias", default=1, required=True)

    lot_name = fields.Char(
        string="Lote", compute="_compute_last_data", store=True, readonly=False,
    )
    expiry_date = fields.Date(
        string="Fecha de vencimiento", compute="_compute_last_data",
        store=True, readonly=False,
    )
    simple_text = fields.Char(
        string="Texto opcional", compute="_compute_last_data",
        store=True, readonly=False,
    )
    label_title = fields.Char(
        string="Título en etiqueta", compute="_compute_last_data",
        store=True, readonly=False,
    )
    approx_weight = fields.Char(
        string="Peso aproximado", compute="_compute_last_data",
        store=True, readonly=False,
    )

    measurement_quantity = fields.Char(
        string="Cantidad", compute="_compute_last_data", store=True, readonly=False,
    )
    measurement_unit = fields.Selection(
        MEASUREMENT_UNITS, string="Unidad", compute="_compute_last_data",
        store=True, readonly=False,
    )
    measurement_approximate = fields.Boolean(
        string="Mostrar aproximado", compute="_compute_last_data", store=True, readonly=False,
    )
    measurement_custom_unit = fields.Char(
        string="Otra unidad", compute="_compute_last_data", store=True, readonly=False,
    )
    measurement_configured = fields.Boolean(
        compute="_compute_last_data", store=True, readonly=False,
    )

    invima_registry = fields.Char(string="Registro INVIMA")
    distributor = fields.Char(string="Distribuidor")
    custom_text = fields.Text(string="Texto personalizado")
    rotate = fields.Boolean(string="Rotar 90°")

    # --- Tipografías por sección ---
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

    # --- Vista previa (no persiste) ---
    preview_png = fields.Binary(
        string="Vista previa", compute="_compute_preview_png", store=False,
        attachment=False,
    )

    @api.depends("label_type")
    def _compute_display_name(self):
        for wizard in self:
            wizard.display_name = _("Etiqueta 50x25 mm")

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for values in vals_list:
            values = dict(values)
            if set(MEASUREMENT_FIELDS).intersection(values):
                defaults = self.default_get(["product_id", "company_id"])
                product_id = values.get("product_id", defaults.get("product_id"))
                company_id = values.get("company_id", defaults.get("company_id"))
                previous = self.env["label.50x25.product.data"].search([
                    ("product_id", "=", product_id), ("company_id", "=", company_id),
                ], limit=1) if product_id else self.env["label.50x25.product.data"]
                current = previous._get_measurement_values() if previous else DEFAULT_MEASUREMENT
                # All measurement controls share a computed method. Providing
                # only some at creation can leave the others at ORM false values.
                values = self.env["label.50x25.product.data"]._prepare_measurement_values(
                    values, current,
                )
            prepared.append(values)
        records = super().create(prepared)
        for record, values in zip(records, prepared):
            record._autosave_changed_data(values)
        return records

    def write(self, vals):
        result = super().write(vals)
        for wizard in self:
            wizard._autosave_changed_data(vals)
        return result

    def _autosave_changed_data(self, changes):
        """Persist only submitted fields; never replay a stale shared lot."""
        self.ensure_one()
        product_fields = {"label_title", "label_type"}
        if self.label_type == "general":
            product_fields.update({"lot_name", "expiry_date", "approx_weight"})
        else:
            product_fields.add("simple_text")
        values = {}
        for name in product_fields.intersection(changes):
            value = self[name]
            values[name] = value if name == "expiry_date" else (value or "").strip() or False
        if "approx_weight" in changes and not set(MEASUREMENT_FIELDS).intersection(changes):
            # Existing callers may still submit the original free-text field.
            generated = self._measurement_storage_values(force=True)["approx_weight"]
            if not self.measurement_configured or self.approx_weight != generated:
                measurement = parse_measurement(self.approx_weight) or dict(DEFAULT_MEASUREMENT)
                super(Label50x25Wizard, self).write({**measurement, "measurement_configured": False})
        if self.label_type == "general" and set(MEASUREMENT_FIELDS).intersection(changes):
            # Product onchanges also submit these fields. Preserve unrecognized
            # legacy text until the user explicitly edits a measurement control.
            if (
                self.measurement_configured or self.measurement_quantity
                or not {"product_id", "company_id"}.intersection(changes)
            ):
                measurement = self._measurement_storage_values(force=True)
                values.update(measurement)
                super(Label50x25Wizard, self).write({
                    "approx_weight": measurement["approx_weight"], "measurement_configured": True,
                })
        if self.product_id and values:
            self.env["label.50x25.product.data"]._store_last_data(
                self.product_id, self.company_id, values,
            )
        if set(CONFIG_FIELDS).intersection(changes) and self.env.user.has_group(
            "product_label_50x25.group_label_50x25_manager",
        ):
            self._save_general_data()

    @api.model
    def get_font_selection(self):
        return get_font_selection()

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        defaults = self.env["label.50x25.config"]._get_label_defaults()
        for name in CONFIG_FIELDS:
            if name in fields_list and defaults.get(name):
                values[name] = defaults[name]
        return values

    @api.depends("product_id.barcode")
    def _compute_barcode_is_valid(self):
        for wizard in self:
            wizard.barcode_is_valid = is_valid_ean13(wizard.product_id.barcode)

    @api.depends("product_id", "company_id")
    def _compute_label_type(self):
        records = self.env["label.50x25.product.data"].search([
            ("product_id", "in", self.product_id.ids),
            ("company_id", "in", self.company_id.ids),
        ])
        by_key = {(record.product_id.id, record.company_id.id): record for record in records}
        for wizard in self:
            record = by_key.get((wizard.product_id.id, wizard.company_id.id))
            wizard.label_type = record.label_type if record else "general"

    @api.depends("product_id", "company_id")
    def _compute_last_data(self):
        last_data = self.env["label.50x25.product.data"].search([
            ("product_id", "in", self.product_id.ids),
            ("company_id", "in", self.company_id.ids),
        ])
        by_key = {(r.product_id.id, r.company_id.id): r for r in last_data}
        for wizard in self:
            record = by_key.get((wizard.product_id.id, wizard.company_id.id))
            default_title = (
                wizard.product_id.with_context(display_default_code=False).display_name
                if wizard.product_id else False
            )
            wizard.lot_name = record.lot_name if record else False
            wizard.expiry_date = record.expiry_date if record else False
            wizard.simple_text = record.simple_text if record else False
            wizard.label_title = (
                (record.label_title or default_title) if record else default_title
            )
            wizard.approx_weight = record.approx_weight if record else False
            measurement = record._get_measurement_values() if record else DEFAULT_MEASUREMENT
            for key in MEASUREMENT_FIELDS:
                wizard[key] = measurement[key]
            wizard.measurement_configured = record.measurement_configured if record else False

    def _measurement_storage_values(self, force=False):
        self.ensure_one()
        if not (force or self.measurement_configured):
            return {"approx_weight": (self.approx_weight or "").strip() or False}
        values = {key: self[key] for key in MEASUREMENT_FIELDS}
        try:
            text = format_measurement(
                self.measurement_quantity, self.measurement_unit or "g",
                self.measurement_approximate, self.measurement_custom_unit,
            )
        except ValueError as error:
            raise ValidationError(str(error)) from error
        return {**values, "measurement_configured": True, "approx_weight": text}

    @api.onchange(*MEASUREMENT_FIELDS)
    def _onchange_measurement(self):
        for wizard in self:
            # Preserve free-form old labels which cannot be parsed safely.
            if (
                not wizard.measurement_quantity and not wizard.measurement_configured
                and wizard.approx_weight and parse_measurement(wizard.approx_weight) is None
                and wizard._origin.product_id != wizard.product_id
            ):
                continue
            values = wizard._measurement_storage_values(force=True)
            wizard.approx_weight = values["approx_weight"]
            wizard.measurement_configured = True

    @api.depends(
        "label_type", "product_id", "lot_name", "expiry_date", "simple_text",
        "label_title", "approx_weight", "invima_registry", "distributor",
        "custom_text", "rotate",
        "title_font_family", "title_font_style", "meta_font_family", "meta_font_style",
        "legal_font_family", "legal_font_style", "custom_font_family", "custom_font_style",
        "simple_text_font_family", "simple_text_font_style",
    )
    def _compute_preview_png(self):
        try:
            report_model = self.env[REPORT_MODEL]
        except KeyError:
            _logger.error(
                "Modelo de reporte %s no registrado; se omite la vista previa.",
                REPORT_MODEL,
            )
            self.preview_png = False
            return
        for wizard in self:
            try:
                values = report_model._get_preview_values(wizard._get_label_data())
                wizard.preview_png = base64.b64encode(
                    render_label_png(
                        self.env, values, target_dpi=150, preview_mode=True,
                    )
                )
            except Exception:  # noqa: BLE001 — el preview nunca bloquea el formulario
                _logger.exception(
                    "No se pudo generar la vista previa de la etiqueta 50x25 "
                    "(wizard_id=%s)", wizard.id or "new",
                )
                wizard.preview_png = False

    @api.constrains("quantity")
    def _check_quantity(self):
        for wizard in self:
            if not 1 <= wizard.quantity <= MAX_COPIES:
                raise ValidationError(
                    _("Las copias deben estar entre 1 y %(max)s.", max=MAX_COPIES)
                )

    def _check_printable(self):
        self.ensure_one()
        if not self.product_id:
            raise ValidationError(_("Debe elegir un producto."))
        if not is_valid_ean13(self.product_id.barcode):
            raise ValidationError(_(
                "El producto «%(product)s» no tiene un código de barras EAN-13 válido "
                "(13 dígitos con dígito de control correcto).",
                product=self.product_id.display_name,
            ))
        if self.label_type == "general":
            if not (self.lot_name or "").strip():
                raise ValidationError(_("Debe indicar el lote."))
            if not self.expiry_date:
                raise ValidationError(_("Debe indicar la fecha de vencimiento."))

    def _get_label_data(self):
        """Datos serializables que consume el reporte (HTML y PNG)."""
        self.ensure_one()
        values = {
            "product_id": self.product_id.id,
            "label_type": self.label_type,
            "quantity": self.quantity,
            "rotate": self.rotate,
            "lot_name": (self.lot_name or "").strip(),
            "expiry_date": fields.Date.to_string(self.expiry_date),
            "simple_text": (self.simple_text or "").strip(),
            "label_title": (self.label_title or "").strip(),
            "approx_weight": (self.approx_weight or "").strip(),
            "invima_registry": (self.invima_registry or "").strip(),
            "distributor": (self.distributor or "").strip(),
            "custom_text": (self.custom_text or "").strip(),
        }
        for name, default in FONT_DEFAULTS.items():
            values[name] = self[name] or default
        return values

    def action_open_history(self):
        self.ensure_one()
        if not self.product_id:
            raise ValidationError(_("Debe elegir un producto primero."))
        data = self.env["label.50x25.product.data"]._store_last_data(
            self.product_id, self.company_id, {},
        )
        history = self.env["label.50x25.history.wizard"].create({
            "product_data_id": data.id,
        })
        return {
            "type": "ir.actions.act_window", "res_model": history._name,
            "view_mode": "form", "res_id": history.id, "target": "new",
            "context": dict(self.env.context, label_history_wizard_id=self.id),
        }

    def action_manage_relations(self):
        self.ensure_one()
        if not self.product_id:
            raise ValidationError(_("Debe elegir un producto primero."))
        data = self.env["label.50x25.product.data"].search([
            ("product_id", "=", self.product_id.id),
            ("company_id", "=", self.company_id.id),
        ], limit=1)
        related = data.lot_group_id.product_data_ids.product_id - self.product_id
        relation = self.env["label.50x25.relation.wizard"].create({
            "label_wizard_id": self.id,
            "related_product_ids": [Command.set(related.ids)],
        })
        return {
            "type": "ir.actions.act_window",
            "res_model": relation._name, "view_mode": "form",
            "res_id": relation.id, "target": "new",
        }

    def action_save_product_data(self):
        self.ensure_one()
        if not self.product_id:
            raise ValidationError(_("Debe elegir un producto primero."))
        self._save_data()
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {
                "type": "success", "title": _("Datos guardados"),
                "message": _("Datos del producto guardados. Si cambió el lote o el vencimiento, se sincronizaron con su grupo."),
                "sticky": False,
            },
        }

    def _save_data(self):
        self.ensure_one()
        vals = {
            "label_title": (self.label_title or "").strip() or False,
            "label_type": self.label_type,
        }
        if self.label_type == "general":
            vals.update({
                "lot_name": (self.lot_name or "").strip(),
                "expiry_date": self.expiry_date,
            })
            vals.update(self._measurement_storage_values())
        else:
            vals["simple_text"] = (self.simple_text or "").strip() or False
        self.env["label.50x25.product.data"]._store_last_data(
            self.product_id, self.company_id, vals,
        )
        if self.env.user.has_group(
            "product_label_50x25.group_label_50x25_manager",
        ):
            self._save_general_data()

    def _save_general_data(self):
        self.ensure_one()
        values = {name: self[name] for name in CONFIG_FIELDS}
        for name in CONFIG_TEXT_FIELDS:
            values[name] = (values[name] or "").strip()
        self.env["label.50x25.config"]._save_label_defaults(self.company_id, values)

    def action_save_defaults(self):
        self.ensure_one()
        if not self.env.user.has_group(
            "product_label_50x25.group_label_50x25_manager",
        ):
            raise ValidationError(
                _("Solo un administrador puede guardar los datos generales.")
            )
        self._save_general_data()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "title": _("Datos generales guardados"),
                "message": _("Se usarán en todas las etiquetas."),
                "sticky": False,
            },
        }

    def action_print(self):
        self.ensure_one()
        self._check_printable()
        self._save_data()
        query = urlencode({"options": json.dumps(self._get_label_data())})
        _logger.info(
            "Etiqueta 50x25 (%s): producto %s, %s copia(s), usuario %s",
            self.label_type, self.product_id.id, self.quantity, self.env.user.login,
        )
        # The report URL already contains the requested number of copies.
        self.quantity = 1
        return {
            "type": "ir.actions.client",
            "tag": "product_label_50x25.print",
            # URL del template QWeb (no del modelo).
            "params": {"url": "/report/html/%s?%s" % (REPORT_TEMPLATE, query)},
        }

    def action_download_png(self):
        self.ensure_one()
        self._check_printable()
        self._save_data()
        return {
            "type": "ir.actions.act_url",
            "url": "/product_label_50x25/png/%s" % self.id,
            "target": "self",
        }

    def action_share_png(self):
        """Prepare a PNG share action for browsers that support the Web Share API."""
        self.ensure_one()
        self._check_printable()
        self._save_data()

        title = (self.label_title or "").strip() or self.product_id.with_context(
            display_default_code=False,
        ).display_name
        slug = re.sub(r"[^\w-]+", "_", title).strip("_") or "producto"
        return {
            "type": "ir.actions.client",
            "tag": "product_label_50x25.share",
            "params": {
                "url": "/product_label_50x25/png/%s" % self.id,
                "filename": "etiqueta_50x25_%s.png" % slug,
            },
        }
