from odoo.exceptions import ValidationError
from odoo.tests import Form
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestLabelMeasurement(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.products = cls.env["product.product"].create([
            {"name": "Medida A"}, {"name": "Medida B"},
        ])
        cls.Wizard = cls.env["label.50x25.wizard"]
        cls.Data = cls.env["label.50x25.product.data"]

    def _data(self, product=None):
        return self.Data.search([
            ("product_id", "=", (product or self.products[0]).id),
            ("company_id", "=", self.env.company.id),
        ])

    def test_new_product_defaults_to_empty_quantity_grams_and_approximation(self):
        wizard = self.Wizard.create({"product_id": self.products[0].id})
        self.assertFalse(wizard.measurement_quantity)
        self.assertEqual(wizard.measurement_unit, "g")
        self.assertTrue(wizard.measurement_approximate)
        self.assertFalse(wizard.approx_weight)

    def test_typing_only_a_number_formats_and_autosaves(self):
        wizard = self.Wizard.create({"product_id": self.products[0].id})
        wizard.measurement_quantity = "125"
        self.assertEqual(wizard.approx_weight, "125 g aprox.")
        self.assertEqual(self._data().approx_weight, "125 g aprox.")
        self.assertEqual(wizard._get_label_data()["approx_weight"], "125 g aprox.")

    def test_unit_and_approximation_are_restored_per_product(self):
        self.Wizard.create({
            "product_id": self.products[0].id, "measurement_quantity": "250",
            "measurement_unit": "ml", "measurement_approximate": False,
        })
        restored = self.Wizard.create({"product_id": self.products[0].id})
        self.assertEqual(restored.measurement_quantity, "250")
        self.assertEqual(restored.measurement_unit, "ml")
        self.assertFalse(restored.measurement_approximate)
        self.assertEqual(restored.approx_weight, "250 ml")
        restored.product_id = self.products[1]
        self.assertFalse(restored.measurement_quantity)
        self.assertEqual(restored.measurement_unit, "g")
        self.assertTrue(restored.measurement_approximate)
        self.assertFalse(restored.approx_weight)

    def test_form_onchange_generates_text_before_save(self):
        with Form(self.Wizard) as form:
            form.product_id = self.products[0]
            form.measurement_quantity = "125"
            self.assertEqual(form.approx_weight, "125 g aprox.")
            form.measurement_unit = "ml"
            form.measurement_approximate = False
            self.assertEqual(form.approx_weight, "125 ml")
        self.assertEqual(self._data().approx_weight, "125 ml")

    def test_custom_units_and_decimal_quantity(self):
        wizard = self.Wizard.create({
            "product_id": self.products[0].id, "measurement_quantity": "1,5",
            "measurement_unit": "custom", "measurement_custom_unit": "porciones grandes",
        })
        self.assertEqual(wizard.approx_weight, "1,5 porciones grandes aprox.")
        wizard._save_data()
        restored = self.Wizard.create({"product_id": self.products[0].id})
        self.assertEqual(restored.measurement_custom_unit, "porciones grandes")
        self.assertEqual(restored.measurement_quantity, "1,5")

    def test_clearing_quantity_keeps_preferences_but_prints_no_measurement(self):
        wizard = self.Wizard.create({
            "product_id": self.products[0].id, "measurement_quantity": "250",
            "measurement_unit": "ml", "measurement_approximate": False,
        })
        wizard.measurement_quantity = False
        self.assertFalse(wizard.approx_weight)
        restored = self.Wizard.create({"product_id": self.products[0].id})
        self.assertFalse(restored.measurement_quantity)
        self.assertEqual(restored.measurement_unit, "ml")
        self.assertFalse(restored.measurement_approximate)

    def test_partial_creation_preserves_a_saved_approximation_preference(self):
        self.Wizard.create({
            "product_id": self.products[0].id, "measurement_quantity": "250",
            "measurement_unit": "ml", "measurement_approximate": False,
        })
        wizard = self.Wizard.create({
            "product_id": self.products[0].id, "measurement_quantity": "500",
        })
        self.assertFalse(wizard.measurement_approximate)
        self.assertEqual(wizard.measurement_unit, "ml")
        self.assertEqual(wizard.approx_weight, "500 ml")

    def test_legacy_weight_is_parsed_without_losing_the_original_text(self):
        self.Data.create({"product_id": self.products[0].id, "approx_weight": "125g aprox"})
        wizard = self.Wizard.create({"product_id": self.products[0].id})
        self.assertEqual(wizard.measurement_quantity, "125")
        self.assertEqual(wizard.measurement_unit, "g")
        self.assertTrue(wizard.measurement_approximate)
        self.assertEqual(wizard.approx_weight, "125g aprox")

    def test_unrecognized_legacy_text_is_preserved_until_quantity_is_entered(self):
        legacy = "Peso neto: 125 g (presentación especial)"
        self.Data.create({"product_id": self.products[0].id, "approx_weight": legacy})
        wizard = self.Wizard.create({"product_id": self.products[0].id})
        wizard._save_data()
        self.assertEqual(self._data().approx_weight, legacy)
        wizard.measurement_quantity = "200"
        self.assertEqual(self._data().approx_weight, "200 g aprox.")

    def test_measurement_does_not_propagate_to_group_or_create_date_history(self):
        group = self.env["label.50x25.lot.group"].create({"name": "Medidas separadas"})
        members = self.Data.create([{
            "product_id": product.id, "lot_group_id": group.id,
        } for product in self.products])
        members[0].write({"measurement_quantity": "125"})
        self.assertEqual(members[0].approx_weight, "125 g aprox.")
        self.assertFalse(members[1].approx_weight)
        self.assertFalse(self.env["label.50x25.history"].search([("lot_group_id", "=", group.id)]))

    def test_invalid_quantity_is_rejected(self):
        wizard = self.Wizard.create({"product_id": self.products[0].id})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            wizard.measurement_quantity = "125 g"

    def test_partial_edits_on_multiple_products_keep_their_units(self):
        first = self.Data.create({
            "product_id": self.products[0].id, "measurement_quantity": "125",
            "measurement_unit": "g",
        })
        second = self.Data.create({
            "product_id": self.products[1].id, "measurement_quantity": "250",
            "measurement_unit": "ml", "measurement_approximate": False,
        })
        (first | second).write({"measurement_quantity": "500"})
        self.assertEqual(first.approx_weight, "500 g aprox.")
        self.assertEqual(second.approx_weight, "500 ml")

    def test_preview_refreshes_when_approximation_is_toggled(self):
        with Form(self.Wizard) as form:
            form.product_id = self.products[0]
            form.measurement_quantity = "125"
            self.assertEqual(form.approx_weight, "125 g aprox.")
            approximate_preview = form.preview_png
            self.assertTrue(approximate_preview)
            form.measurement_approximate = False
            self.assertEqual(form.approx_weight, "125 g")
            self.assertNotEqual(form.preview_png, approximate_preview)
            form.measurement_approximate = True
            self.assertEqual(form.approx_weight, "125 g aprox.")
            self.assertEqual(form.preview_png, approximate_preview)
