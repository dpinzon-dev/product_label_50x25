from odoo import api, fields, models


class Label50x25HistoryWizard(models.TransientModel):
    _name = "label.50x25.history.wizard"
    _description = "Consultar historial de lote y vencimiento"
    _check_company_auto = True

    product_data_id = fields.Many2one(
        "label.50x25.product.data", required=True, readonly=True,
        ondelete="cascade", check_company=True,
    )
    company_id = fields.Many2one(related="product_data_id.company_id", store=True)
    product_id = fields.Many2one(related="product_data_id.product_id", string="Producto")
    lot_group_id = fields.Many2one(
        related="product_data_id.lot_group_id", string="Grupo de productos",
    )
    lot_name = fields.Char(related="product_data_id.lot_name", string="Lote actual")
    expiry_date = fields.Date(
        related="product_data_id.expiry_date", string="Vencimiento actual",
    )
    history_ids = fields.Many2many(
        "label.50x25.history", compute="_compute_history", string="Últimos 10 cambios",
    )

    @api.depends("product_data_id", "product_data_id.lot_group_id")
    def _compute_history(self):
        History = self.env["label.50x25.history"]
        for wizard in self:
            data = wizard.product_data_id
            wizard.history_ids = History.search(
                History._owner_domain(data.lot_group_id or data), limit=10,
            ) if data else History.browse()
