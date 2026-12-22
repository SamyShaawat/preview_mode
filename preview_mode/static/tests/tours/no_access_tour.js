/** @odoo-module **/

// PORT: Odoo 16 registers tours with web_tour.tour; 17+ uses registry.category("web_tour.tours").
import tour from "web_tour.tour";

// PORT: a step without `run` clicks its element on Odoo 16 and 17 (nothing on 18+).
const noop = () => {};

tour.register("preview_mode_no_access", { test: true }, [
    { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
    { trigger: ".o_preview_toggle.o_preview_on", run: noop },
    { trigger: "button[name=copy]", run: "click" },
    { trigger: ".o_preview_technical summary", run: "click" },
    { trigger: ".o_preview_technical .o_preview_what:contains((no access))", run: () => {
        if (document.querySelector(".o_preview_mode_dialog").textContent.includes("pm.tour.secret")) {
            throw new Error("The popup shows the name of a record the user may not read");
        }
    } },
    { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
    { trigger: "body:not(:has(.o_preview_mode_dialog)) .o_form_view", run: noop },
]);
