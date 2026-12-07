/** @odoo-module **/

import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";

// Respaldo para retirar el iframe si el navegador nunca dispara "afterprint".
const IFRAME_MAX_LIFETIME_MS = 10 * 60 * 1000;

/**
 * Espera a que terminen de cargar las imágenes (código de barras) del iframe.
 * @param {Document} doc
 * @returns {Promise<void[]>}
 */
function waitForImages(doc) {
    const pending = Array.from(doc.images)
        .filter((img) => !img.complete)
        .map(
            (img) =>
                new Promise((resolve) => {
                    img.addEventListener("load", resolve, { once: true });
                    img.addEventListener("error", resolve, { once: true });
                })
        );
    return Promise.all(pending);
}

/**
 * Lanza el diálogo de impresión del navegador sobre el iframe del reporte.
 * @param {HTMLIFrameElement} iframe
 * @param {Function} onDone se invoca cuando se cierra el diálogo de impresión
 */
async function printIframe(iframe, onDone) {
    const iframeWindow = iframe.contentWindow;
    const iframeDocument = iframeWindow && iframeWindow.document;
    if (!iframeDocument || !iframeDocument.body || !iframeDocument.body.textContent.trim()) {
        throw new Error("The label report is empty.");
    }
    await waitForImages(iframeDocument);
    iframeWindow.addEventListener("afterprint", onDone, { once: true });
    iframeWindow.focus();
    iframeWindow.print();
}

/**
 * Acción de cliente "product_label_50x25.print": imprime el reporte HTML en un
 * iframe oculto, sin salir del formulario (se conserva el producto elegido).
 */
async function printLabelAction(env, action) {
    const url = action.params && action.params.url;
    if (!url) {
        return;
    }
    const iframe = document.createElement("iframe");
    iframe.setAttribute("aria-hidden", "true");
    iframe.style.cssText =
        "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden;";
    const timer = setTimeout(() => iframe.remove(), IFRAME_MAX_LIFETIME_MS);
    const cleanup = () => {
        clearTimeout(timer);
        iframe.remove();
    };
    iframe.addEventListener(
        "load",
        () => {
            printIframe(iframe, cleanup).catch((error) => {
                console.warn("No se pudo imprimir la etiqueta 50x25.", error);
                env.services.notification.add(
                    _t("No se pudo abrir el diálogo de impresión."),
                    { type: "danger" }
                );
                cleanup();
            });
        },
        { once: true }
    );
    iframe.src = url;
    document.body.appendChild(iframe);
}

/**
 * Share the generated label through the native file-sharing dialog when supported.
 */
async function shareLabelAction(env, action) {
    const { url, filename } = action.params || {};
    if (!url) {
        return;
    }

    if (
        typeof navigator.share !== "function" ||
        typeof navigator.canShare !== "function" ||
        typeof File !== "function"
    ) {
        env.services.notification.add(
            _t("Este dispositivo no es compatible con la función de compartir."),
            { type: "warning" }
        );
        return;
    }

    try {
        const response = await fetch(url);
        if (!response.ok) {
            const message = await response.text();
            throw new Error(message || `PNG request failed (${response.status}).`);
        }
        const blob = await response.blob();
        const file = new File([blob], filename || "etiqueta.png", { type: "image/png" });
        if (!navigator.canShare({ files: [file] })) {
            env.services.notification.add(
                _t("Este dispositivo no es compatible con la función de compartir archivos."),
                { type: "warning" }
            );
            return;
        }

        await navigator.share({
            files: [file],
            title: _t("Etiqueta de producto"),
            text: _t("Etiqueta 50x25 mm"),
        });
    } catch (error) {
        if (error.name === "AbortError") {
            return;
        }
        console.warn("No se pudo compartir la etiqueta.", error);
        env.services.notification.add(
            _t("No se pudo compartir la imagen."),
            { type: "danger" }
        );
    }
}

registry.category("actions").add("product_label_50x25.print", printLabelAction);
registry.category("actions").add("product_label_50x25.share", shareLabelAction);
