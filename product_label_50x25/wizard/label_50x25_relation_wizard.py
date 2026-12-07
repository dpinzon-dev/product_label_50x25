from collections import Counter

from odoo import _, fields, models
from odoo.exceptions import ValidationError


class Label50x25RelationWizard(models.TransientModel):
    _name = "label.50x25.relation.wizard"
    _description = "Relacionar productos con el mismo lote"
    _check_company_auto = True

    label_wizard_id = fields.Many2one(
        "label.50x25.wizard", required=True, readonly=True, ondelete="cascade",
        check_company=True,
    )
    company_id = fields.Many2one(
        related="label_wizard_id.company_id", store=True, readonly=True,
    )
    base_product_id = fields.Many2one(
        related="label_wizard_id.product_id", readonly=True,
    )
    related_product_ids = fields.Many2many(
        "product.product", string="Productos relacionados", check_company=True,
        domain="[('id', '!=', base_product_id), '|', "
               "('company_id', '=', False), ('company_id', '=', company_id)]",
    )

    def action_save(self):
        self.ensure_one()
        wizard = self.label_wizard_id
        if not wizard.product_id:
            raise ValidationError(_("Debe elegir un producto primero."))
        Data = self.env["label.50x25.product.data"]
        base = Data.search([
            ("product_id", "=", wizard.product_id.id),
            ("company_id", "=", self.company_id.id),
        ], limit=1)
        group = base.lot_group_id
        products = self.related_product_ids | wizard.product_id
        records = Data.search([
            ("product_id", "in", products.ids),
            ("company_id", "=", self.company_id.id),
        ])
        selected_groups = records.lot_group_id
        if (group and selected_groups - group) or len(selected_groups) > 1:
            raise ValidationError(_(
                "Los productos seleccionados pertenecen a grupos distintos. "
                "Retírelos de su grupo antes de unirlos a otro."
            ))
        if not group and selected_groups:
            # Joining from the new product must preserve the existing members.
            group = selected_groups
            products |= group.product_data_ids.product_id
            records |= group.product_data_ids
        if not group:
            # For a new group, prefer the most frequent nonempty date among
            # the selected peers. The current product is only a fallback.
            dated = records.filtered(
                lambda record: record.product_id != wizard.product_id and record.expiry_date
            ).sorted(key=lambda record: record.product_id.id)
            if not dated:
                dated = records.filtered("expiry_date").sorted(key=lambda record: record.product_id.id)
            expiry = Counter(dated.mapped("expiry_date")).most_common(1)
            expiry_date = expiry[0][0] if expiry else wizard.expiry_date
            donor = dated.filtered(lambda record: record.expiry_date == expiry_date)[:1]
            group = self.env["label.50x25.lot.group"].create({
                "name": _("Lote de %s", wizard.product_id.display_name),
                "company_id": self.company_id.id,
                "lot_name": donor.lot_name if donor else (wizard.lot_name or "").strip() or False,
                "expiry_date": expiry_date,
            })
        # Membership changes never replace the established group's lot/date.
        (group.product_data_ids - records).write({"lot_group_id": False})
        missing = products - records.product_id
        if missing:
            records |= Data.create([{
                "product_id": product.id, "company_id": self.company_id.id,
                "lot_group_id": group.id,
            } for product in missing])
        records.write({"lot_group_id": group.id})
        wizard.write({"lot_name": group.lot_name, "expiry_date": group.expiry_date})
        return {
            "type": "ir.actions.act_window",
            "res_model": wizard._name,
            "view_mode": "form", "res_id": wizard.id, "target": "current",
        }
