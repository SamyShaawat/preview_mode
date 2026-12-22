/** @odoo-module **/

import { makeContext } from "@web/core/context";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { ActionMenus } from "@web/search/action_menus/action_menus";
import { Record as FormRecord } from "@web/views/basic_relational_model";
import { ListController } from "@web/views/list/list_controller";
import { DynamicGroupList, DynamicRecordList, Record as RelationalRecord } from "@web/views/relational_model";
import { session } from "@web/session";

// List-view mass actions (Archive, Unarchive, Delete) call the ORM directly, not a button, so they
// bypass the button wrapper in preview_service.js. Preview them on every selected record.
// PORT: on 16 these live in ListController (toggleArchiveState, deleteConfirmationDialogProps,
// getActionMenuItems); 20.0 patches DynamicList (_toggleArchive, _deleteRecords).
patch(ListController.prototype, "preview_mode.list", {
    async toggleArchiveState(archive) {
        // this._super only lives during the synchronous part of the call: bind it before any await.
        const _super = this._super.bind(this);
        const preview = this.env.services.preview_mode;
        const resIds = preview && preview.state.enabled ? await this.model.root.getResIds(true) : [];
        if (!resIds.length) {
            return _super(archive);
        }
        return preview.guard(
            {
                model: this.props.resModel,
                method: archive ? "action_archive" : "action_unarchive",
                ids: resIds,
                context: [this.model.root.context],
                label: archive ? _t("Archive") : _t("Unarchive"),
            },
            () => _super(archive)
        );
    },

    // With Preview on, the popup is the confirmation: skip Odoo's own "Are you sure?" for Archive.
    // Delete keeps Odoo's dialog (a delete cannot be undone), then the preview follows it.
    getActionMenuItems() {
        const menus = this._super(...arguments);
        const preview = this.env.services.preview_mode;
        const archive = menus.other.find((item) => item.key === "archive");
        if (archive && preview) {
            // Checked at click time: the menu is built before the switch may have been turned on.
            const original = archive.callback;
            archive.callback = () =>
                preview.state.enabled ? this.toggleArchiveState(true) : original();
        }
        return menus;
    },

    get deleteConfirmationDialogProps() {
        const props = this._super();
        const preview = this.env.services.preview_mode;
        if (!preview || !preview.state.enabled) {
            return props;
        }
        const confirm = props.confirm;
        props.confirm = async () => {
            const resIds = await this.model.root.getResIds(true);
            if (!resIds.length) {
                return confirm();
            }
            return preview.guard(
                {
                    model: this.props.resModel,
                    method: "unlink",
                    ids: resIds,
                    context: [this.model.root.context],
                    label: _t("Delete"),
                },
                () => confirm()
            );
        };
        return props;
    },
});

// Archive and Unarchive of a kanban column (the list view goes through toggleArchiveState above).
function previewColumn(list, isSelected, method, label, run) {
    const preview = list.model.env.services.preview_mode;
    if (isSelected || !preview || !preview.state.enabled) {
        return run();
    }
    return list.getResIds(false).then((ids) =>
        ids.length ? preview.guard({ model: list.resModel, method, ids, context: [list.context], label }, run) : run()
    );
}

patch(DynamicRecordList.prototype, "preview_mode.column", {
    archive(isSelected) {
        const _super = this._super.bind(this);
        return previewColumn(this, isSelected, "action_archive", _t("Archive"), () => _super(isSelected));
    },
    unarchive(isSelected) {
        const _super = this._super.bind(this);
        return previewColumn(this, isSelected, "action_unarchive", _t("Unarchive"), () => _super(isSelected));
    },
});

// Deleting a group (a kanban column) deletes the record it stands for, a stage for example.
patch(DynamicGroupList.prototype, "preview_mode.groups", {
    async deleteGroups(groups) {
        const _super = this._super.bind(this);
        const preview = this.model.env.services.preview_mode;
        const ids = groups.map((group) => group.value).filter((id) => typeof id === "number");
        const { relation } = this.groupByField;
        if (!preview || !preview.state.enabled || !relation || !ids.length) {
            return _super(groups);
        }
        return preview.guard(
            { model: relation, method: "unlink", ids, context: [this.context], label: _t("Delete") },
            () => _super(groups)
        );
    },
});

// The Actions menu of a form, and Delete on a kanban card, work on one record.
function previewRecord(record, method, label, run) {
    const preview = record.model.env.services.preview_mode;
    if (!preview || !preview.state.enabled || !record.resId) {
        return run();
    }
    return preview.guard(
        { model: record.resModel, method, ids: [record.resId], context: [record.context], label },
        run
    );
}

// PORT: Odoo 16 has one record class for forms and another for lists and kanbans.
const recordActions = {
    archive() {
        return previewRecord(this, "action_archive", _t("Archive"), this._super.bind(this));
    },
    unarchive() {
        return previewRecord(this, "action_unarchive", _t("Unarchive"), this._super.bind(this));
    },
    delete() {
        return previewRecord(this, "unlink", _t("Delete"), this._super.bind(this));
    },
    duplicate() {
        return previewRecord(this, "copy", _t("Duplicate"), this._super.bind(this));
    },
};
patch(FormRecord.prototype, "preview_mode.record", recordActions);
patch(RelationalRecord.prototype, "preview_mode.record", recordActions);

// Server actions of the Actions menu. Windows, reports and links run as usual.
patch(ActionMenus.prototype, "preview_mode.actions", {
    async executeAction(action) {
        const _super = this._super.bind(this);
        const preview = this.env.services.preview_mode;
        if (!preview?.state.enabled) {
            return _super(action);
        }
        const loaded = await this.actionService.loadAction(action.id, this.props.context);
        if (loaded?.type !== "ir.actions.server") {
            return _super(action);
        }
        // The same records and context as in core.
        const { context, domain, isDomainSelected, resModel } = this.props;
        const ids = isDomainSelected
            ? await this.orm.search(resModel, domain, { limit: session.active_ids_limit, context })
            : this.props.getActiveIds();
        const active = { active_id: ids[0], active_ids: ids, active_model: resModel };
        if (domain) {
            active.active_domain = domain;
        }
        const additionalContext = makeContext([context, active]);
        return preview.guardServerAction(loaded.id, additionalContext, action.name, (token) =>
            this.actionService.doAction(action.id, {
                additionalContext: token ? { ...additionalContext, preview_mode_token: token } : additionalContext,
                onClose: this.props.onActionExecuted,
            })
        );
    },
});
