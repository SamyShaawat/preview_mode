# Preview Mode: user guide

Preview Mode shows what a button would do before it does it. Nothing is saved until you press the confirm button in the popup.

## Turn it on

The eye switch is in the top bar, on every page. Click it to turn previews on, click it again to turn them off. Odoo remembers the choice for your user.

| Off | On |
|---|---|
| ![Switch off](../preview_mode/static/description/toggle-off.png) | ![Switch on](../preview_mode/static/description/toggle-on.png) |

## Preview a click

Open a quotation with the switch on and click **Confirm**. Instead of confirming, Odoo opens this popup:

![Preview popup for Confirm](../preview_mode/static/description/main_screenshot.png)

From top to bottom:

- "Nothing has been saved yet."
- A red box means the click would not work, with the reason. A yellow box means part of it could not be previewed.
- One sentence says what will happen: "Sales Order S00003 will move from Quotation to Sales Order."
- **What changes**: the fields of your record that you can see on its form, with the old value struck through, then the new one.
- Other records, grouped under **Deleted** (red), **New** (green) and **Changed** (blue), each with a few useful values and the menu where you find it. Click a heading, or press Enter on it, to fold the group.
- If the click makes a journal entry, a Debit/Credit table with totals. Apps can add their own tables here (see the developer guide).
- **Who will be told**: the emails and activities, and who they are for. Emails are not sent during the preview.
- **Where to find it**: the menu path of the record, for example `Sales › Orders › Quotations`.
- **Technical details**, folded, with a number: logs, chatter messages, followers and fields that are not on your form. You can ignore them, but nothing is left out.
- In small text at the bottom, a note that this is an estimate.

If a click changes only technical things, the popup says "Nothing you see on this record will change."

The footer has three buttons:

- The primary button has the same label as the button you clicked. It runs the click for real. It is red when the click only deletes.
- **Go back** closes the popup and changes nothing.
- **Copy** puts the preview on your clipboard as plain text.

After a real run, a notification lists the records that were created, each as a link.

Creating an invoice from an order looks the same, with the new invoice and its lines in the list:

![Preview popup for Create Invoice](../preview_mode/static/description/popup-create.png)

## Which clicks open a popup

Only clicks that change data. Smart buttons, report printing and buttons that only open a wizard run as usual. Wizard buttons that change data (for example Create Draft in the Create Invoice wizard) do open a popup.

| Click | Popup |
|---|---|
| Buttons such as Confirm, Validate, Post | Yes |
| Form Actions menu: Duplicate, Archive, Unarchive, Delete | Yes, after Odoo's own "Are you sure?" where it asks |
| List view: Duplicate, Archive, Unarchive, Delete on the selected rows | Yes, after Odoo's own "Are you sure?" where it asks |
| Server actions, in an Actions menu or on a button | Yes |
| Status bar stage click | Yes |
| A button in a custom screen of another app | Yes, for its first step that changes data (see below) |
| The form's Save button | No, you see what you typed |
| Kanban drag and drop, public website pages | No, they run as usual |
| Installing or upgrading apps, saving Settings, editing models, fields and views | No, they run as usual |

If you edited the form before clicking, Odoo saves your edits first, as it always does. The popup only covers what the button does.

### Custom screens

Some apps have screens of their own, where one button can do several steps. The popup shows the first step that changes data and says "This button may do more after this step. Only this step can be shown." After you confirm, the other steps run without another popup. If you press **Go back**, nothing is saved; the screen may show "Cancelled. Nothing was saved." and you can keep using it.

A button of such a screen opens no popup when it first waits for a timer or reads a file, or when it calls the server in its own way instead of Odoo's `orm` service.

## If the click would fail

The popup says `This will not work: <reason>` in a red box, for example when a period is locked, and lists nothing else. The button still works, because the real run is what decides.

## Troubleshooting

**"Preview unavailable" dialog.** The preview request itself failed (network error or a server error). Nothing is known about what the click does. **Run without preview** performs the click as Odoo would without Preview Mode; **Go back** cancels. If it keeps happening, ask your administrator to check the server log.

**"Part of this click could not be previewed."** The click did something a preview cannot reproduce: it opened a separate database connection, cancelled its own work halfway, changed the database directly, or called an outside service. The listed changes are real, but there may be more when you confirm. Technical details names what could not be shown.

**"The preview timed out after N seconds".** The click spent too long in database statements. Confirming may still work. An administrator can raise `preview_mode.timeout` (1 to 120 seconds, default 10).

**The estimate note.** Numbers shown as `(new)`, the time and changes made by other people can differ when you confirm. The preview is a close estimate, not a promise.

**"Another preview is still running."** You can run one preview at a time, for example when a slow one is open in another tab. **Run without preview** performs the click as Odoo would without Preview Mode; **Go back** cancels. A second click on the same page while its preview loads is ignored.

**"(no access)" or "(hidden)".** The button also changes something you are not allowed to read. The popup counts the change, but shows no name or value.

**"Too many records to preview" or "Preview Mode is switched off by your administrator."** An administrator set `preview_mode.max_records`, or turned Preview Mode off with `preview_mode.enabled` (the switch is then hidden after a page reload). The click ran normally.

**It feels slow.** The click runs once as a preview and once for real, so heavy buttons take about twice as long. Turn the switch off for bulk work.
