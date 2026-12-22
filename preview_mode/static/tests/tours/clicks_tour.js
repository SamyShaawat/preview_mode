/** @odoo-module **/
import { Component, onWillDestroy, onWillStart, useState, xml } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const MODEL = "res.partner";
// PORT: a step without `run` clicks its element on Odoo 16 and 17 (nothing on 18+).
const noop = () => {};

// A custom screen like those of other modules: it calls the server itself. It loads data when it opens
// and polls with a timer, which must never open a popup.
class TestScreen extends Component {
    static template = xml`
        <div class="o_test_screen p-4">
            <button class="btn btn-primary o_single" t-on-click="single">Submit One</button>
            <button class="btn btn-primary o_several" t-on-click="several">Submit All</button>
            <button class="btn btn-primary o_whole" t-on-click="whole">Submit Whole</button>
            <button class="btn btn-secondary o_read" t-on-click="read">Refresh</button>
            <span class="o_busy" t-if="state.busy">busy</span>
            <span class="o_message" t-out="state.message"/>
            <span class="o_count" t-out="state.count"/>
        </div>`;
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.partnerId = this.props.action.params.partner_id;
        this.state = useState({ busy: false, message: "", count: 0 });
        onWillStart(() => this.orm.call(MODEL, "preview_mode_test_read", ["load"]));
        const timer = setInterval(() => this.orm.call(MODEL, "preview_mode_test_read", ["timer"]), 150);
        onWillDestroy(() => clearInterval(timer));
    }

    // No try/catch: "Go back" must not look like a crash.
    async single() {
        await this.orm.call(MODEL, "preview_mode_test_submit", [this.partnerId, "One"]);
        this.state.message = "done";
    }

    async steps() {
        await this.orm.call(MODEL, "preview_mode_test_read", ["step"]);
        const [attachment] = await this.orm.create("ir.attachment", [{ name: "steps.txt" }]);
        const id = await this.orm.call(MODEL, "preview_mode_test_create", [], { name: "Made by steps" });
        await this.orm.write("ir.attachment", [attachment], { res_model: MODEL, res_id: id });
        await this.orm.write(MODEL, [this.partnerId], { ref: "All" });
    }

    async several() {
        this.state.busy = true;
        try {
            await this.steps();
            this.state.message = "done";
        } catch (error) {
            this.state.message = error.data?.message || error.message;
        } finally {
            this.state.busy = false;
        }
    }

    async whole() {
        const preview = this.env.services.preview_mode;
        const mayRun =
            (await preview?.confirmClick({
                model: MODEL,
                method: "preview_mode_test_whole",
                args: [this.partnerId],
                label: "Submit Whole",
            })) ?? true;
        this.state.message = "not run";
        if (mayRun) {
            await this.steps();
            this.state.message = "done";
        }
    }

    async read() {
        this.state.count = await this.orm.call(MODEL, "preview_mode_test_read", ["click"]);
        this.state.message = "read";
    }
}
registry.category("actions").add("preview_mode_test_screen", TestScreen);

const menu = (item) => [
    { trigger: ".o_cp_action_menus .dropdown-toggle:has(.fa-cog)", run: "click" },
    { trigger: `.o-dropdown--menu .o_menu_item:contains(${item})`, run: "click" },
];
const selectBoth = [
    { trigger: ".o_data_row:contains(Click Co 1) .o_list_record_selector input", run: "click" },
    { trigger: ".o_data_row:contains(Click Co 2) .o_list_record_selector input", run: "click" },
    { trigger: ".o_list_selection_box", run: noop },
];
const listMenu = (item) => [
    { trigger: ".o_cp_action_menus .dropdown-toggle:contains(Actions)", run: "click" },
    { trigger: `.o-dropdown--menu .o_menu_item:contains(${item})`, run: "click" },
];
// PORT: Odoo 16 and 17 look for the trigger inside the open dialog.
const question = { trigger: ".modal-content:not(.o_preview_mode_dialog) .modal-footer .btn-primary", run: "click" };

