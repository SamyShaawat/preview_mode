# Changelog

All notable changes to this module are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). This file is for the 20.0 branch.

## [Unreleased]

## [1.2.0] - 2026-12-22

Versions 1.1.x were pre-releases, so this one is 1.2.0.

### Added
- The popup now also opens for: Duplicate, Archive, Unarchive and Delete in a form's Actions menu, Duplicate in a list, server actions (in an Actions menu or on a button), and clicks in custom screens of other apps that call the server through Odoo's `orm` service.
- `_preview_mode_describe`: a module can say in its own words what a click does. `confirmClick`: a custom screen can preview a click with several steps as one. See the developer guide.

### Changed
- The popup is written for people who do not know Odoo's inside. It opens with one sentence ("Sales Order S00003 will move from Quotation to Sales Order."), then what changes on your record with the labels of your own form, other records with useful values, who will be told, and where to find it.
- Logs, chatter messages, followers and fields that are not on your form are now listed under a folded "Technical details". Before, some of them were not shown at all.
- A click that would fail says "This will not work: ..." and no longer lists changes that would never happen.
- Kinds of records are named in the user's language.
- "Where to find it" prefers the app the record belongs to, and finds menus such as Inventory › Operations › Transfers.

### Fixed
- On a button with an "Are you sure?" step (for example Cancel on a sales order), the popup now shows the button's label. Before, it showed the technical method name, such as `action_cancel`.
- The "Created" message now also links to records Odoo creates with higher rights, such as the invoice made from a sales order, when you may read them. Records you may not read stay out, and so do their names.
- The "Created" message no longer lists records that have no name of their own (for example `account.partial.reconcile,2`), and it shows the final name of a record instead of "Draft". Lines of a delivery or an order made by the same click are covered by that link.
- The links in the "Created" message stay on one line. Before, a name such as `WH/OUT/00016` could break in the middle.

## [1.0.0] - 2026-12-19

First release on the Odoo Apps Store. Version numbers restart at 1.0.0 here; the code is the same as pre-release 1.1.2. If you installed a pre-release, upgrade the module by hand once (`-u preview_mode`), because Odoo sees 1.0.0 as older.

## Pre-release 1.1.2 - 2026-12-19

### Fixed
- A button whose first step is a call to an outside service now opens the popup. Before, its call was blocked in the preview and the click then ran for real without asking.
- The popup no longer shows names and values of records or fields you may not read, when a button changes them with higher rights. The change is still counted, as "(no access)" or "(hidden)".
- A second click while a preview is loading no longer runs for real. On the same page it is ignored; from another tab the module asks first.
- Copied journal amounts use the currency's decimals and the user's number format, like the popup. They were always cut to two decimals.

## Pre-release 1.1.1 - 2026-12-19

### Changed
- The Odoo Apps Store thumbnail is now the animated demo instead of a still image. No change to the module itself.

## Pre-release 1.1.0 - 2026-12-19

### Changed
- Redesigned popup: records are grouped under Deleted, New and Changed with an icon, a colour and a count, and each group folds. Old and new values line up in columns, and an empty old value is shown as (empty).
- Yellow is now used only for warnings and incomplete previews. "Nothing has been saved yet" is a neutral notice.
- The journal table has totals and uses the user's number format and the currency's decimals.
- The switch shows "Preview mode" and a filled track when on, and a crossed-out eye when off.
- On phones the popup reflows: Where goes under the record, and Confirm has its own row.
- Confirm shows a spinner while the click runs, and is red when the click only deletes.
- The "Confirming will..." sentence is hidden when the click would fail.

### Fixed
- Copied text keeps its spaces (it read `Quotation->Sales Order` in production mode).

## Pre-release 1.0.1 - 2026-11-10

Everything since 1.0.0.

### Added
- Odoo Apps Store package: banner, screenshots, a new description page, Arabic, French and Spanish translations (`i18n/`), `scripts/build_store_zip.sh`, `scripts/check_store_ready.py` (also run in CI) and `docs/publishing-on-odoo-store.md`.

### Changed
- The module moved into the `preview_mode/` folder of the repository (Apps Store layout). Add the repository root, not the module folder, to `addons_path`.

### Fixed
- `preview_mode.enabled` set to `False` now hides the switch in the top bar (after a page reload), as well as stopping previews.
- Where no longer shows a wrong menu for deleted records: a deleted sales order is not placed under the customer list, and a deleted vendor bill is not placed under customer invoices.
- A click that creates several records with a unique name (for example two transfers from one sales order) no longer ends in "Preview unavailable": the first placeholder number is `(new)`, later ones are `(new 2)`, `(new 3)`.

## Pre-release 1.0.0 - 2026-11-10

First release.

### Added
- Switch in the top bar that turns previews on and off per user.
- Preview popup for any button that changes data, in any app: New, Changed and Deleted rows with old and new values, and a Where column with the menu path.
- Debit/Credit table when the click creates a journal entry.
- Primary button with the clicked button's label, Go back, and Copy (plain text).
- Notification with links to the records created by a real run.
- Previews for list view Archive, Unarchive and Delete, and for status bar stage clicks.
- Queued emails are listed as not sent; amounts, numbers and dates are shown as the form shows them.
- "Preview unavailable" dialog with Run without preview, and an estimate note in the popup.
- Extension point `preview.mode.section` for third-party tables in the popup.
- System parameters `preview_mode.enabled`, `preview_mode.timeout` and `preview_mode.max_records`.
- One running preview per user at a time.
- Store page with screenshots, CI workflow, browser tour tests, OCA-style lint configuration, DCO section.

### Changed
- The preview summary uses real singular and plural wording.
- Relicensed from OPL-1 to LGPL-3.
- The toggle is visible on the white Enterprise top bar; the Where column keeps whole words on narrow screens.
- Queued email addresses are shown only when the user may read them.

### Safety
- Buttons that change the registry or configuration (module install and upgrade, Settings, models, fields, views) are never previewed.
- Raw SQL writes are detected and the preview is marked incomplete.
- Outgoing calls through `urllib` and `http.client` are blocked as well as `requests`.
- The preview request carries the user context; delayed writes (recomputed fields) are recorded.
- Unknown and abstract models are refused with one uniform error; the preview timeout is clamped to 1 to 120 seconds.
