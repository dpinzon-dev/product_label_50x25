import importlib.util
from pathlib import Path
import unittest

# The formatter deliberately has no Odoo dependency and can be tested locally.
spec = importlib.util.spec_from_file_location(
    "label_measurement", Path(__file__).resolve().parents[1] / "measurement.py",
)
measurement = importlib.util.module_from_spec(spec)
spec.loader.exec_module(measurement)


class TestMeasurementHelpers(unittest.TestCase):
    def test_default_grams_and_approximation(self):
        self.assertEqual(measurement.format_measurement("125"), "125 g aprox.")

    def test_approximation_can_be_disabled(self):
        self.assertEqual(measurement.format_measurement("250", "ml", False), "250 ml")

    def test_blank_quantity_prints_nothing(self):
        for value in (False, None, "", "  "):
            self.assertFalse(measurement.format_measurement(value))

    def test_decimal_comma_and_point_are_preserved(self):
        self.assertEqual(measurement.format_measurement("1,5", "kg"), "1,5 kg aprox.")
        self.assertEqual(measurement.format_measurement("1.5", "l", False), "1.5 l")

    def test_all_units_and_custom_unit(self):
        for unit, name in measurement.MEASUREMENT_UNITS:
            text = measurement.format_measurement("3", unit, False, "porciones")
            self.assertEqual(text, "3 porciones" if unit == "custom" else "3 " + unit)

    def test_invalid_amounts_are_rejected(self):
        for value in ("-1", "0", 0, "0,0", "125 g", "NaN", "1,2.3", "abc"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                measurement.format_measurement(value)

    def test_legacy_formats_are_parsed(self):
        for text, quantity, unit, approximate in [
            ("125g aprox", "125", "g", True),
            ("125 g aprox.", "125", "g", True),
            ("125 gramos aproximadamente", "125", "g", True),
            ("125 aprox", "125", "g", True),
            ("1,5 kilogramos", "1,5", "kg", False),
            ("250 mL", "250", "ml", False),
        ]:
            with self.subTest(text=text):
                values = measurement.parse_measurement(text)
                self.assertEqual(values["measurement_quantity"], quantity)
                self.assertEqual(values["measurement_unit"], unit)
                self.assertEqual(values["measurement_approximate"], approximate)

    def test_legacy_free_text_is_never_guessed_or_discarded(self):
        text = "Peso neto: 125 g (presentación especial)"
        self.assertIsNone(measurement.parse_measurement(text))
        values = measurement.prepare_measurement_values({"approx_weight": text})
        self.assertEqual(values["approx_weight"], text)
        self.assertFalse(values["measurement_configured"])

    def test_partial_edit_keeps_existing_unit_and_switch(self):
        current = {"measurement_quantity": "250", "measurement_unit": "ml", "measurement_approximate": False}
        values = measurement.prepare_measurement_values({"measurement_quantity": "500"}, current)
        self.assertEqual(values["approx_weight"], "500 ml")
        self.assertTrue(values["measurement_configured"])

    def test_clearing_quantity_keeps_unit_and_approximation_preferences(self):
        current = {"measurement_quantity": "250", "measurement_unit": "ml", "measurement_approximate": False}
        values = measurement.prepare_measurement_values({"measurement_quantity": False}, current)
        self.assertFalse(values["approx_weight"])
        self.assertEqual(values["measurement_unit"], "ml")
        self.assertFalse(values["measurement_approximate"])

    def test_other_fields_are_not_rewritten(self):
        values = measurement.prepare_measurement_values({"label_title": "Título"})
        self.assertEqual(values, {"label_title": "Título"})

    def test_new_products_have_blank_quantity_grams_and_approximation(self):
        values = measurement.parse_measurement(False)
        self.assertFalse(values["measurement_quantity"])
        self.assertEqual(values["measurement_unit"], "g")
        self.assertTrue(values["measurement_approximate"])
