/** @odoo-module **/

// PORT: Odoo 16 registers tours with web_tour.tour; 17+ uses registry.category("web_tour.tours").
import tour from "web_tour.tour";

// PORT: a step without `run` clicks its element on Odoo 16 and 17 (nothing on 18+).
const noop = () => {};

const toggleOn = [
    { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
    { trigger: ".o_preview_toggle.o_preview_on", run: noop },
];

tour.register("preview_mode_second_click", { test: true }, [
    ...toggleOn,
    { trigger: ".o_statusbar_status button[data-value=invoice]:not(:disabled)", run: () => {
        const stage = document.querySelector(".o_statusbar_status button[data-value=invoice]");
        stage.click();
        stage.click();
    } },
    { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
    // One click was previewed and the other ignored: no second popup, and the stage did not move.
    { trigger: "body:not(:has(.o_preview_mode_dialog)) .o_form_view", run: noop },
    { trigger: ".o_statusbar_status:has(button[data-value=contact].o_arrow_button_current)", run: noop },
]);

tour.register("preview_mode_busy", { test: true }, [
    ...toggleOn,
    { trigger: "button[name=copy]", run: "click" },
    { trigger: ".modal-body:contains(Another preview is still running)", run: noop },
    { trigger: ".modal-footer button:contains(Go back)", run: "click" },
    { trigger: "body:not(:has(.modal)) .o_form_view", run: noop },
]);
