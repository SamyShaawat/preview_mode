import { Component, onMounted, proxy, signal, t, useProps } from "@odoo/owl";
import { getCurrency } from "@web/core/currency";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { formatFloat } from "@web/core/utils/numbers";

// Same separator as SEPARATOR in models/where.py.
const PATH_SEPARATOR = " › ";

// In display order: what cannot be undone comes first.
const KINDS = [
    { kind: "deleted", icon: "delete", color: "text-danger" },
    { kind: "new", icon: "add_circle", color: "text-success" },
    { kind: "changed", icon: "edit", color: "text-info" },
];

function kindLabel(kind) {
    return { new: _t("New"), changed: _t("Changed"), deleted: _t("Deleted") }[kind] || "";
}

export class PreviewDialog extends Component {
    static template = "preview_mode.Dialog";
    static components = { Dialog };
    props = useProps({
        close: t.function(),
        title: t.string(),
        confirmLabel: t.string(),
        summary: t.string().optional(""),
        warnings: t.any(),
        changes: t.any(),
        emails: t.any(),
        journal: t.any(),
        sections: t.any(),
        incomplete: t.any(),
        onConfirm: t.function(),
    });

    setup() {
        this.notification = useService("notification");
        this.state = proxy({ busy: false });
        this.confirmRef = signal.ref();
        // The dialog focuses its first focusable element, here a group heading, and scrolls to it.
        // Start on Confirm, with the content at the top.
        onMounted(() => {
            const button = this.confirmRef();
            button.focus();
            button.closest(".modal-content").querySelector(".modal-body").scrollTop = 0;
        });
        const { changes, journal } = this.props;
        this.groups = KINDS.map((group) => ({
            ...group,
            label: kindLabel(group.kind),
            rows: changes
                .filter((row) => row.kind === group.kind)
                .map((row) => ({ ...row, path: row.where ? row.where.split(PATH_SEPARATOR) : [] })),
        })).filter((group) => group.rows.length);
        // The server caps the list and closes it with an "and N more" row.
        this.more = changes.find((row) => row.kind === "more");
        this.moves = journal.map((move) => ({
            ...move,
            debit: move.lines.reduce((sum, line) => sum + line.debit, 0),
            credit: move.lines.reduce((sum, line) => sum + line.credit, 0),
        }));
    }

    // Debit and credit are in the company currency (2 decimals, or 3 for KWD, 0 for JPY).
    formatAmount(value) {
        return formatFloat(value, { digits: getCurrency(user.activeCompany.currency_id)?.digits });
    }

    get blockingWarnings() {
        return this.props.warnings.filter((w) => w.blocking);
    }

    get softWarnings() {
        return this.props.warnings.filter((w) => !w.blocking);
    }

    get isEmpty() {
        const { changes, journal, sections, emails } = this.props;
        return ![changes, journal, sections, emails, this.blockingWarnings].some((list) => list.length);
    }

    // A click that only deletes gets the red button Odoo uses for deletes.
    get confirmClass() {
        return this.groups.length === 1 && this.groups[0].kind === "deleted" ? "btn-danger" : "btn-primary";
    }

    // "Confirming will fail" and "Confirming will update 1 invoice" contradict each other: the failure wins.
    get showSummary() {
        return this.props.summary && !this.blockingWarnings.length;
    }

    // The popup as plain text, for a chat message, a ticket or an approval mail.
    // Plain strings on purpose: Odoo's JS minifier drops the spaces inside nested template literals.
    get asText() {
        const p = this.props;
        const lines = [p.title, this.showSummary && p.summary, ...p.warnings.map((w) => w.text)];
        for (const row of p.changes) {
            const where = row.where && "(" + row.where + ")";
            lines.push(["-", kindLabel(row.kind), row.what, where].filter(Boolean).join(" "));
            for (const f of row.fields) {
                lines.push("    " + f.label + ": " + (f.old ? f.old + " -> " : "") + (f.new || _t("(empty)")));
            }
        }
        for (const move of p.journal) {
            lines.push(_t("Journal entry %s", move.move));
            for (const l of move.lines) {
                const amounts = [l.debit, l.credit].map((v) => (v ? this.formatAmount(v) : ""));
                lines.push("    " + [l.account, ...amounts].join("  "));
            }
        }
        for (const section of p.sections) {
            lines.push(section.title);
            lines.push(...section.rows.map((row) => "    " + row.join("  ")));
        }
        for (const mail of p.emails) {
            lines.push(_t("Email (not sent): %(subject)s -> %(to)s", { subject: mail.subject, to: mail.to }));
        }
        if (p.incomplete) {
            lines.push(_t("Some effects could not be previewed and may still happen when you confirm."));
        }
        return lines.filter(Boolean).join("\n");
    }

    async copy() {
        try {
            await navigator.clipboard.writeText(this.asText);
            this.notification.add(_t("Preview copied."), { type: "success" });
        } catch {
            this.notification.add(_t("Could not copy the preview."), { type: "warning" });
        }
    }

    async confirm() {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await this.props.onConfirm();
        } finally {
            this.props.close();
        }
    }

    back() {
        this.props.close();
    }
}
