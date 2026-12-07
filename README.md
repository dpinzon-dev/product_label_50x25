# Product Label 50x25 — Odoo 19

Create product labels measuring **50 x 25 mm** using a general or simple layout.
50 x 25 mm is not exactly 2 x 1 inches; configure the actual paper dimensions.

## Requirements and installation

Requires Odoo 19, `product`, Pillow (`PIL`) and ReportLab in the Python
environment running Odoo. The Python libraries are declared in the manifest.
Copy `product_label_50x25` into your addons path, restart Odoo, update the apps
list and install **Product Label 50x25**. Upgrade after replacing an installed
version. It does not require Inventory, POS, Print Master or a hosted service.

## Use

1. Open **Etiquetas → Etiqueta 50x25 mm** as an internal user.
2. Choose a product with a valid EAN-13 barcode including its check digit.
3. Select the general or simple layout. General labels require lot and expiry.
4. Adjust text, fonts, rotation and copies, then preview the label.
5. Print through the browser, download a PNG, or share the PNG on a compatible
   device. Native sharing depends on the browser, secure context and device.

Select a 50 x 25 mm page, actual size/100% scale, no browser headers or footers
and suitable printer margins. Test with the target printer: PNG pixel density
alone does not guarantee physical dimensions. Browser printing opens the normal
print dialog; it does not silently send jobs to a printer.

## Configuration, data and permissions

The **Administrador de Etiquetas 50x25** role manages company-wide defaults.
Internal users may prepare labels and manage product label data and lot groups.
Company rules isolate persistent label configuration, product data and history.
Label lot/expiry values and their history belong to this module; they do not
create or update Inventory `stock.lot` records. INVIMA is editable label text;
the module does not verify a registration or provide regulatory certification.

The optional `product_label_50x25_print_master` bridge in the development
repository requires `ll_print_platform`. It is excluded from this standalone
app's publication package and is not needed for browser printing or PNG export.

## License and credits

Author and maintainer: **Diego Alexander Pinzon Camargo**.
Code: GNU Affero General Public License v3 only (`AGPL-3.0-only`; Odoo: `AGPL-3`).
See `LICENSE` and `LICENCIA.md`. The complete module source is supplied here.
Modified versions offered over a network must provide corresponding source
as required by section 13. Prior LGPL grants remain valid for prior releases.

Bundled fonts remain under the SIL Open Font License 1.1; see
`static/fonts/licenses` and `THIRD_PARTY_NOTICES.md`. Those assets are not
relicensed to AGPL.

Source repository (Odoo 19): [Product Label 50x25](https://github.com/dpinzon-dev/product_label_50x25/tree/19.0).
