/** @odoo-module **/

// PORT: Odoo 16 registers tours with web_tour.tour; 17+ uses registry.category("web_tour.tours").
import tour from "web_tour.tour";

// PORT: a step without `run` clicks its element on Odoo 16 and 17 (nothing on 18+).
const noop = () => {};

tour.register("preview_mode_confirm_step", { test: true }, [
    { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
    { trigger: ".o_preview_toggle.o_preview_on", run: noop },
    { trigger: "button[name=action_archive]:contains(Retire Contact)", run: "click" },
    { trigger: ".modal-footer .btn-primary:contains(Ok)", run: "click" },
    // The popup is named after the button of the form, not after the "Ok" of Odoo's own question.
    { trigger: ".o_preview_mode_dialog .modal-title:contains(Preview: Retire Contact)", run: noop },
    { trigger: ".o_preview_mode_dialog .modal-footer .btn:contains(Retire Contact)", run: noop },
    { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
    { trigger: "body:not(:has(.modal)) .o_form_view", run: noop },
]);
