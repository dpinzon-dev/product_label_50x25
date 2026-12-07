import datetime
import io
import json
import os
import tempfile
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from PIL import Image

from odoo import Command
from odoo.addons.product_label_50x25 import tools
from odoo.addons.product_label_50x25.report import label_50x25_image
from odoo.exceptions import ValidationError
from odoo.tests import Form
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.product_label_50x25.report.label_50x25_image import render_label_png

VALID_EAN13 = "2900000000650"
REPORT_MODEL = "report.product_label_50x25.report_label_50x25"


@tagged("post_install", "-at_install")
class TestLabel50x25(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.user.group_ids = [Command.link(
            cls.env.ref("product_label_50x25.group_label_50x25_manager").id,
        )]
        cls.product = cls.env["product.product"].create({
            "name": "Mani dulce",
            "barcode": VALID_EAN13,
        })
        cls.product_b = cls.env["product.product"].create({
            "name": "Mani salado",
            "barcode": "2900000000667",
        })
        cls.Wizard = cls.env["label.50x25.wizard"]

    def _make_wizard(self, **kwargs):
        vals = {
            "product_id": self.product.id,
            "lot_name": "0212",
            "expiry_date": datetime.date(2027, 4, 3),
        }
        vals.update(kwargs)
        return self.Wizard.create(vals)

    def _report_values(self, wizard):
        return self.env[REPORT_MODEL]._get_report_values([], wizard._get_label_data())

    def test_display_name_is_readable(self):
        self.assertEqual(self._make_wizard().display_name, "Etiqueta 50x25 mm")

    def test_default_custom_text(self):
        self.assertTrue(self.Wizard.default_get(["custom_text"])["custom_text"])

    def test_print_returns_client_action_and_stores_data(self):
        wizard = self._make_wizard(
            invima_registry="INVIMA NSA: 0007863-2019",
            distributor="DIST. EL ÉXITO MR",
            custom_text="Consérvese fresco y seco.",
        )
        action = wizard.action_print()
        self.assertEqual(action["tag"], "product_label_50x25.print")
        url = urlsplit(action["params"]["url"])
        self.assertEqual(url.path, "/report/html/product_label_50x25.report_label_50x25")
        options = json.loads(parse_qs(url.query)["options"][0])
        self.assertEqual(options["lot_name"], "0212")
        self.assertEqual(options["expiry_date"], "2027-04-03")

        defaults = self.env["label.50x25.config"]._get_label_defaults()
        self.assertEqual(defaults["distributor"], "DIST. EL ÉXITO MR")
        self.assertEqual(defaults["invima_registry"], "INVIMA NSA: 0007863-2019")

    def test_share_png_returns_client_action_with_safe_filename(self):
        wizard = self._make_wizard(label_title="Maní dulce / Premium")
        action = wizard.action_share_png()
        self.assertEqual(action["tag"], "product_label_50x25.share")
        self.assertEqual(
            action["params"],
            {
                "url": "/product_label_50x25/png/%s" % wizard.id,
                "filename": "etiqueta_50x25_Maní_dulce_Premium.png",
            },
        )

    def test_last_data_is_restored_per_product(self):
        self._make_wizard().action_print()
        self._make_wizard(label_type="simple", simple_text="Sin azúcar").action_print()
        with Form(self.Wizard) as form:
            form.product_id = self.product
            self.assertEqual(form.lot_name, "0212")
            self.assertEqual(form.expiry_date, datetime.date(2027, 4, 3))
            self.assertEqual(form.simple_text, "Sin azúcar")
            form.product_id = self.product_b
            self.assertFalse(form.lot_name)
            self.assertFalse(form.simple_text)

    def test_custom_title_and_approx_weight_are_saved_per_product(self):
        wizard = self._make_wizard(
            label_title="Maní dulce premium",
            approx_weight="125 g aprox.",
        )
        wizard.action_print()

        record = self.env["label.50x25.product.data"].search([
            ("product_id", "=", self.product.id),
            ("company_id", "=", wizard.company_id.id),
        ])
        self.assertEqual(record.label_title, "Maní dulce premium")
        self.assertEqual(record.approx_weight, "125 g aprox.")
        self.assertEqual(self.product.name, "Mani dulce")

        values = self._report_values(wizard)
        self.assertEqual(values["title"], "Maní dulce premium")
        self.assertEqual(values["approx_weight"], "125 g aprox.")
        self.assertEqual(
            render_label_png(self.env, values)[:8],
            b"\x89PNG\r\n\x1a\n",
        )

        with Form(self.Wizard) as form:
            form.product_id = self.product
            self.assertEqual(form.label_title, "Maní dulce premium")
            self.assertEqual(form.approx_weight, "125 g aprox.")
            form.product_id = self.product_b
            self.assertEqual(form.label_title, "Mani salado")
            self.assertFalse(form.approx_weight)

    def test_report_falls_back_to_product_name_without_custom_title(self):
        wizard = self._make_wizard(label_title=False)
        values = self._report_values(wizard)
        self.assertEqual(values["title"], self.product.display_name)

    def test_second_print_updates_instead_of_duplicating(self):
        self._make_wizard().action_print()
        self._make_wizard(lot_name="9999").action_print()
        records = self.env["label.50x25.product.data"].search([
            ("product_id", "=", self.product.id),
        ])
        self.assertEqual(len(records), 1)
        self.assertEqual(records.lot_name, "9999")

    def test_simple_label_does_not_require_lot_and_keeps_general_data(self):
        self._make_wizard().action_print()
        wizard = self._make_wizard(
            label_type="simple", lot_name=False, expiry_date=False, simple_text="",
        )
        wizard.action_print()
        record = self.env["label.50x25.product.data"].search([
            ("product_id", "=", self.product.id),
        ])
        self.assertEqual(record.lot_name, "0212")
        self.assertFalse(record.simple_text)

    def test_general_data_can_be_saved_without_product(self):
        family = self.Wizard.get_font_selection()[0][0]
        wizard = self.Wizard.create({
            "invima_registry": "INVIMA X",
            "distributor": "DIST Y",
            "rotate": True,
            "title_font_family": family,
            "title_font_style": "italic",
        })
        wizard.action_save_defaults()
        defaults = self.env["label.50x25.config"]._get_label_defaults()
        self.assertEqual(defaults["invima_registry"], "INVIMA X")
        self.assertTrue(defaults["rotate"])
        self.assertEqual(defaults["title_font_family"], family)
        self.assertEqual(defaults["title_font_style"], "italic")
        self.assertTrue(self.Wizard.default_get(["rotate"])["rotate"])
        with self.assertRaises(ValidationError):
            wizard.action_print()

    def test_regular_user_saves_product_data_but_not_general_defaults(self):
        user = self.env["res.users"].with_context(
            no_reset_password=True,
        ).create({
            "name": "Label User",
            "login": "label_50x25_user",
            "group_ids": [Command.set([self.env.ref("base.group_user").id])],
        })
        defaults_before = self.env["label.50x25.config"]._get_label_defaults()
        wizard = self.Wizard.with_user(user).create({
            "product_id": self.product.id,
            "company_id": self.env.company.id,
            "label_title": "Maní dulce especial",
            "lot_name": "0212",
            "expiry_date": datetime.date(2027, 4, 3),
            "approx_weight": "125 g aprox.",
            "distributor": "No persistir",
        })

        wizard._save_data()
        with self.assertRaises(ValidationError):
            wizard.action_save_defaults()

        product_data = self.env["label.50x25.product.data"].search([
            ("product_id", "=", self.product.id),
            ("company_id", "=", self.env.company.id),
        ])
        self.assertEqual(product_data.label_title, "Maní dulce especial")
        self.assertEqual(product_data.lot_name, "0212")
        self.assertEqual(product_data.approx_weight, "125 g aprox.")
        defaults_after = self.env["label.50x25.config"]._get_label_defaults()
        self.assertEqual(defaults_after, defaults_before)

    def test_invalid_barcode_blocks_print(self):
        self.product.barcode = "123"
        with self.assertRaises(ValidationError):
            self._make_wizard().action_print()

    def test_missing_lot_or_expiry_blocks_general_print(self):
        with self.assertRaises(ValidationError):
            self._make_wizard(lot_name="   ").action_print()
        with self.assertRaises(ValidationError):
            self._make_wizard(expiry_date=False).action_print()

    def test_quantity_limits(self):
        with self.assertRaises(ValidationError):
            self._make_wizard(quantity=0)

    def test_report_values(self):
        values = self._report_values(self._make_wizard(quantity=3, rotate=True))
        self.assertEqual(values["title"], "Mani dulce")
        self.assertEqual(values["barcode"], VALID_EAN13)
        self.assertEqual(values["expiry_text"], "03/04/2027")
        self.assertEqual(len(values["copies"]), 3)
        self.assertEqual((values["page_width"], values["page_height"]), (25, 50))

    def test_png_dimensions_for_both_types_and_rotation(self):
        for label_type in ("general", "simple"):
            wizard = self._make_wizard(label_type=label_type, simple_text="Texto", rotate=False)
            png = render_label_png(self.env, self._report_values(wizard))
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            width, height = Image.open(io.BytesIO(png)).size
            self.assertGreater(width, height)

            wizard.rotate = True
            rotated = render_label_png(self.env, self._report_values(wizard))
            self.assertEqual(Image.open(io.BytesIO(rotated)).size, (height, width))

    def test_custom_fonts_are_applied(self):
        available_family = self.Wizard.get_font_selection()[0][0]
        wizard = self._make_wizard(
            title_font_family=available_family, title_font_style="bold",
            meta_font_family=available_family, meta_font_style="italic",
            legal_font_family=available_family, legal_font_style="bold_italic",
        )
        values = self._report_values(wizard)
        self.assertEqual(values["title_font_family"], available_family)
        self.assertEqual(values["title_font_style"], "bold")
        self.assertEqual(values["meta_font_family"], available_family)
        self.assertEqual(values["meta_font_style"], "italic")
        self.assertEqual(values["legal_font_family"], available_family)
        self.assertEqual(values["legal_font_style"], "bold_italic")
        self.assertIn("font-weight: bold", values["legal_style"])
        self.assertIn("font-style: italic", values["legal_style"])
        self.assertTrue(values["title_style"].startswith("font-size:"))
        png = render_label_png(self.env, values)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")

    def test_dynamic_font_discovery_and_css(self):
        with tempfile.TemporaryDirectory() as module_path:
            font_dir = os.path.join(module_path, "static", "src", "fonts")
            os.makedirs(font_dir)
            for filename in ("Roboto-Regular.ttf", "Roboto-Bold.ttf", "OpenSans-BoldItalic.ttf"):
                with open(os.path.join(font_dir, filename), "wb"):
                    pass

            tools.get_font_directory.cache_clear()
            tools.get_available_font_files.cache_clear()
            tools.get_available_fonts.cache_clear()
            label_50x25_image._get_font_path.cache_clear()
            self.addCleanup(tools.get_font_directory.cache_clear)
            self.addCleanup(tools.get_available_font_files.cache_clear)
            self.addCleanup(tools.get_available_fonts.cache_clear)
            self.addCleanup(label_50x25_image._get_font_path.cache_clear)
            with patch.object(
                tools.odoo.modules.module, "get_module_path", return_value=module_path,
            ):
                self.assertEqual(
                    tools.get_available_fonts(),
                    {"OpenSans": ("bold_italic", "normal"), "Roboto": ("bold", "normal")},
                )
                self.assertEqual(
                    tools.get_available_font_files()["OpenSans"]["normal"],
                    "OpenSans-BoldItalic.ttf",
                )
                self.assertEqual(
                    tools.get_font_selection(),
                    [("OpenSans", "Open Sans"), ("Roboto", "Roboto")],
                )
                css = tools.get_font_face_css()
                self.assertIn("font-family: 'Roboto'", css)
                self.assertIn("Roboto-Regular.ttf", css)
                self.assertIn("font-style: italic", css)
                self.assertEqual(
                    label_50x25_image._get_font_path("Roboto", "italic"),
                    os.path.join(font_dir, "Roboto-Regular.ttf"),
                )

    def test_google_font_names_and_variable_variants(self):
        with tempfile.TemporaryDirectory() as module_path:
            font_dir = os.path.join(module_path, "static", "fonts")
            os.makedirs(font_dir)
            filenames = (
                "Roboto-VariableFont_wdth,wght.ttf",
                "Roboto-Italic-VariableFont_wdth,wght.ttf",
                "Roboto_Condensed-Black.ttf",
                "PlayfairDisplay-VariableFont_wght.ttf",
                "PlayfairDisplay-Italic-VariableFont_wght.ttf",
                "PlayfairDisplay-Black.ttf",
                "CourierPrime-Regular.ttf",
                "CourierPrime-Italic.ttf",
                "CourierPrime-BoldItalic.ttf",
                "CourierPrime-Bold.ttf",
            )
            for filename in filenames:
                with open(os.path.join(font_dir, filename), "wb"):
                    pass

            tools.get_font_directory.cache_clear()
            tools.get_available_font_files.cache_clear()
            tools.get_available_fonts.cache_clear()
            label_50x25_image._get_font_path.cache_clear()
            self.addCleanup(tools.get_font_directory.cache_clear)
            self.addCleanup(tools.get_available_font_files.cache_clear)
            self.addCleanup(tools.get_available_fonts.cache_clear)
            self.addCleanup(label_50x25_image._get_font_path.cache_clear)
            with patch.object(
                tools.odoo.modules.module, "get_module_path", return_value=module_path,
            ):
                fonts = tools.get_available_font_files()
                self.assertEqual(fonts["Roboto"]["normal"], filenames[0])
                self.assertEqual(fonts["Roboto"]["bold"], filenames[0])
                self.assertEqual(fonts["Roboto"]["italic"], filenames[1])
                self.assertEqual(fonts["Roboto"]["bold_italic"], filenames[1])
                self.assertEqual(fonts["Roboto Condensed"]["bold"], filenames[2])
                self.assertEqual(fonts["PlayfairDisplay"]["bold"], filenames[5])
                self.assertEqual(
                    label_50x25_image._get_font_path("CourierPrime", "bold_italic"),
                    os.path.join(font_dir, "CourierPrime-BoldItalic.ttf"),
                )
                css = tools.get_font_face_css()
                self.assertIn("/product_label_50x25/static/fonts/", css)
                self.assertIn("font-weight: 100 900; font-style: normal", css)
                self.assertIn("font-weight: 100 900; font-style: italic", css)

    def test_preview_stays_horizontal_when_rotation_is_enabled(self):
        import base64
        wizard = self._make_wizard(rotate=True)
        preview = Image.open(io.BytesIO(base64.b64decode(wizard.preview_png)))
        self.assertGreater(*preview.size)

        printable = Image.open(io.BytesIO(
            render_label_png(self.env, self._report_values(wizard), target_dpi=150)
        ))
        self.assertLess(*printable.size)

    def test_preview_is_generated(self):
        import base64
        wizard = self._make_wizard()
        self.assertTrue(wizard.preview_png)
        self.assertEqual(
            base64.b64decode(wizard.preview_png)[:8], b"\x89PNG\r\n\x1a\n",
        )
        preview = Image.open(io.BytesIO(base64.b64decode(wizard.preview_png)))
        self.assertEqual(preview.size, (295, 147))
        self.assertAlmostEqual(preview.info["dpi"][0], 150, delta=1)

    def test_preview_without_product_or_barcode(self):
        """El preview debe tolerar un wizard vacío (no bloquea el formulario)."""
        import base64
        wizard = self.Wizard.create({})
        self.assertFalse(wizard.barcode_is_valid)
        self.assertTrue(wizard.preview_png)
        self.assertEqual(
            base64.b64decode(wizard.preview_png)[:8], b"\x89PNG\r\n\x1a\n",
        )

    def test_preview_updates_with_form_changes(self):
        import base64
        wizard = self._make_wizard()
        before = base64.b64decode(wizard.preview_png)
        wizard.write({"lot_name": "OTRO-LOTE"})
        after = base64.b64decode(wizard.preview_png)
        self.assertNotEqual(before, after)
    def test_wizard_creation_persists_draft_without_printing(self):
        wizard = self._make_wizard(expiry_date=False, approx_weight="125 g")
        record = self.env["label.50x25.product.data"].search([
            ("product_id", "=", self.product.id),
            ("company_id", "=", wizard.company_id.id),
        ])
        self.assertEqual(record.lot_name, "0212")
        self.assertFalse(record.expiry_date)
        self.assertEqual(record.approx_weight, "125 g")
        wizard.unlink()
        self.assertTrue(record.exists())

    def test_wizard_edits_persist_without_printing(self):
        wizard = self._make_wizard()
        wizard.write({"lot_name": "NUEVO", "expiry_date": False})
        restored = self.Wizard.create({"product_id": self.product.id})
        self.assertEqual(restored.lot_name, "NUEVO")
        self.assertFalse(restored.expiry_date)

    def test_switching_product_keeps_both_products_data(self):
        first = self._make_wizard()
        second = self._make_wizard(product_id=self.product_b.id, lot_name="LOTE-B")
        first.lot_name = "LOTE-A"
        first.product_id = self.product_b
        self.assertEqual(first.lot_name, "LOTE-B")
        first.product_id = self.product
        self.assertEqual(first.lot_name, "LOTE-A")
        self.assertEqual(second.lot_name, "LOTE-B")

    def test_onchange_does_not_persist_until_form_is_saved(self):
        Data = self.env["label.50x25.product.data"]
        domain = [("product_id", "=", self.product.id)]
        with Form(self.Wizard) as form:
            form.product_id = self.product
            form.lot_name = "BORRADOR"
            self.assertFalse(Data.search(domain))
        self.assertEqual(Data.search(domain).lot_name, "BORRADOR")

    def test_general_settings_autosave_without_a_product(self):
        self.Wizard.create({"distributor": "DISTRIBUIDOR GUARDADO"})
        defaults = self.env["label.50x25.config"]._get_label_defaults()
        self.assertEqual(defaults["distributor"], "DISTRIBUIDOR GUARDADO")

    def test_print_uses_requested_copies_then_resets_to_one(self):
        wizard = self._make_wizard(quantity=8)
        action = wizard.action_print()
        options = json.loads(parse_qs(urlsplit(action["params"]["url"]).query)["options"][0])
        self.assertEqual(options["quantity"], 8)
        self.assertEqual(wizard.quantity, 1)
        second = wizard.action_print()
        options = json.loads(parse_qs(urlsplit(second["params"]["url"]).query)["options"][0])
        self.assertEqual(options["quantity"], 1)

    def test_rejected_print_keeps_requested_copies(self):
        wizard = self._make_wizard(quantity=8, expiry_date=False)
        with self.assertRaises(ValidationError):
            wizard.action_print()
        self.assertEqual(wizard.quantity, 8)

    def test_label_type_is_remembered_per_product(self):
        wizard = self._make_wizard(label_type="simple")
        restored = self.Wizard.create({"product_id": self.product.id})
        self.assertEqual(restored.label_type, "simple")
        restored.product_id = self.product_b
        self.assertEqual(restored.label_type, "general")
        restored.product_id = self.product
        self.assertEqual(restored.label_type, "simple")
        wizard.label_type = "general"
        self.assertEqual(self.Wizard.create({"product_id": self.product.id}).label_type, "general")

    def test_label_type_changes_in_product_onchange(self):
        self._make_wizard(label_type="simple")
        with Form(self.Wizard) as form:
            form.product_id = self.product
            self.assertEqual(form.label_type, "simple")
            form.product_id = self.product_b
            self.assertEqual(form.label_type, "general")
