import datetime

from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestLabelHistory(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.products = cls.env["product.product"].create([
            {"name": "Historial A"}, {"name": "Historial B"}, {"name": "Historial C"},
        ])
        cls.Data = cls.env["label.50x25.product.data"]
        cls.History = cls.env["label.50x25.history"]
        cls.Wizard = cls.env["label.50x25.wizard"]
        cls.expiry = datetime.date(2027, 4, 3)

    def _individual(self, product=None):
        return self.Data.create({
            "product_id": (product or self.products[0]).id,
            "lot_name": "INICIAL", "expiry_date": self.expiry,
            "label_title": "Título propio", "approx_weight": "250 g",
            "simple_text": "Texto propio",
        })

    def _group(self):
        group = self.env["label.50x25.lot.group"].create({
            "name": "Grupo historial", "lot_name": "INICIAL", "expiry_date": self.expiry,
        })
        members = self.Data.create([{
            "product_id": product.id, "lot_group_id": group.id,
            "label_title": product.name, "approx_weight": "250 g",
        } for product in self.products])
        return group, members

    def _entries(self, owner):
        return self.History.search(self.History._owner_domain(owner))

    def _open(self, data, user=None):
        Wizard = self.Wizard.with_user(user) if user else self.Wizard
        wizard = Wizard.create({"product_id": data.product_id.id, "company_id": data.company_id.id})
        action = wizard.action_open_history()
        popup = wizard.env[action["res_model"]].browse(action["res_id"])
        return wizard, popup, action["context"]

    def test_individual_change_records_previous_and_new_pair(self):
        data = self._individual()
        data.write({"lot_name": "NUEVO", "expiry_date": False})
        entry = self._entries(data)
        self.assertEqual(len(entry), 1)
        self.assertEqual(entry.old_lot_name, "INICIAL")
        self.assertEqual(entry.old_expiry_date, self.expiry)
        self.assertEqual(entry.new_lot_name, "NUEVO")
        self.assertFalse(entry.new_expiry_date)
        self.assertEqual(entry.source_product_id, data.product_id)
        self.assertEqual(entry.changed_by_id, self.env.user)

    def test_identical_values_and_other_fields_do_not_create_entries(self):
        data = self._individual()
        data.write({"lot_name": "INICIAL", "expiry_date": self.expiry})
        data.write({"label_title": "Otro título", "approx_weight": "1 kg", "label_type": "simple"})
        self.assertFalse(self._entries(data))

    def test_group_has_one_entry_with_actual_origin_product(self):
        group, members = self._group()
        members[1].write({"lot_name": "NUEVO", "expiry_date": False})
        entry = self._entries(group)
        self.assertEqual(len(entry), 1)
        self.assertEqual(entry.source_product_id, self.products[1])
        self.assertEqual(entry.old_lot_name, "INICIAL")
        self.assertEqual(entry.new_lot_name, "NUEVO")
        self.assertFalse(self.History.search([("product_data_id", "in", members.ids)]))
        self.assertEqual(set(members.mapped("lot_name")), {"NUEVO"})

    def test_direct_group_edits_have_clear_source(self):
        group, members = self._group()
        group.lot_name = "ADMIN"
        entry = self._entries(group)
        self.assertFalse(entry.source_product_id)
        self.assertTrue(entry.source_product_name)
        self.assertEqual(len(entry), 1)

    def test_individual_retains_only_ten_changes(self):
        data = self._individual()
        for index in range(15):
            data.write({"expiry_date": self.expiry + datetime.timedelta(days=index + 1)})
        entries = self._entries(data)
        self.assertEqual(len(entries), 10)
        self.assertEqual(entries[0].new_expiry_date, self.expiry + datetime.timedelta(days=15))
        self.assertEqual(entries[-1].old_expiry_date, self.expiry + datetime.timedelta(days=5))

    def test_group_retains_only_ten_shared_changes(self):
        group, members = self._group()
        for index in range(15):
            members[index % len(members)].lot_name = str(index)
        self.assertEqual(len(self._entries(group)), 10)
        self.assertFalse(self.History.search([("product_data_id", "in", members.ids)]))

    def test_restoring_individual_preserves_other_fields_and_logs_restore(self):
        data = self._individual()
        data.write({"lot_name": "ERROR", "expiry_date": False})
        entry = self._entries(data)
        wizard, popup, context = self._open(data)
        self.assertEqual(popup.history_ids, entry)
        entry.with_context(context).action_restore()
        self.assertEqual(data.lot_name, "INICIAL")
        self.assertEqual(data.expiry_date, self.expiry)
        self.assertEqual(wizard.expiry_date, self.expiry)
        self.assertEqual(data.label_title, "Título propio")
        self.assertEqual(data.approx_weight, "250 g")
        self.assertEqual(data.simple_text, "Texto propio")
        entries = self._entries(data)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].old_lot_name, "ERROR")
        self.assertEqual(entries[0].new_lot_name, "INICIAL")

    def test_restore_group_from_any_member_updates_all_and_logs_new_origin(self):
        group, members = self._group()
        members[0].lot_name = "ERROR"
        entry = self._entries(group)
        wizard, popup, context = self._open(members[2])
        self.assertEqual(popup.history_ids, entry)
        entry.with_context(context).action_restore()
        self.assertEqual(set(members.mapped("lot_name")), {"INICIAL"})
        self.assertEqual(set(members.mapped("expiry_date")), {self.expiry})
        self.assertEqual(self._entries(group)[0].source_product_id, members[2].product_id)
        self.assertEqual(wizard.lot_name, "INICIAL")

    def test_restore_oldest_entry_succeeds_even_when_retention_deletes_it(self):
        data = self._individual()
        for index in range(10):
            data.lot_name = str(index)
        oldest = self._entries(data)[-1]
        wizard, popup, context = self._open(data)
        oldest.with_context(context).action_restore()
        self.assertEqual(data.lot_name, "INICIAL")
        self.assertEqual(len(self._entries(data)), 10)
        self.assertFalse(oldest.exists())

    def test_cannot_restore_another_product_history(self):
        first = self._individual()
        other = self._individual(self.products[1])
        first.lot_name = "ERROR"
        wizard, popup, context = self._open(other)
        with self.assertRaises(ValidationError):
            self._entries(first).with_context(context).action_restore()
        self.assertEqual(other.lot_name, "INICIAL")

    def test_history_of_individual_cannot_restore_after_it_joins_a_group(self):
        data = self._individual()
        data.lot_name = "ERROR"
        entry = self._entries(data)
        group = self.env["label.50x25.lot.group"].create({"name": "Otro grupo", "lot_name": "GRUPO"})
        data.lot_group_id = group
        wizard, popup, context = self._open(data)
        with self.assertRaises(ValidationError):
            entry.with_context(context).action_restore()
        self.assertEqual(group.lot_name, "GRUPO")

    def test_internal_user_can_restore_but_cannot_forge_or_delete_history(self):
        user = new_test_user(self.env, login="label_history_user", groups="base.group_user")
        data = self._individual()
        data.with_user(user).lot_name = "ERROR"
        entry = self._entries(data).with_user(user)
        self.assertEqual(entry.changed_by_id, user)
        wizard, popup, context = self._open(data, user)
        entry.with_context(context).action_restore()
        self.assertEqual(data.lot_name, "INICIAL")
        with self.assertRaises(AccessError), self.cr.savepoint():
            entry.write({"old_lot_name": "FALSO"})
        with self.assertRaises(AccessError), self.cr.savepoint():
            entry.unlink()
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.History.with_user(user).create({
                "product_data_id": data.id, "company_id": data.company_id.id,
            })

    def test_history_isolated_by_company_and_deleted_with_owner(self):
        company = self.env["res.company"].create({"name": "Historial restringido"})
        data = self.Data.create({"product_id": self.products[0].id, "company_id": company.id})
        data.lot_name = "OTRA EMPRESA"
        entry = self._entries(data)
        user = new_test_user(self.env, login="history_company_user", groups="base.group_user")
        with self.assertRaises(AccessError):
            entry.with_user(user).read(["old_lot_name"])
        data.unlink()
        self.assertFalse(entry.exists())

    def test_apply_recorded_values_as_current_for_another_lot(self):
        data = self._individual()
        recorded_date = self.expiry + datetime.timedelta(days=10)
        data.write({"lot_name": "LOTE-B", "expiry_date": recorded_date})
        recorded = self._entries(data)
        data.write({"lot_name": "LOTE-C", "expiry_date": self.expiry + datetime.timedelta(days=20)})
        wizard, popup, context = self._open(data)
        action = recorded.with_context(context).action_apply()
        self.assertEqual(action["res_id"], wizard.id)
        self.assertEqual(data.lot_name, "LOTE-B")
        self.assertEqual(data.expiry_date, recorded_date)
        self.assertEqual(wizard.lot_name, "LOTE-B")
        self.assertEqual(wizard.expiry_date, recorded_date)
        self.assertEqual(data.label_title, "Título propio")
        self.assertEqual(data.approx_weight, "250 g")
        self.assertEqual(data.simple_text, "Texto propio")
        self.assertEqual(self._entries(data)[0].old_lot_name, "LOTE-C")
        self.assertEqual(self._entries(data)[0].new_lot_name, "LOTE-B")

    def test_apply_recorded_group_values_from_any_member(self):
        group, members = self._group()
        recorded_date = self.expiry + datetime.timedelta(days=10)
        members[0].write({"lot_name": "LOTE-B", "expiry_date": recorded_date})
        recorded = self._entries(group)
        members[1].write({"lot_name": "LOTE-C", "expiry_date": False})
        wizard, popup, context = self._open(members[2])
        recorded.with_context(context).action_apply()
        self.assertEqual(set(members.mapped("lot_name")), {"LOTE-B"})
        self.assertEqual(set(members.mapped("expiry_date")), {recorded_date})
        self.assertEqual(wizard.expiry_date, recorded_date)
        self.assertEqual(self._entries(group)[0].source_product_id, members[2].product_id)
        self.assertEqual(len(self._entries(group)), 3)

    def test_applying_already_current_values_does_not_duplicate_history(self):
        data = self._individual()
        data.lot_name = "LOTE-B"
        recorded = self._entries(data)
        wizard, popup, context = self._open(data)
        recorded.with_context(context).action_apply()
        self.assertEqual(len(self._entries(data)), 1)
        self.assertEqual(data.lot_name, "LOTE-B")

    def test_apply_oldest_recorded_values_respects_ten_entry_limit(self):
        data = self._individual()
        for index in range(10):
            data.lot_name = str(index)
        oldest = self._entries(data)[-1]
        wizard, popup, context = self._open(data)
        oldest.with_context(context).action_apply()
        self.assertEqual(data.lot_name, "0")
        self.assertEqual(wizard.lot_name, "0")
        self.assertEqual(len(self._entries(data)), 10)
        self.assertFalse(oldest.exists())

    def test_cannot_apply_another_products_recorded_values(self):
        first = self._individual()
        other = self._individual(self.products[1])
        first.lot_name = "LOTE-B"
        wizard, popup, context = self._open(other)
        with self.assertRaises(ValidationError):
            self._entries(first).with_context(context).action_apply()
        self.assertEqual(other.lot_name, "INICIAL")

    def test_internal_user_can_apply_recorded_values(self):
        user = new_test_user(self.env, login="label_history_apply_user", groups="base.group_user")
        data = self._individual()
        data.lot_name = "LOTE-B"
        recorded = self._entries(data)
        data.lot_name = "LOTE-C"
        wizard, popup, context = self._open(data, user)
        recorded.with_user(user).with_context(context).action_apply()
        self.assertEqual(data.lot_name, "LOTE-B")
        self.assertEqual(self._entries(data)[0].changed_by_id, user)
