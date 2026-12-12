from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class Label50x25History(models.Model):
    _name = "label.50x25.history"
    _description = "Historial de lote y vencimiento de etiquetas"
    _order = "id desc"
    _check_company_auto = True
    _rec_name = "source_product_name"

    company_id = fields.Many2one(
        "res.company", required=True, index=True, readonly=True, ondelete="cascade",
    )
    product_data_id = fields.Many2one(
        "label.50x25.product.data", index=True, readonly=True,
        ondelete="cascade", check_company=True,
    )
    lot_group_id = fields.Many2one(
        "label.50x25.lot.group", index=True, readonly=True,
        ondelete="cascade", check_company=True,
    )
    source_product_id = fields.Many2one(
        "product.product", string="Producto de origen", readonly=True,
        ondelete="set null", check_company=True,
    )
    source_product_name = fields.Char(string="Modificado desde", readonly=True)
    changed_by_id = fields.Many2one(
        "res.users", string="Usuario", readonly=True, ondelete="set null",
    )
    old_lot_name = fields.Char(string="Lote anterior", readonly=True)
    old_expiry_date = fields.Date(string="Vencimiento anterior", readonly=True)
    new_lot_name = fields.Char(string="Lote nuevo", readonly=True)
    new_expiry_date = fields.Date(string="Vencimiento nuevo", readonly=True)

    _single_owner = models.Constraint(
        "CHECK ((product_data_id IS NOT NULL) <> (lot_group_id IS NOT NULL))",
        "El historial debe pertenecer a un producto individual o a un grupo.",
    )

    @api.model
    def _owner_domain(self, owner):
        owner.ensure_one()
        field = {
            "label.50x25.product.data": "product_data_id",
            "label.50x25.lot.group": "lot_group_id",
        }[owner._name]
        return [(field, "=", owner.id)]

    @api.model
    def _record_change(self, owner, previous, source_product=None):
        """Internal audit writer; callers have already performed the business write."""
        owner.ensure_one()
        owner.check_access("write")
        current = (owner.lot_name or False, owner.expiry_date or False)
        if previous == current:
            return
        domain = self._owner_domain(owner)
        # Users can read/restore history, but cannot forge, edit or delete it.
        # Elevation is restricted to this private audit insert and retention.
        audit = self.sudo()
        audit.create({
            domain[0][0]: owner.id,
            "company_id": owner.company_id.id,
            "source_product_id": source_product.id if source_product else False,
            "source_product_name": (
                source_product.display_name if source_product else _("Edición del grupo")
            ),
            "changed_by_id": self.env.uid,
            "old_lot_name": previous[0], "old_expiry_date": previous[1],
            "new_lot_name": current[0], "new_expiry_date": current[1],
        })
        audit.search(domain, order="id desc", offset=10).unlink()

    def action_restore(self):
        """Undo a recorded change by recovering its previous values."""
        return self._apply_snapshot("old")

    def action_apply(self):
        """Reuse the recorded lot/date as current values for another label run."""
        return self._apply_snapshot("new")

    def _apply_snapshot(self, prefix):
        self.ensure_one()
        self.check_access("read")
        wizard_id = self.env.context.get("label_history_wizard_id")
        wizard = self.env["label.50x25.wizard"].browse(wizard_id).exists() if wizard_id else False
        if not wizard:
            raise ValidationError(_("Abra el historial desde la pantalla de etiquetas."))
        wizard.check_access("write")
        data = self.env["label.50x25.product.data"].search([
            ("product_id", "=", wizard.product_id.id),
            ("company_id", "=", wizard.company_id.id),
        ], limit=1)
        owner = self.lot_group_id or self.product_data_id
        expected_owner = data.lot_group_id or data
        if not data or owner != expected_owner or self.company_id != wizard.company_id:
            raise ValidationError(_(
                "Este historial no corresponde al producto o grupo actual. Vuelva a abrirlo."
            ))
        owner.check_access("write")
        # Copy first: recording this application can prune the selected entry.
        values = {
            "lot_name": self[f"{prefix}_lot_name"],
            "expiry_date": self[f"{prefix}_expiry_date"],
        }
        if data.lot_group_id:
            owner._write_from_product(values, wizard.product_id)
        else:
            owner.write(values)
        wizard.write(values)
        return {
            "type": "ir.actions.act_window", "res_model": wizard._name,
            "view_mode": "form", "res_id": wizard.id, "target": "current",
        }
