import { registry } from "@web/core/registry";

const toggleOn = [
    { trigger: ".o_preview_toggle:not(.o_preview_on)", run: "click" },
    { trigger: ".o_preview_toggle.o_preview_on" },
];

registry.category("web_tour.tours").add("preview_mode_second_click", {
    steps: () => [
        ...toggleOn,
        { trigger: ".o_statusbar_status button[data-value=invoice]:not(:disabled)", run: ({ anchor }) => {
            anchor.click();
            anchor.click();
        } },
        { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
        // One click was previewed and the other ignored: no second popup, and the stage did not move.
        { trigger: "body:not(:has(.o_preview_mode_dialog)) .o_form_view" },
        { trigger: ".o_statusbar_status:has(button[data-value=contact].o_arrow_button_current)" },
    ],
});

registry.category("web_tour.tours").add("preview_mode_busy", {
    steps: () => [
        ...toggleOn,
        { trigger: "button[name=copy]", run: "click" },
        { trigger: ".modal-body:contains(Another preview is still running)" },
        { trigger: ".modal-footer button:contains(Go back)", run: "click" },
        { trigger: "body:not(:has(.modal)) .o_form_view" },
    ],
});
