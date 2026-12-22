/** @odoo-module **/
import { Component, onMounted, useRef, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";
import { sprintf } from "@web/core/utils/strings";
import { formatFloat } from "@web/views/fields/formatters";
import { session } from "@web/session";

// Same separator as SEPARATOR in models/where.py.
const PATH_SEPARATOR = " › ";

// PORT: Odoo 16 to 19 use Font Awesome; Odoo 20 uses Odoo icons.
// In display order: what cannot be undone comes first.
const KINDS = [
    { kind: "deleted", icon: "fa-trash", color: "text-danger" },
    { kind: "new", icon: "fa-plus-circle", color: "text-success" },
    { kind: "changed", icon: "fa-pencil", color: "text-info" },
];

function kindLabel(kind) {
    return { new: _t("New"), changed: _t("Changed"), deleted: _t("Deleted") }[kind] || "";
}

export class PreviewDialog extends Component {
    static template = "preview_mode.Dialog";
    static components = { Dialog };
    // PORT: Odoo 20 validates props with useProps(t...); 16 to 19 use static props.
    static props = {
        close: Function,
        title: String,
        confirmLabel: String,
        summary: { type: String, optional: true },
        notes: { type: Array, optional: true },
        told: { type: Array, optional: true },
        where: { type: String, optional: true },
        quiet: { type: Array, optional: true },
        details: { type: Array, optional: true },
        partial: { type: Boolean, optional: true },
        warnings: Array,
        changes: Array,
        emails: Array,
        journal: Array,
        sections: Array,
        incomplete: Boolean,
        onConfirm: Function,
    };

    setup() {
        this.notification = useService("notification");
        this.company = useService("company");
        // PORT: Owl 2 (Odoo 16 to 19) has useState and useRef; Owl 3 (Odoo 20) has proxy and signal.
        this.state = useState({ busy: false });
        this.confirmRef = useRef("confirm");
        // The dialog focuses its first focusable element, here a group heading, and scrolls to it.
        // Start on Confirm, with the content at the top.
        onMounted(() => {
            const button = this.confirmRef.el;
            button.focus();
            button.closest(".modal-content").querySelector(".modal-body").scrollTop = 0;
        });
        const { changes, journal, emails } = this.props;
        const { told = [], quiet = [], details = [] } = this.props;
        const rows = changes.filter((row) => row.kind !== "more");
        const main = rows.filter((row) => !row.technical);
        // The server caps the list and closes it with an "and N more" row.
        this.more = changes.find((row) => row.kind === "more");
        const seen = (row) => row.fields.filter((field) => !field.technical);
        // The fields of the record the user clicked on.
        this.clicked = main
            .filter((row) => row.clicked && row.kind === "changed")
            .map((row) => ({ ...row, fields: seen(row) }))
            .filter((row) => row.fields.length);
        // The other records, one group per kind of change and of record.
        this.groups = [];
        // One deleted record is the main sentence itself; several are listed by name.
        const deletedByName = main.filter((row) => row.clicked && row.kind === "deleted").length > 1;
        for (const row of main) {
            if (row.clicked && !(row.kind === "deleted" && deletedByName)) {
                continue;
            }
            let group = this.groups.find((g) => g.kind === row.kind && g.type === row.type);
            if (!group) {
                const kind = KINDS.find((k) => k.kind === row.kind);
                group = { ...kind, type: row.type, label: kindLabel(row.kind), rows: [] };
                this.groups.push(group);
            }
            group.rows.push({
                ...row,
                fields: seen(row),
                path: row.path && row.path !== this.props.where ? row.path.split(PATH_SEPARATOR) : [],
            });
        }
        const order = KINDS.map((k) => k.kind);
        this.groups.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
        this.onlyDeletes = main.length > 0 && main.every((row) => row.kind === "deleted");
        this.wherePath = this.props.where ? this.props.where.split(PATH_SEPARATOR) : [];
        this.told = [
            ...emails.map((mail) => ({ who: mail.to, what: sprintf(_t('Email: "%s"'), mail.subject) })),
            ...told.map((activity) => ({ who: activity.who, what: sprintf(_t('Activity: "%s"'), activity.what) })),
        ];
        // Everything recorded that is not above, so nothing is lost.
        this.technical = [
            ...rows
                .map((row) => (row.technical ? row : { ...row, fields: row.fields.filter((f) => f.technical) }))
                .filter((row) => row.technical || row.fields.length)
                .map((row) => ({
                    head: [kindLabel(row.kind), row.type, row.what !== row.type && row.what].filter(Boolean).join(" · "),
                    fields: row.fields,
                })),
            ...quiet.map((text) => ({ head: text, fields: [] })),
            ...details.map((name) => ({ head: sprintf(_t("Not shown: %s"), name), fields: [] })),
        ];
        this.moves = journal.map((move) => ({
            ...move,
            debit: move.lines.reduce((sum, line) => sum + line.debit, 0),
            credit: move.lines.reduce((sum, line) => sum + line.credit, 0),
        }));
    }

    // Debit and credit are in the company currency (2 decimals, or 3 for KWD, 0 for JPY).
    formatAmount(value) {
        // PORT: Odoo 19 and 20 read user.activeCompany; before that it is the company service (currency_id: see ir_http.py).
        return formatFloat(value, { digits: session.currencies[this.company.currentCompany.currency_id]?.digits });
    }

    get blockingWarnings() {
        return this.props.warnings.filter((w) => w.blocking);
    }

    get softWarnings() {
        return this.props.warnings.filter((w) => !w.blocking);
    }

    get isEmpty() {
        const { journal, sections, summary } = this.props;
        return ![journal, sections, this.clicked, this.groups, this.told, this.technical, this.props.warnings].some(
            (list) => list.length
        ) && !summary;
    }

    // A click that only deletes gets the red button Odoo uses for deletes.
    get confirmClass() {
        return this.onlyDeletes ? "btn-danger" : "btn-primary";
    }

    // "This will not work" and "The invoice will be updated" contradict each other: the failure wins.
    get showSummary() {
        return this.props.summary && !this.blockingWarnings.length;
    }

    get notes() {
        const notes = [...(this.blockingWarnings.length ? [] : this.props.notes || [])];
        if (this.props.partial) {
            notes.push(_t("This button may do more after this step. Only this step can be shown."));
        }
        return notes;
    }

    // The popup as plain text, for a chat message, a ticket or an approval mail.
    // Plain strings on purpose: Odoo's JS minifier drops the spaces inside nested template literals.
    get asText() {
        const p = this.props;
        const lines = [p.title, this.showSummary && p.summary, ...this.notes, ...p.warnings.map((w) => w.text)];
        const addFields = (fields) => {
            for (const f of fields) {
                lines.push("    " + f.label + ": " + (f.old ? f.old + " -> " : "") + (f.new || _t("(empty)")));
            }
        };
        for (const row of this.clicked) {
            lines.push(this.clicked.length > 1 ? row.what : _t("What changes"));
            addFields(row.fields);
        }
        for (const group of this.groups) {
            for (const row of group.rows) {
                const where = row.path.length && "(" + row.path.join(PATH_SEPARATOR) + ")";
                lines.push(["-", group.label, group.type + ":", row.what, where].filter(Boolean).join(" "));
                addFields(row.fields);
            }
        }
        for (const move of p.journal) {
            lines.push(sprintf(_t("Journal entry %s"), move.move));
            for (const l of move.lines) {
                const amounts = [l.debit, l.credit].map((v) => (v ? this.formatAmount(v) : ""));
                lines.push("    " + [l.account, ...amounts].join("  "));
            }
        }
        for (const section of p.sections) {
            lines.push(section.title);
            lines.push(...section.rows.map((row) => "    " + row.join("  ")));
        }
        if (this.told.length) {
            lines.push(_t("Who will be told"));
            lines.push(...this.told.map((t) => "    " + [t.who, t.what].filter(Boolean).join("  ")));
        }
        if (p.where) {
            lines.push(_t("Where to find it") + ": " + p.where);
        }
        if (p.incomplete) {
            lines.push(_t("Part of this click could not be previewed. It may do more when you confirm."));
        }
        if (this.technical.length) {
            lines.push(_t("Technical details"));
            for (const item of this.technical) {
                lines.push("- " + item.head);
                addFields(item.fields);
            }
        }
        return lines.filter(Boolean).join("\n");
    }

    async copy() {
        try {
            await navigator.clipboard.writeText(this.asText);
            this.notification.add(_t("Preview copied."), { type: "success" });
        } catch (_e) {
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
