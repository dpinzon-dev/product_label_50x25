/** @odoo-module **/

import { registry } from "@web/core/registry";
import { RelationalModel } from "@web/model/relational_model/relational_model";
import { Record } from "@web/model/relational_model/record";
import { FormController } from "@web/views/form/form_controller";
import { formView } from "@web/views/form/form_view";

export class LabelAutosaveRecord extends Record {
    async _update(changes, options) {
        if (!this.config.isRoot || this.model._urgentSave) {
            return super._update(changes, options);
        }
        // _update runs inside the model mutex. Calling public save() here
        // would deadlock by trying to acquire that same mutex again.
        const switchesProduct = ["product_id", "company_id", "label_type"].some(
            (name) => Object.hasOwn(changes, name)
        );
        if (switchesProduct && this.dirty) {
            if (!(await this._save({ reload: false }))) {
                return false;
            }
        }
        await super._update(changes, options);
        // Keep onchange enabled, especially when loading another product.
        // Saving without reload also keeps the current input and preview.
        return this._save({ reload: false });
    }
}

class LabelAutosaveModel extends RelationalModel {
    static Record = LabelAutosaveRecord;
}

class LabelAutosaveController extends FormController {
    async afterExecuteActionButton(clickParams) {
        await super.afterExecuteActionButton(clickParams);
        if (clickParams.name === "action_print") {
            // Reload the server reset, including when the report uses an iframe.
            // A rejected print leaves the original quantity on the server.
            await this.model.load();
        }
    }

    async beforeLeave(options = {}) {
        if (options.forceLeave) {
            return super.beforeLeave(options);
        }
        // save() flushes the focused input and waits for pending updates.
        return this.save({
            reload: false,
            onError: (error, callbacks) => this.onSaveError(error, callbacks, true),
        });
    }
}

registry.category("views").add("label_50x25_autosave", {
    ...formView,
    Model: LabelAutosaveModel,
    Controller: LabelAutosaveController,
});
