/** @odoo-module **/
import { rpcService } from "@web/core/network/rpc_service";
import { ORM } from "@web/core/orm_service";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { RelationalModel as FormModel } from "@web/views/basic_relational_model";
import { RelationalModel } from "@web/views/relational_model";

// Custom screens call the server through the `orm` service, not through a button. This file knows
// which of those calls come from the user's click, and hands them to the preview service.
//
// A browser cannot say which click a promise belongs to, so the click is carried along: it is current
// while its handlers run, and again right after each server answer it was waiting for. Known limit: the
// click is lost when a screen waits for something else (a timer, a file being read) before it calls.

/** Rejection of a call the user did not confirm. The screen's own catch/finally puts it back in order. */
export class PreviewCancelled extends Error {
    constructor() {
        super(_t("Cancelled. Nothing was saved."));
        this.name = "PreviewCancelled";
        // Screens show `err.data.message` of a server error: give them the same shape.
        this.data = { message: this.message };
    }
}

// Reading only, on every model: no need to ask the server.
const READ_METHODS = new Set([
    "fields_get", "formatted_read_group", "formatted_read_grouping_sets", "get_formview_action",
    "get_formview_id", "get_view", "get_views", "has_access", "name_get", "name_search", "onchange", "read",
    "read_group", "read_progress_bar", "search", "search_count", "search_read", "web_name_search",
    "web_read", "web_read_group", "web_search_read",
]);
// Typing a new tag or name in a form is part of filling it in, like the form's Save.
const FORM_METHODS = new Set(["name_create"]);
// How folded, sorted or wide the user's own screen is: not data (owner decision, 2026-12-22).
const SETTINGS = "res.users.settings";

// Enough promise steps for the code that waits for an answer to go on, all before any timer can run.
const STEPS = 60;

let current = null; // the click being handled
let turn = 0;
let interceptor = null;
let liveRpc = null; // what the real orm service calls (sample data has its own)

/** The click whose code is running now, or null: {label, confirmed, cancelled, ended}. */
export function currentClick() {
    return current;
}

/** Make `click` current for the code that continues right after this. */
export function resume(click) {
    current = click;
    const mine = ++turn;
    let left = STEPS;
    const step = () => {
        if (turn !== mine) {
            return;
        }
        if (left--) {
            queueMicrotask(step);
        } else {
            current = null;
        }
    };
    step();
}

function clickLabel(target) {
    const el = target.closest?.("button, a, [role=button], [role=menuitem], .btn");
    // PORT: Odoo 16 shows buttons in capitals and `innerText` returns those: use the text as written.
    const text = el && (el.textContent.trim() || el.title || el.getAttribute("aria-label"));
    return text ? text.split("\n")[0].slice(0, 60) : _t("Continue");
}

/**
 * Start following clicks.
 * @param {{isEnabled: () => boolean, bus: EventBus, intercept: (req, run, click) => Promise}} options
 */
export function followClicks({ isEnabled, bus, intercept }) {
    interceptor = intercept;
    window.addEventListener(
        "click",
        (ev) => {
            if (!isEnabled() || ev.target.closest?.(".o_preview_mode_dialog")) {
                current = null;
                return;
            }
            const click = { label: clickLabel(ev.target) };
            current = click;
            const mine = ++turn;
            // The handlers of a real click are separate steps, so only the next task ends it.
            setTimeout(() => {
                if (turn === mine) {
                    current = null;
                }
            });
        },
        true
    );
    // A new page is being opened: what it loads is not the click any more.
    bus.addEventListener("ACTION_MANAGER:UPDATE", ({ detail }) => {
        if (current && detail?.Component) {
            current.ended = true;
        }
    });
}

// PORT: Odoo 18 to 20 export one `rpc` function; on 16 and 17 it is a service, started before any screen.
patch(rpcService, "preview_mode.rpc", {
    start() {
        const send = this._super(...arguments);
        liveRpc = function rpc(...args) {
            const click = current;
            const promise = send(...args);
            if (!click) {
                return promise;
            }
            const followed = promise.then(
                (result) => {
                    resume(click);
                    return result;
                },
                (error) => {
                    resume(click);
                    throw error;
                }
            );
            followed.abort = promise.abort;
            return followed;
        };
        return liveRpc;
    },
});

/** The same orm service, for calls that are never previewed. */
export function withoutPreview(orm) {
    return Object.assign(Object.create(orm), { _previewSkip: true });
}

// PORT: on 16 `this._super` only lives during the synchronous part of the call: bind it first.
patch(ORM.prototype, "preview_mode.orm", {
    call(model, method, args = [], kwargs = {}) {
        const _super = this._super.bind(this);
        const run = () => _super(model, method, args, kwargs);
        const click = current;
        if (
            !interceptor || !click || click.ended || click.confirmed ||
            this._previewSkip || this.rpc !== liveRpc || // sample data
            READ_METHODS.has(method) || FORM_METHODS.has(method) || String(model).startsWith(SETTINGS)
        ) {
            return run();
        }
        return interceptor({ model, method, args, kwargs }, run, click);
    },
});

// Forms, lists and kanbans: their Save, drag and drop and quick create are what the user typed or moved,
// and their other clicks are previewed by name in preview_list.js.
// PORT: Odoo 16 has one model for forms and another for lists and kanbans.
const quietOrm = {
    setup() {
        this._super(...arguments);
        this.orm = withoutPreview(this.orm);
    },
};
patch(RelationalModel.prototype, "preview_mode.quiet_orm", quietOrm);
patch(FormModel.prototype, "preview_mode.quiet_orm", quietOrm);
