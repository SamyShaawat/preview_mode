/** @odoo-module **/
import { makeContext } from "@web/core/context";
import { _t } from "@web/core/l10n/translation";
import { unique } from "@web/core/utils/arrays";
import { patch } from "@web/core/utils/patch";
import { DynamicGroupList } from "@web/model/relational_model/dynamic_group_list";
import { DynamicList } from "@web/model/relational_model/dynamic_list";
import { ListController } from "@web/views/list/list_controller";
import { Record as RelationalRecord } from "@web/model/relational_model/record";
import { FormController } from "@web/views/form/form_controller";
import { ActionMenus } from "@web/search/action_menus/action_menus";
import { session } from "@web/session";

// List-view mass actions (Archive, Unarchive, Delete) call the ORM directly, not a button, so they
// bypass the button wrapper in preview_service.js. Preview them on every selected record.
// PORT: _toggleArchive / _deleteRecords exist on Odoo 17 to 20 (16 has a different list model).
patch(DynamicList.prototype, {
    async _toggleArchive(isSelected, archive) {
        const preview = this.model.env.services.preview_mode;
        const resIds = preview?.state.enabled ? await this.getResIds(isSelected) : [];
        if (!resIds.length) {
            return super._toggleArchive(isSelected, archive);
        }
        return preview.guard(
            {
                model: this.resModel,
                method: archive ? "action_archive" : "action_unarchive",
                ids: resIds,
                context: [this.context],
                label: archive ? _t("Archive") : _t("Unarchive"),
            },
            () => super._toggleArchive(isSelected, archive)
        );
    },

    async _deleteRecords(records) {
        const preview = this.model.env.services.preview_mode;
        const resIds = preview?.state.enabled
            ? records.length
                ? records.map((r) => r.resId).filter(Boolean)
                : await this.getResIds(true)
            : [];
        if (!resIds.length) {
            return super._deleteRecords(records);
        }
        return preview.guard(
            { model: this.resModel, method: "unlink", ids: resIds, context: [this.context], label: _t("Delete") },
            () => super._deleteRecords(records)
        );
    },
});

// With Preview on, the popup is the confirmation: skip Odoo's own "Are you sure?" for Archive.
// Delete keeps Odoo's dialog (it is asked in a view hook, and a delete cannot be undone).
// PORT: Odoo 17 builds the sidebar items in the controller; Odoo 20 has toggleArchiveWithConfirmation on the list.
patch(ListController.prototype, {
    getStaticActionMenuItems() {
        const items = super.getStaticActionMenuItems(...arguments);
        if (items.archive) {
            const callback = items.archive.callback;
            items.archive.callback = () =>
                this.env.services.preview_mode?.state.enabled ? this.toggleArchiveState(true) : callback();
        }
        return items;
    },
});

patch(DynamicList.prototype, {
    // With Preview on, the popup is the confirmation: Odoo's "Are you sure?" for several records is skipped.
    async _duplicateRecords(records) {
        const preview = this.model.env.services.preview_mode;
        const resIds = preview?.state.enabled
            ? records.length
                ? unique(records.map((r) => r.resId).filter(Boolean))
                : await this.getResIds(true)
            : [];
        if (!resIds.length) {
            return super._duplicateRecords(records);
        }
        return preview.guard(
            { model: this.resModel, method: "copy_multi", ids: resIds, context: [this.context], label: _t("Duplicate") },
            async () => {
                // As in core. PORT: `copy` takes several records on 18 to 20.
                const copies = await this.model.orm.call(this.resModel, "copy_multi", [resIds], { context: this.context });
                if (resIds.length > copies.length) {
                    this.model.notification.add(_t("Some records could not be duplicated"));
                }
                return this.model.load();
            }
        );
    },
});

// Deleting a group (a kanban column) deletes the record it stands for, a stage for example.
patch(DynamicGroupList.prototype, {
    async _deleteGroups(groups) {
        const preview = this.model.env.services.preview_mode;
        const ids = groups.map((group) => group.value).filter((id) => typeof id === "number");
        const { relation } = this.groupByField;
        if (!preview?.state.enabled || !relation || !ids.length) {
            return super._deleteGroups(groups);
        }
        return preview.guard(
            { model: relation, method: "unlink", ids, context: [this.context], label: _t("Delete") },
            () => super._deleteGroups(groups)
        );
    },
});

// The Actions menu of a form, and Delete on a kanban card, work on one record.
function previewRecord(record, method, label, run) {
    const preview = record.model.env.services.preview_mode;
    if (!preview?.state.enabled || !record.resId) {
        return run();
    }
    return preview.guard(
        { model: record.resModel, method, ids: [record.resId], context: [record.context], label },
        run
    );
}

patch(RelationalRecord.prototype, {
    archive() {
        return previewRecord(this, "action_archive", _t("Archive"), () => super.archive());
    },
    unarchive() {
        return previewRecord(this, "action_unarchive", _t("Unarchive"), () => super.unarchive());
    },
    delete() {
        return previewRecord(this, "unlink", _t("Delete"), () => super.delete());
    },
    duplicate() {
        return previewRecord(this, "copy", _t("Duplicate"), () => super.duplicate());
    },
});

patch(FormController.prototype, {
    async duplicateRecord() {
        const { resId } = this.model.root;
        await super.duplicateRecord();
        if (this.model.root.resId === resId) {
            this.duplicateId = undefined; // the user went back: this record is not a fresh copy
        }
    },
});

// Server actions of the Actions menu. Windows, reports and links run as usual.
patch(ActionMenus.prototype, {
    async executeAction(action) {
        const preview = this.env.services.preview_mode;
        if (!preview?.state.enabled) {
            return super.executeAction(action);
        }
        const loaded = await this.actionService.loadAction(action.id, this.props.context);
        if (loaded?.type !== "ir.actions.server") {
            return super.executeAction(action);
        }
        // The same records and context as super.executeAction.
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
