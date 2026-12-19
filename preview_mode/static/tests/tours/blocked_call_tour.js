import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("preview_mode_blocked_call", {
    steps: () => [
        { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
        { trigger: ".o_preview_toggle.o_preview_on" },
        { trigger: "button[name=preview_mode_test_call]", run: "click" },
        { trigger: ".o_preview_mode_dialog .alert-warning:contains(example.invalid)" },
        { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
        { trigger: "body:not(:has(.o_preview_mode_dialog)) .o_form_view" },
    ],
});
