/** @odoo-module **/
import { reactive } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { makeContext } from "@web/core/context";
import { _t } from "@web/core/l10n/translation";
import { sprintf } from "@web/core/utils/strings";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { PreviewCancelled, currentClick, followClicks, resume, withoutPreview } from "./preview_click";
import { PreviewDialog } from "./preview_dialog";

// PORT: _t() takes one argument on Odoo 16, so the values go in with sprintf().
// PORT: the button click is `action.doActionButton` (action_service.js on 16 to 19, action_plugin.js on 20).

// What a preview resolves to when the user goes back.
const BACK = Symbol("back");

// The keys doActionButton does not pass on to the action it runs (CTX_KEY_REGEX in action_service.js).
const CTX_KEY_REGEX =
    /^(?:(?:default_|search_default_|show_).+|.+_view_ref|group_by|group_by_no_leaf|active_id|active_ids|orderedBy)$/;

// The user went back: the screen gets a rejected call, and Odoo must not report it as an error.
registry.category("error_handlers").add(
    "preview_mode_cancelled",
    (env, error, originalError) => {
        if (originalError instanceof PreviewCancelled) {
            error.event?.preventDefault();
            return true;
        }
    },
    { sequence: 1 }
);

// Unpredictable token, or null when no secure random source exists (never a guessable one).
function newToken() {
    const c = globalThis.crypto;
    if (c?.randomUUID) {
        return c.randomUUID();
    }
    if (c?.getRandomValues) {
        return Array.from(c.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
    }
    return null;
}

// The button's text without Odoo's keyboard-hint overlay (shown while Alt is held).
function buttonText(button) {
    const clone = button.cloneNode(true);
    clone.querySelectorAll(".o_web_hotkey_overlay").forEach((el) => el.remove());
    return clone.textContent.trim();
}

export const previewService = {
    // PORT: Odoo 16 and 17 have `rpc` and `user` services; 18 and later export an `rpc` function and a `user` object.
    dependencies: ["action", "dialog", "notification", "orm", "rpc", "user"],
    start(env, { action, dialog, notification, orm, rpc, user }) {
        // PORT: `reactive` (Owl 2, Odoo 16 to 19); Odoo 20 uses `proxy` (Owl 3).
        const state = reactive({ enabled: Boolean(session.preview_mode_enabled) });
        const original = action.doActionButton.bind(action);
        // Button params carry no visible text, so remember the last clicked button for the label.
        let lastButton = null;
        // A nameless dialog button (the "Ok" of Odoo's own "Are you sure?") does not replace it.
        document.addEventListener("click", (ev) => {
            const button = ev.target.closest?.("button");
            if (button?.name || !ev.target.closest?.(".modal")) {
                lastButton = button;
            }
        }, true);

        async function showCreated(token) {
            const created = await rpc("/preview_mode/created", { token });
            if (!created.length) {
                return;
            }
            notification.add(_t("Created:"), {
                type: "success",
                sticky: true,
                className: "o_preview_created",
                buttons: created.map((rec) => ({
                    name: rec.name,
                    onClick: () => action.doAction({
                        type: "ir.actions.act_window",
                        res_model: rec.model,
                        res_id: rec.res_id,
                        views: [[false, "form"]],
                    }),
                })),
            });
        }

        // Nothing is known about the click: say so and let the user decide; the real run is never silent.
        function askWithoutPreview(body, run) {
            return new Promise((resolve, reject) => {
                dialog.add(ConfirmationDialog, {
                    title: _t("Preview unavailable"),
                    body,
                    confirmLabel: _t("Run without preview"),
                    confirm: () => {
                        resume(null); // "Run without preview" is not a new click to preview
                        run().then(resolve, reject);
                    },
                    cancelLabel: _t("Go back"),
                    cancel: () => resolve(BACK),
                });
            });
        }

        let last = Promise.resolve(); // previews run one after the other
        let popups = 0; // how many popups were opened so far

        function takeTurn() {
            const before = last;
            let release;
            last = new Promise((resolve) => (release = resolve));
            return before.then(() => release);
        }

        // Preview one click, then run it if the user confirms. Resolves to what `run(token)` returned,
        // or to BACK. `answered` is called when the user has the answer or its popup in front of them.
        async function previewAndRun(params, { label, partial, click }, run, answered) {
            const confirmed = async (token) => {
                if (click) {
                    click.confirmed = true;
                }
                answered();
                return run(token);
            };
            let result;
            try {
                result = await rpc("/preview_mode/run", { ...params, label, view_id: formViewId(params.model) });
            } catch (_e) {
                popups++;
                return askWithoutPreview(
                    sprintf(_t("The preview could not be built, so nothing is known about what %s will do."), label),
                    confirmed
                );
            }
            if (result.busy) {
                // Another tab of the same user.
                popups++;
                return askWithoutPreview(
                    sprintf(_t("Another preview is still running, so nothing is known about what %s will do."), label),
                    confirmed
                );
            }
            if (result.done) {
                return result.result; // it only read: this is the answer, no second run
            }
            if (!result.show) {
                if (result.notice) {
                    notification.add(result.notice, { type: "info" });
                }
                answered();
                return run();
            }
            if (click?.cancelled) {
                return BACK; // the user went back: the rest of that click saves nothing either
            }
            popups++;
            return new Promise((resolve, reject) => {
                let settled = false;
                const { show, busy, notice, ...props } = result;
                dialog.add(
                    PreviewDialog,
                    {
                        ...props,
                        title: sprintf(_t("Preview: %s"), label),
                        confirmLabel: label,
                        sections: result.sections || [],
                        partial: Boolean(partial),
                        onConfirm: async () => {
                            settled = true;
                            resume(null); // the click on the popup's own button
                            const running = confirmed(newToken());
                            running.then(resolve, reject);
                            await running.catch(() => {}); // the popup shows a spinner until then
                        },
                    },
                    { onClose: () => !settled && resolve(BACK) }
                );
            });
        }

        // The view of the form on the screen, for the labels and fields the user really sees.
        function formViewId(model) {
            const { action: shown } = action.currentController || {};
            return (shown?.res_model === model && shown.views?.find((view) => view[1] === "form")?.[0]) || false;
        }

        let pending = false; // the preview of a button is on its way

        // Preview one click: `req` = {model, method, ids, args, context, label}; `run(token)` is the real run.
        // Resolves after the user confirms (and run finished) or goes back.
        async function guard(req, run) {
            if (pending) {
                return; // an impatient second click: its popup is about to open
            }
            pending = true;
            const click = currentClick();
            const release = await takeTurn();
            const answered = () => {
                pending = false;
                release();
            };
            try {
                const outcome = await previewAndRun(
                    {
                        model: req.model,
                        method: req.method,
                        res_ids: req.ids,
                        args: req.args || [],
                        kwargs: { context: makeContext([user.context, ...req.context]) },
                    },
                    { label: req.label, click },
                    run,
                    answered
                );
                if (outcome === BACK) {
                    if (click) {
                        click.cancelled = true;
                    }
                    return;
                }
                return outcome;
            } finally {
                answered();
                resume(click);
            }
        }

        // A server call of a custom screen, made by a click (see preview_click.js).
        async function intercept({ model, method, args, kwargs }, run, click) {
            const seen = popups;
            const release = await takeTurn();
            try {
                if (click.confirmed) {
                    release(); // the user agreed to this click while the call was waiting
                    return await run();
                }
                if (popups !== seen) {
                    click.cancelled = true; // clicked again before the popup of the first click opened
                }
                const outcome = await previewAndRun(
                    {
                        model,
                        method,
                        res_ids: [],
                        args,
                        kwargs: { ...kwargs, context: { ...user.context, ...kwargs.context } },
                        direct: true,
                    },
                    { label: click.label, partial: true, click },
                    run,
                    release
                );
                if (outcome === BACK) {
                    click.cancelled = true;
                    throw new PreviewCancelled();
                }
                return outcome;
            } finally {
                release();
                resume(click);
            }
        }
        followClicks({ isEnabled: () => state.enabled, bus: env.bus, intercept });

        // A server action, from the Actions menu or a button. `context` is the one of the real run.
        function guardServerAction(id, context, label, run) {
            return guard(
                { model: "ir.actions.server", method: "run", ids: [id], context: [context], label },
                async (token) => {
                    await run(token);
                    if (token) {
                        await showCreated(token);
                    }
                }
            );
        }

        action.doActionButton = async function (params, options) {
            if (!state.enabled || params.special || !params.name) {
                return original(params, options);
            }
            const label =
                params.string ||
                // The clicked button's own text; falls back to a neutral word, never to the method name.
                (lastButton?.name === String(params.name) && buttonText(lastButton)) ||
                _t("Continue");
            const withToken = (token) =>
                original(
                    token ? { ...params, context: { ...(params.context || {}), preview_mode_token: token } } : params,
                    options
                );
            if (params.type === "action") {
                // The context doActionButton itself builds for the action; loading evaluates the action with it.
                const active = {
                    active_id: params.resId || null, active_ids: params.resIds, active_model: params.resModel,
                };
                const kept = Object.entries(params.context || {}).filter(([key]) => !CTX_KEY_REGEX.test(key));
                const context = makeContext([Object.fromEntries(kept), params.buttonContext, active]);
                const loaded = await action.loadAction(params.name, context);
                if (loaded?.type !== "ir.actions.server") {
                    return original(params, options);
                }
                return guardServerAction(loaded.id, context, label, withToken);
            }
            if (params.type !== "object") {
                return original(params, options);
            }
            let extra = [];
            if (params.args) {
                try {
                    extra = JSON.parse(params.args.replace(/'/g, '"'));
                } catch (_e) {
                    extra = [];
                }
            }
            return guard(
                {
                    model: params.resModel,
                    method: params.name,
                    ids: params.resId ? [params.resId] : params.resIds || [],
                    args: extra,
                    context: [params.context, params.buttonContext],
                    label,
                },
                async (token) => {
                    await withToken(token);
                    if (token) {
                        await showCreated(token);
                    }
                }
            );
        };

        return {
            state,
            guard,
            guardServerAction,
            /** A form's own Archive, Unarchive, Delete and Duplicate are previewed (other modules may check it). */
            coversFormActions: true,
            /**
             * For custom screens whose click makes several server calls: preview the whole click with one
             * server method, before the first call. Resolves to true when the click may run.
             * `args` and `kwargs` are those of `orm.call`. See docs/developer-guide.md.
             */
            async confirmClick({ model, method, args = [], kwargs = {}, label }) {
                if (!state.enabled) {
                    return true;
                }
                const click = currentClick();
                const release = await takeTurn();
                try {
                    const outcome = await previewAndRun(
                        {
                            model,
                            method,
                            res_ids: [],
                            args,
                            kwargs: { ...kwargs, context: { ...user.context, ...kwargs.context } },
                            direct: true,
                        },
                        { label: label || click?.label || _t("Continue") },
                        async () => true,
                        release
                    );
                    if (click) {
                        click[outcome === BACK ? "cancelled" : "confirmed"] = true;
                    }
                    return outcome !== BACK;
                } finally {
                    release();
                    resume(click);
                }
            },
            // A status bar click saves the record with the new stage: preview that write, then run `run`.
            previewWrite(record, values, label, run) {
                if (!state.enabled || !record.resId) {
                    return run();
                }
                return guard(
                    { model: record.resModel, method: "write", ids: [record.resId], args: [values], context: [], label },
                    () => run()
                );
            },
            async toggle() {
                const enabled = !state.enabled;
                await withoutPreview(orm).write("res.users", [user.userId], { preview_mode_enabled: enabled });
                state.enabled = enabled;
            },
        };
    },
};

registry.category("services").add("preview_mode", previewService);
