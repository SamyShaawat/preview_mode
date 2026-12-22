import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("preview_mode_no_access", {
    steps: () => [
        { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
        { trigger: ".o_preview_toggle.o_preview_on" },
        { trigger: "button[name=copy]", run: "click" },
        { trigger: ".o_preview_technical summary", run: "click" },
        { trigger: ".o_preview_technical .o_preview_what:contains((no access))", run: () => {
            if (document.querySelector(".o_preview_mode_dialog").textContent.includes("pm.tour.secret")) {
                throw new Error("The popup shows the name of a record the user may not read");
            }
        } },
        { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
        { trigger: "body:not(:has(.o_preview_mode_dialog)) .o_form_view" },
    ],
});
