from odoo import fields, models


class Label50x25LotGroup(models.Model):
    _name = "label.50x25.lot.group"
    _description = "Grupo de lote compartido para etiquetas"
    _check_company_auto = True

    name = fields.Char(string="Nombre del grupo", required=True)
    company_id = fields.Many2one(
        "res.company", string="Compañía", required=True, index=True,
        default=lambda self: self.env.company, ondelete="cascade",
    )
    lot_name = fields.Char(string="Lote")
    expiry_date = fields.Date(string="Fecha de vencimiento")
    product_data_ids = fields.One2many(
        "label.50x25.product.data", "lot_group_id", string="Datos de productos",
        check_company=True,
    )

    def write(self, vals):
        return self._write_from_product(vals)

    def _write_from_product(self, vals, source_product=None):
        previous = {
            group.id: (group.lot_name or False, group.expiry_date or False)
            for group in self
        }
        result = super().write(vals)
        shared = {key: vals[key] for key in ("lot_name", "expiry_date") if key in vals}
        if shared:
            self.product_data_ids._write_shared_values(shared)
            for group in self:
                self.env["label.50x25.history"]._record_change(
                    group, previous[group.id], source_product,
                )
        return result
