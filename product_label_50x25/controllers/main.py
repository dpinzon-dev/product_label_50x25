import logging
import re

from werkzeug.exceptions import Forbidden, NotFound

from odoo import http
from odoo.exceptions import AccessError, UserError
from odoo.http import content_disposition, request

from ..report.label_50x25_image import render_label_png

_logger = logging.getLogger(__name__)


class Label50x25Controller(http.Controller):

    @http.route(
        "/product_label_50x25/png/<int:wizard_id>",
        type="http", auth="user", methods=["GET"],
    )
    def download_png(self, wizard_id, **kwargs):
        """Descarga la etiqueta del asistente como PNG.

        El acceso lo gobierna la regla implícita de los modelos transitorios:
        solo el usuario que creó el asistente puede leerlo.
        """
        wizard = request.env["label.50x25.wizard"].browse(wizard_id).exists()
        if not wizard:
            raise NotFound()
        try:
            wizard._check_printable()
            values = request.env[
                "report.product_label_50x25.report_label_50x25"
            ]._get_report_values([], wizard._get_label_data())
        except AccessError as err:
            raise Forbidden() from err
        except UserError as err:
            return request.make_response(
                str(err),
                headers=[("Content-Type", "text/plain; charset=utf-8")],
                status=400,
            )

        png = render_label_png(request.env, values)
        slug = re.sub(r"[^\w-]+", "_", values["title"]).strip("_") or "producto"
        return request.make_response(png, headers=[
            ("Content-Type", "image/png"),
            ("Content-Length", len(png)),
            ("Content-Disposition", content_disposition("etiqueta_50x25_%s.png" % slug)),
        ])
