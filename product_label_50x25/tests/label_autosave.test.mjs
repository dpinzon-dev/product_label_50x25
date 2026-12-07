import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

// Exercise the actual extension with a minimal Odoo model double. Full
// browser integration still needs the Odoo web client and a development DB.
function loadView() {
    let view;
    class Record {
        constructor() {
            this.config = { isRoot: true };
            this.model = {};
            this.dirty = false;
            this.data = { product_id: 1, lot_name: "A" };
            this.saved = new Map();
            this.events = [];
            this.saveResult = true;
        }
        async _update(changes) {
            this.events.push("update");
            if (Object.hasOwn(changes, "product_id")) {
                this.data = { ...this.saved.get(changes.product_id), ...changes };
            } else {
                Object.assign(this.data, changes);
            }
            this.dirty = true;
        }
        async _save(options) {
            this.events.push(`save:${this.data.product_id}`);
            assert.equal(options.reload, false);
            if (this.saveError) {
                throw this.saveError;
            }
            if (this.saveResult) {
                this.saved.set(this.data.product_id, { ...this.data });
                this.dirty = false;
            }
            return this.saveResult;
        }
    }
    class FormController {
        async afterExecuteActionButton() {}
        async beforeLeave(options) {
            return options.forceLeave ? "forced" : "base";
        }
    }
    const source = readFileSync(new URL("../static/src/js/label_autosave.js", import.meta.url), "utf8")
        .replace(/^import .*;$/gm, "")
        .replace("export class LabelAutosaveRecord", "class LabelAutosaveRecord");
    vm.runInNewContext(source, {
        Record, FormController, RelationalModel: class {}, formView: {},
        registry: { category: () => ({ add: (name, definition) => { view = definition; } }) },
    });
    return view;
}

test("a confirmed field change is saved immediately", async () => {
    const { Model } = loadView();
    const record = new Model.Record();
    await record._update({ lot_name: "EDITADO" });
    assert.equal(record.saved.get(1).lot_name, "EDITADO");
    assert.deepEqual(record.events, ["update", "save:1"]);
});

test("switching product saves the old product before loading the next", async () => {
    const { Model } = loadView();
    const record = new Model.Record();
    record.data.lot_name = "PENDIENTE";
    record.dirty = true;
    record.saved.set(2, { product_id: 2, lot_name: "B" });
    await record._update({ product_id: 2 });
    assert.equal(record.saved.get(1).lot_name, "PENDIENTE");
    assert.equal(record.saved.get(2).lot_name, "B");
    assert.deepEqual(record.events, ["save:1", "update", "save:2"]);
});

test("validation failure keeps the original product and edits", async () => {
    const { Model } = loadView();
    const record = new Model.Record();
    record.dirty = true;
    record.saveResult = false;
    assert.equal(await record._update({ product_id: 2 }), false);
    assert.equal(record.data.product_id, 1);
    assert.equal(record.dirty, true);
    assert.deepEqual(record.events, ["save:1"]);
});

test("network failure is propagated before changing product", async () => {
    const { Model } = loadView();
    const record = new Model.Record();
    record.dirty = true;
    record.saveError = new Error("Disconnected");
    await assert.rejects(record._update({ product_id: 2 }), /Disconnected/);
    assert.equal(record.data.product_id, 1);
});

test("nested records and urgent saves retain standard Odoo behavior", async () => {
    const { Model } = loadView();
    for (const urgent of [false, true]) {
        const record = new Model.Record();
        record.config.isRoot = urgent;
        record.model._urgentSave = urgent;
        await record._update({ lot_name: "CAMBIO" });
        assert.deepEqual(record.events, ["update"]);
    }
});

test("leaving flushes focused inputs even when dirty is not yet set", async () => {
    const { Controller } = loadView();
    const controller = new Controller();
    let called = false;
    controller.save = async (options) => {
        called = true;
        assert.equal(options.reload, false);
        return false;
    };
    assert.equal(await controller.beforeLeave(), false);
    assert.equal(called, true);
    assert.equal(await controller.beforeLeave({ forceLeave: true }), "forced");
});

test("printing reloads the quantity reset from the server", async () => {
    const { Controller } = loadView();
    const controller = new Controller();
    let loads = 0;
    controller.model = { load: async () => { loads++; } };
    await controller.afterExecuteActionButton({ name: "action_print" });
    assert.equal(loads, 1);
    await controller.afterExecuteActionButton({ name: "action_download_png" });
    assert.equal(loads, 1);
});
