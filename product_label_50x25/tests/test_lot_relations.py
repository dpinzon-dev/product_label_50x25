import datetime

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestLotRelations(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.products = cls.env["product.product"].create([
            {"name": "Presentación A", "barcode": "2900000000650"},
            {"name": "Presentación B", "barcode": "2900000000667"},
            {"name": "Presentación C"},
        ])
        cls.Data = cls.env["label.50x25.product.data"]
        cls.Wizard = cls.env["label.50x25.wizard"]
        cls.expiry = datetime.date(2027, 4, 3)

    def _wizard(self, product=None, **values):
        return self.Wizard.create({
            "product_id": (product or self.products[0]).id,
            "lot_name": "LOTE-1", "expiry_date": self.expiry, **values,
        })

    def _relate(self, wizard, products):
        action = wizard.action_manage_relations()
        relation = self.env[action["res_model"]].browse(action["res_id"])
        relation.related_product_ids = [Command.set(products.ids)]
        relation.action_save()
        return self._data(wizard.product_id).lot_group_id

    def _data(self, product, company=None):
        return self.Data.search([
            ("product_id", "=", product.id),
            ("company_id", "=", (company or self.env.company).id),
        ])

    def test_relation_initializes_data_without_changing_individual_fields(self):
        other = self.Data.create({
            "product_id": self.products[1].id, "lot_name": "ANTERIOR",
            "label_title": "Título B", "approx_weight": "250 g",
            "simple_text": "Texto B",
        })
        wizard = self._wizard()
        group = self._relate(wizard, self.products[1:])
        self.assertEqual(set(group.product_data_ids.product_id.ids), set(self.products.ids))
        self.assertEqual(other.lot_name, "LOTE-1")
        self.assertEqual(other.expiry_date, self.expiry)
        self.assertEqual(other.label_title, "Título B")
        self.assertEqual(other.approx_weight, "250 g")
        self.assertEqual(other.simple_text, "Texto B")
        action = wizard.action_manage_relations()
        relation = self.env[action["res_model"]].browse(action["res_id"])
        self.assertEqual(set(relation.related_product_ids.ids), set(self.products[1:].ids))

    def test_any_member_propagates_partial_changes_and_clears(self):
        group = self._relate(self._wizard(), self.products[1:])
        member = self._data(self.products[1])
        member.write({"lot_name": "LOTE-2"})
        self.assertEqual(group.lot_name, "LOTE-2")
        self.assertEqual(set(group.product_data_ids.mapped("lot_name")), {"LOTE-2"})
        self.assertEqual(set(group.product_data_ids.mapped("expiry_date")), {self.expiry})
        member.write({"expiry_date": False, "lot_name": False})
        self.assertFalse(group.expiry_date)
        self.assertFalse(any(group.product_data_ids.mapped("expiry_date")))
        self.assertFalse(any(group.product_data_ids.mapped("lot_name")))

    def test_group_edits_propagate_and_new_members_adopt_empty_values(self):
        group = self._relate(self._wizard(), self.products[1:2])
        group.write({"lot_name": False, "expiry_date": False})
        member = self.Data.create({
            "product_id": self.products[2].id, "lot_group_id": group.id,
            "lot_name": "IGNORADO", "expiry_date": self.expiry,
        })
        self.assertFalse(member.lot_name)
        self.assertFalse(member.expiry_date)
        self.assertFalse(any(group.product_data_ids.mapped("lot_name")))

    def test_save_print_download_and_share_propagate(self):
        self._relate(self._wizard(), self.products[1:2])
        for action in ("action_save_product_data", "action_print", "action_download_png", "action_share_png"):
            wizard = self._wizard(self.products[1], lot_name=action)
            getattr(wizard, action)()
            self.assertEqual(self._data(self.products[0]).lot_name, action)
        restored = self.Wizard.create({"product_id": self.products[0].id})
        self.assertEqual(restored.lot_name, "action_share_png")
        self.assertEqual(restored.expiry_date, self.expiry)

    def test_simple_label_preserves_shared_information(self):
        group = self._relate(self._wizard(), self.products[1:2])
        self._wizard(
            self.products[1], label_type="simple", lot_name=False,
            expiry_date=False, simple_text="Solo B",
        ).action_save_product_data()
        self.assertEqual(group.lot_name, "LOTE-1")
        self.assertEqual(group.expiry_date, self.expiry)
        self.assertEqual(self._data(self.products[1]).simple_text, "Solo B")
        self.assertFalse(self._data(self.products[0]).simple_text)

    def test_removed_member_keeps_values_and_stops_receiving_updates(self):
        wizard = self._wizard()
        self._relate(wizard, self.products[1:])
        self._relate(wizard, self.products[2:])
        wizard.lot_name = "LOTE-2"
        removed = self._data(self.products[1])
        self.assertFalse(removed.lot_group_id)
        self.assertEqual(removed.lot_name, "LOTE-1")
        self.assertEqual(self._data(self.products[2]).lot_name, "LOTE-2")
        removed.lot_name = "INDEPENDIENTE"
        self.assertEqual(self._data(self.products[0]).lot_name, "LOTE-2")

    def test_join_existing_group_from_new_product_preserves_group(self):
        group = self._relate(self._wizard(), self.products[1:2])
        incoming = self._wizard(
            self.products[2], lot_name="OTRO", expiry_date=datetime.date(2028, 1, 1),
        )
        joined = self._relate(incoming, self.products[:1])
        self.assertEqual(joined, group)
        self.assertEqual(set(group.product_data_ids.product_id.ids), set(self.products.ids))
        self.assertEqual(group.expiry_date, self.expiry)
        self.assertEqual(group.lot_name, "LOTE-1")
        self.assertEqual(incoming.expiry_date, self.expiry)
        self.assertEqual(incoming.lot_name, "LOTE-1")

    def test_distinct_groups_are_not_merged_implicitly(self):
        group = self._relate(self._wizard(), self.products[1:2])
        other = self._relate(self._wizard(self.products[2]), self.products[:0])
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._relate(self._wizard(self.products[0]), self.products[2:])
        self.assertEqual(self._data(self.products[1]).lot_group_id, group)
        self.assertEqual(self._data(self.products[2]).lot_group_id, other)

    def test_delete_group_preserves_product_values(self):
        group = self._relate(self._wizard(), self.products[1:2])
        group.unlink()
        self.env.invalidate_all()
        data = self._data(self.products[0])
        self.assertFalse(data.lot_group_id)
        self.assertEqual(data.lot_name, "LOTE-1")
        self.assertEqual(data.expiry_date, self.expiry)

    def test_company_isolation_and_cross_company_link_rejection(self):
        group = self._relate(self._wizard(), self.products[1:2])
        company = self.env["res.company"].create({"name": "Otra compañía"})
        other = self.Data.create({
            "product_id": self.products[1].id, "company_id": company.id,
            "lot_name": "OTRA",
        })
        group.lot_name = "LOTE-2"
        self.assertEqual(other.lot_name, "OTRA")
        with self.assertRaises(UserError), self.cr.savepoint():
            other.lot_group_id = group

    def test_internal_user_manages_relations_with_company_rules(self):
        user = new_test_user(self.env, login="lot_relation_user", groups="base.group_user")
        wizard = self.Wizard.with_user(user).create({
            "product_id": self.products[0].id,
            "company_id": self.env.company.id,
            "lot_name": "LOTE-1", "expiry_date": self.expiry,
        })
        group = self._relate(wizard, self.products[1:2])
        wizard.lot_name = "USUARIO"
        wizard.action_save_product_data()
        self.assertEqual(self._data(self.products[1]).lot_name, "USUARIO")
        self.assertEqual(group.with_user(user).lot_name, "USUARIO")
        company = self.env["res.company"].create({"name": "Empresa restringida"})
        hidden = self.env["label.50x25.lot.group"].create({
            "name": "Restringido", "company_id": company.id,
        })
        with self.assertRaises(AccessError):
            hidden.with_user(user).read(["lot_name"])

    def test_unrelated_wizard_edits_do_not_replay_old_shared_values(self):
        wizard = self._wizard()
        group = self._relate(wizard, self.products[1:2])
        self._data(self.products[1]).lot_name = "LOTE-MAS-RECIENTE"
        wizard.label_title = "Título individual"
        self.assertEqual(group.lot_name, "LOTE-MAS-RECIENTE")
        self.assertEqual(self._data(self.products[0]).lot_name, "LOTE-MAS-RECIENTE")
        self.assertEqual(self._data(self.products[0]).label_title, "Título individual")

    def test_adding_member_from_group_does_not_adopt_incoming_date(self):
        wizard = self._wizard()
        group = self._relate(wizard, self.products[1:2])
        self._wizard(self.products[2], expiry_date=datetime.date(2028, 1, 1))
        self._relate(wizard, self.products[1:])
        self.assertEqual(group.expiry_date, self.expiry)
        self.assertEqual(self._data(self.products[2]).expiry_date, self.expiry)

    def test_new_group_prefers_majority_date_of_selected_products(self):
        other_date = datetime.date(2028, 1, 1)
        self._wizard(self.products[1], lot_name="EXISTENTE", expiry_date=self.expiry)
        self._wizard(self.products[2], lot_name="EXISTENTE", expiry_date=self.expiry)
        group = self._relate(self._wizard(expiry_date=other_date), self.products[1:])
        self.assertEqual(group.expiry_date, self.expiry)
        self.assertEqual(group.lot_name, "EXISTENTE")

    def test_new_group_ignores_empty_dates_of_selected_products(self):
        self._wizard(self.products[1], expiry_date=False)
        self._wizard(self.products[2], expiry_date=self.expiry)
        group = self._relate(
            self._wizard(expiry_date=datetime.date(2028, 1, 1)), self.products[1:],
        )
        self.assertEqual(group.expiry_date, self.expiry)

    def test_label_type_is_not_shared_between_related_products(self):
        self._relate(self._wizard(), self.products[1:2])
        self._wizard(self.products[1], label_type="simple")
        self.assertEqual(self._data(self.products[0]).label_type, "general")
        self.assertEqual(self._data(self.products[1]).label_type, "simple")
