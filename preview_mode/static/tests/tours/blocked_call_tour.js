/** @odoo-module **/

// PORT: Odoo 16 registers tours with web_tour.tour; 17+ uses registry.category("web_tour.tours").
import tour from "web_tour.tour";

// PORT: a step without `run` clicks its element on Odoo 16 and 17 (nothing on 18+).
const noop = () => {};

tour.register("preview_mode_blocked_call", { test: true }, [
    { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
    { trigger: ".o_preview_toggle.o_preview_on", run: noop },
    { trigger: "button[name=preview_mode_test_call]", run: "click" },
    { trigger: ".o_preview_mode_dialog .alert-warning:contains(example.invalid)", run: noop },
    { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
    { trigger: "body:not(:has(.o_preview_mode_dialog)) .o_form_view", run: noop },
]);
