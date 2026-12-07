from odoo import api, fields, models
from odoo.exceptions import ValidationError

from ..measurement import (
    DEFAULT_MEASUREMENT, MEASUREMENT_FIELDS, MEASUREMENT_UNITS,
    parse_measurement, prepare_measurement_values,
)


class Label50x25ProductData(models.Model):
    """Últimos datos usados al imprimir cada producto."""

    _name = "label.50x25.product.data"
    _description = "Últimos datos de etiqueta por producto"
    _rec_name = "product_id"
    _check_company_auto = True

    product_id = fields.Many2one(
        "product.product",
        string="Producto",
        required=True,
        index=True,
        ondelete="cascade",
        check_company=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        index=True,
        ondelete="cascade",
        default=lambda self: self.env.company,
    )
    label_type = fields.Selection(
        [("general", "General"), ("simple", "Simple")],
        string="Último tipo de etiqueta", default="general", required=True,
    )
    lot_name = fields.Char(string="Lote")
    expiry_date = fields.Date(string="Fecha de vencimiento")
    simple_text = fields.Char(string="Texto de la etiqueta simple")
    label_title = fields.Char(string="Título personalizado de la etiqueta")
    approx_weight = fields.Char(string="Texto de cantidad en etiqueta")
    measurement_quantity = fields.Char(string="Cantidad")
    measurement_unit = fields.Selection(MEASUREMENT_UNITS, string="Unidad", default="g", required=True)
    measurement_approximate = fields.Boolean(string="Mostrar aproximado", default=True)
    measurement_custom_unit = fields.Char(string="Otra unidad")
    measurement_configured = fields.Boolean(string="Medida configurada", default=False)

    def _get_measurement_values(self):
        self.ensure_one()
        if self.measurement_configured:
            return {key: self[key] for key in MEASUREMENT_FIELDS}
        return parse_measurement(self.approx_weight) or dict(DEFAULT_MEASUREMENT)

    @api.model
    def _prepare_measurement_values(self, vals, current=None):
        try:
            return prepare_measurement_values(vals, current)
        except ValueError as error:
            raise ValidationError(str(error)) from error

    lot_group_id = fields.Many2one(
        "label.50x25.lot.group", string="Grupo de lote", index=True,
        ondelete="set null", check_company=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        # Joining a group always adopts its current values, including empty ones.
        defaults = self.default_get(["lot_group_id"])
        prepared = []
        for values in vals_list:
            values = self._prepare_measurement_values(values)
            group_id = values.get("lot_group_id", defaults.get("lot_group_id"))
            if group_id:
                group = self.env["label.50x25.lot.group"].browse(group_id)
                values.update(lot_name=group.lot_name, expiry_date=group.expiry_date)
            prepared.append(values)
        return super().create(prepared)

    def write(self, vals):
        if set(MEASUREMENT_FIELDS).intersection(vals):
            for record in self:
                prepared = self._prepare_measurement_values(vals, record._get_measurement_values())
                record._write_with_history(prepared)
            return True
        if "approx_weight" in vals:
            for record in self:
                # Reprinting or saving another field must not discard structured
                # preferences, particularly custom units containing spaces.
                same_text = (vals["approx_weight"] or "").strip() == (record.approx_weight or "").strip()
                prepared = dict(vals) if same_text else self._prepare_measurement_values(vals)
                record._write_with_history(prepared)
            return True
        return self._write_with_history(vals)

    def _write_with_history(self, vals):
        vals = dict(vals)
        if vals.get("lot_group_id"):
            group = self.env["label.50x25.lot.group"].browse(vals["lot_group_id"])
            vals.update(lot_name=group.lot_name, expiry_date=group.expiry_date)
        previous = {
            record.id: (record.lot_name or False, record.expiry_date or False)
            for record in self
        } if {"lot_name", "expiry_date", "lot_group_id"}.intersection(vals) else {}
        result = super().write(vals)
        shared = {key: vals[key] for key in ("lot_name", "expiry_date") if key in vals}
        if shared:
            for group in self.lot_group_id:
                origin = self.filtered(lambda record: record.lot_group_id == group)[:1].product_id
                group._write_from_product(shared, origin)
            for record in self:
                if not record.lot_group_id or "lot_group_id" in vals:
                    self.env["label.50x25.history"]._record_change(
                        record, previous[record.id], record.product_id,
                    )
        return result

    def _write_shared_values(self, vals):
        """Group propagation without recursively writing back to the group."""
        shared = {key: vals[key] for key in ("lot_name", "expiry_date") if key in vals}
        return super().write(shared)

    _product_company_uniq = models.Constraint(
        "UNIQUE(product_id, company_id)",
        "Solo puede existir un registro por producto y compañía.",
    )

    @api.model
    def _store_last_data(self, product, company, vals):
        """Crea o actualiza (upsert) solo los campos recibidos en ``vals``.

        Así imprimir una etiqueta simple no borra el lote de la etiqueta general
        del mismo producto, y viceversa.
        """
        record = self.search(
            [("product_id", "=", product.id), ("company_id", "=", company.id)],
            limit=1,
        )
        if record:
            record.write(vals)
            return record
        return self.create({"product_id": product.id, "company_id": company.id, **vals})
