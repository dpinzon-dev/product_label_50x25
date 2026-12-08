# SPDX-License-Identifier: AGPL-3.0-only
{
    "name": "Product Label 50x25",
    "summary": "50 x 25 mm product labels with browser printing and PNG download",
    "description": """
Standalone 50 x 25 mm product labels with general and simple layouts,
product name, lot, expiry date, INVIMA text, distributor, custom text and
EAN-13 barcodes. Includes browser printing, PNG download and device sharing
where supported. Browser and printer settings determine physical output size.
Print Master integration is a separate optional addon and is not required.
Source code is included under AGPL-3; bundled fonts retain their OFL license.
    """,
    "version": "19.0.1.11.3",
    "author": "Diego Alexander Pinzon Camargo",
    "maintainer": "Diego Alexander Pinzon Camargo",
    "website": "https://github.com/dpinzon-dev/product_label_50x25/tree/19.0",
    "icon": "/product_label_50x25/static/description/icon.png",
    "images": ["static/description/cover.png"],
    "category": "Inventory/Inventory",
    "license": "AGPL-3",
    "external_dependencies": {"python": ["PIL", "reportlab"]},
    "depends": [
        "product",
    ],
    "data": [
        "security/label_50x25_security.xml",
        "security/ir.model.access.csv",
        "report/label_50x25_report.xml",
        "report/label_50x25_templates.xml",
        "wizard/label_50x25_wizard_views.xml",
        "wizard/label_50x25_relation_wizard_views.xml",
        "wizard/label_50x25_history_wizard_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "product_label_50x25/static/src/js/label_actions.js",
            "product_label_50x25/static/src/js/label_autosave.js",
        ],
    },
    "installable": True,
    "application": True,
}
