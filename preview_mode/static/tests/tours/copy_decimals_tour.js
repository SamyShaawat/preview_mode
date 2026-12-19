/** @odoo-module **/
import { registry } from "@web/core/registry";

// PORT: a step without `run` clicks its element on Odoo 16 and 17 (nothing on 18+).
const noop = () => {};

let copied = "";

registry.category("web_tour.tours").add("preview_mode_copy_decimals", {
    test: true,
    steps: () => [
        { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
        { trigger: ".o_preview_toggle.o_preview_on", run: noop },
        { trigger: "button[name=copy]", run: "click" },
        { trigger: ".o_preview_journal .o_preview_amount:contains(12.345)", run: () => {
            // Headless Chrome may refuse the clipboard: keep the text instead.
            navigator.clipboard.writeText = async (text) => {
                copied = text;
            };
        } },
        { trigger: ".o_preview_copy", run: "click" },
        { trigger: ".o_preview_mode_dialog", run: () => {
            if (copied.split("12.345").length !== 3) {
                throw new Error("Copied amounts must have the currency's 3 decimals: " + copied);
            }
        } },
        { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
        { trigger: "body:not(:has(.o_preview_mode_dialog)) .o_form_view", run: noop },
    ],
});