// name: [steps up to the popup, label of the popup's button, Odoo's own question comes back when the toggle is off]
const CLICKS = {
    form_delete: [[...menu("Delete"), question], "Delete"],
    form_archive: [[...menu("Archive"), question], "Archive"],
    form_unarchive: [menu("Unarchive"), "Unarchive"],
    form_duplicate: [menu("Duplicate"), "Duplicate"],
    list_duplicate: [[...selectBoth, ...listMenu("Duplicate")], "Duplicate"],
    list_archive: [[...selectBoth, ...listMenu("Archive")], "Archive", [question]],
    menu_action: [menu("Mark With Action"), "Mark With Action"],
    button_action: [[{ trigger: "button:contains(Run Action)", run: "click" }], "Run Action"],
    screen_single: [[{ trigger: ".o_single", run: "click" }], "Submit One"],
    screen_several: [[{ trigger: ".o_several", run: "click" }], "Submit All"],
    screen_whole: [[{ trigger: ".o_whole", run: "click" }], "Submit Whole"],
};

function noDialog() {
    if (document.querySelector(".modal, .o_error_dialog")) {
        throw new Error("No popup may be open here");
    }
}

const PARTIAL = "This button may do more after this step";
for (const [name, [steps, label, whenOff = []]] of Object.entries(CLICKS)) {
    const popup = [
        { trigger: `.o_preview_mode_dialog .o_preview_confirm:contains(${label})`, run: noop },
        {
            trigger: ".o_preview_mode_dialog",
            run: () => {
                const partial = document.querySelector(".o_preview_mode_dialog").textContent.includes(PARTIAL);
                if (partial !== ["screen_single", "screen_several"].includes(name)) {
                    throw new Error("Only a call caught in a custom screen may say that more can follow");
                }
            },
        },
    ];
    const after = name.startsWith("screen_");
    registry.category("web_tour.tours").add(`preview_mode_click_${name}_back`, {
        test: true,
        steps: () => [
            ...steps,
            ...popup,
            { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
            { trigger: "body:not(:has(.modal)):not(:has(.o_busy))", run: noDialog },
            ...(name === "screen_several"
                ? [{ trigger: ".o_message:contains(Cancelled. Nothing was saved.)", run: noop }]
                : []),
            // The screen still works: the same click opens the popup again.
            ...(after
                ? [
                      ...steps,
                      ...popup,
                      { trigger: ".o_preview_mode_dialog .btn-secondary:contains(Go back)", run: "click" },
                      { trigger: "body:not(:has(.modal)):not(:has(.o_busy))", run: noDialog },
                  ]
                : []),
        ],
    });
    const settled = after
        ? [{ trigger: ".o_message:contains(done)", run: noDialog }]
        : [{ trigger: "body:not(:has(.o_preview_mode_dialog))", run: noop }];
    registry.category("web_tour.tours").add(`preview_mode_click_${name}_confirm`, {
        test: true,
        steps: () => [
            ...steps,
            ...popup,
            { trigger: ".o_preview_mode_dialog .o_preview_confirm", run: "click" },
            ...settled,
        ],
    });
    registry.category("web_tour.tours").add(`preview_mode_click_${name}_off`, {
        test: true,
        steps: () => [
            { trigger: ".o_preview_toggle:not(.o_preview_on)", run: noop },
            ...steps,
            ...whenOff,
            ...(after ? settled : []),
            // PORT: these tours do not wait for an async `run`, so the wait for the real run is a step.
            {
                trigger: "body:not(:has(.modal))",
                run: () => {
                    setTimeout(() => document.body.classList.add("o_test_waited"), 600);
                },
            },
            {
                trigger: "body.o_test_waited",
                run: () => {
                    if (document.querySelector(".o_preview_mode_dialog")) {
                        throw new Error("No popup when the toggle is off");
                    }
                },
            },
        ],
    });
}

registry.category("web_tour.tours").add("preview_mode_click_screen_read", {
    test: true,
    steps: () => [
        { trigger: ".o_preview_toggle.o_preview_on", run: noop },
        { trigger: ".o_read", run: "click" },
        { trigger: ".o_message:contains(read)", run: noDialog },
        { trigger: ".o_count:contains(7)", run: noop },
    ],
});

registry.category("web_tour.tours").add("preview_mode_click_button_window", {
    test: true,
    steps: () => [
        { trigger: ".o_preview_toggle.o_preview_on", run: noop },
        { trigger: ".o_form_view button:contains(Open Window)", run: "click" },
        {
            trigger: ".modal-content .o_form_view",
            run: () => {
                if (document.querySelector(".o_preview_mode_dialog, .o_error_dialog")) {
                    throw new Error("The window must open as usual");
                }
            },
        },
    ],
});
