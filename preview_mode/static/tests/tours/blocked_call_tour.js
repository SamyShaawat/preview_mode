/** @odoo-module **/
import { registry } from "@web/core/registry";

// PORT: a step without `run` clicks its element on Odoo 16 and 17 (nothing on 18+).
const noop = () => {};

registry.category("web_tour.tours").add("preview_mode_blocked_call", {
    test: true,
    steps: () => [
        { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
        { trigger: ".o_preview_toggle.o_preview_on", run: noop },
        { trigger: "button[name=preview_mode_test_call]", run: "click" },
        { trigger: ".o_preview_mode_dialog .alert-warning:contains(example.invalid)", run: noop },
        { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
        { trigger: "body:not(:has(.o_preview_mode_dialog)) .o_form_view", run: noop },
    ],
});
