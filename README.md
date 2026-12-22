<img src="preview_mode/static/description/icon.png" alt="Preview Mode icon" width="64" align="right">

# Preview Mode

[![tests](https://github.com/SamyShaawat/preview_mode/actions/workflows/tests.yml/badge.svg?branch=17.0)](https://github.com/SamyShaawat/preview_mode/actions/workflows/tests.yml)
![License: LGPL-3](https://img.shields.io/badge/license-LGPL--3-blue.svg) ![Odoo 17.0](https://img.shields.io/badge/odoo-17.0-875a7b.svg) [![Support](https://img.shields.io/badge/support-discussions-blue.svg)](SUPPORT.md) [![Security](https://img.shields.io/badge/security-policy-green.svg)](SECURITY.md) [![Contributing](https://img.shields.io/badge/contributing-guide-lightgrey.svg)](CONTRIBUTING.md)

Preview Mode shows what a button click would create, change or delete, and where, before you commit to it. With the switch in the top bar on, a button that changes data opens a popup instead of acting; nothing is saved until you run it from the popup.

It works on every such button in every app, for every internal user. There is no per-app or per-user setup.

![Turn on the switch, click a button, read the preview, run it, open the new record; then a delivery, a cancelled order, a payment, an invoice and an error, the same on Enterprise, and Arabic](docs/images/demo.gif)

## Screenshots

| Confirm a quotation | Create an invoice |
|---|---|
| ![Preview of confirming a quotation](preview_mode/static/description/main_screenshot.png) | ![Preview of creating an invoice from an order](preview_mode/static/description/popup-create.png) |
| **Post an invoice, with the journal entry** | **Archive contacts from a list** |
| ![Debit and credit table with totals](preview_mode/static/description/popup-journal.png) | ![Preview of archiving two contacts](preview_mode/static/description/popup-archive.png) |
| **A click that would fail** | **The message after a real run** |
| ![This will not work, with the reason](preview_mode/static/description/popup-fails.png) | ![Green message linking to the new invoice](preview_mode/static/description/toast-created.png) |
| **Arabic, right to left** | |
| ![The popup in Arabic](preview_mode/static/description/popup-arabic.png) | |

<details>
<summary>On a phone</summary>
<img src="docs/images/popup-mobile.png" alt="The popup on a phone screen" width="300">
</details>

## Install

The repository holds one module, the folder `preview_mode/`. Clone the branch for your Odoo version, add the clone (the repository root, not the module folder) to `addons_path`, update the apps list and install **Preview Mode**. It depends only on `base` and `web`.

| Odoo | Branch | Status |
|---|---|---|
| 20.0 | `20.0` (reference) | Released |
| 19.0 | `19.0` | Released |
| 18.0 | `18.0` | Released |
| 17.0 | `17.0` (this branch) | Released |
| 16.0 | `16.0` | Released |

```bash
git clone --branch 17.0 https://github.com/SamyShaawat/preview_mode.git /path/to/extra-addons/preview_mode
# odoo.conf: addons_path = ...,/path/to/extra-addons/preview_mode
```

On Odoo.sh, add the repository as a git submodule. Odoo.sh treats the folder that holds a submodule as an addons folder ([Odoo.sh FAQ](https://www.odoo.sh/faq): "the folder holding the submodule will be detected as an addons folder to include in the addons path"), so the `preview_mode/` module inside it is found.

Without git, download `preview_mode-<version>.zip` from the [Releases](https://github.com/SamyShaawat/preview_mode/releases) page and unzip it into an addons folder. It holds a single `preview_mode/` folder.

## Use

1. Click the eye switch in the top bar. It stays on until you click it again, and Odoo remembers it per user.
2. Click a button that changes data, for example Confirm on a quotation or Post on an invoice.
3. A popup titled `Preview: <button name>` opens. One sentence says what will happen, for example "Sales Order S00003 will move from Quotation to Sales Order." Below it: what changes on your record (old value struck through, then the new one), other records it creates, changes or deletes, a Debit/Credit table if it makes a journal entry, who will be told (emails and activities), and where to find the record, for example `Sales › Orders › Quotations`. Background changes are folded under **Technical details**, with their number.
4. Press the primary button (it has the same label as the button you clicked) to run it for real, or **Go back** to leave everything untouched. **Copy** puts the preview on the clipboard as text.
5. After a real run, a notification links to the records that were created.

Buttons that change nothing (smart buttons, report printing, buttons that only open a wizard) run normally without a popup. If the click would fail, the popup says `This will not work: <message>`; the button stays available because the real run decides.

More detail, with screenshots, is in the [user guide](docs/user-guide.md).

## What is covered

| Click | Previewed |
|---|---|
| Buttons that call a model method (Confirm, Validate, Post, wizard buttons) | Yes |
| Form Actions menu: Duplicate, Archive, Unarchive, Delete | Yes (after Odoo's own "Are you sure?" where it asks) |
| List: Duplicate, Archive, Unarchive, Delete on the selected records | Yes (after Odoo's own "Are you sure?" where it asks) |
| Server actions, in an Actions menu or on a button | Yes |
| Status bar stage click | Yes, as the write of the stage field at click time |
| A click in a custom screen that calls the server through the `orm` service | Yes, its first step that changes data; the popup says that more may follow |
| The form's Save button | No: you see what you typed |
| Kanban drag and drop, public website pages | No |
| Buttons on module install/upgrade, Settings, `ir.model`, `ir.model.fields`, `ir.ui.view` | No, they run as usual: a savepoint cannot undo registry changes |
| Reports and printing, imports, scheduled actions, automations | No |

Nothing that was recorded is dropped: logs, chatter messages, followers and fields that are not on your form are listed under Technical details. When the module is not sure, it shows the change in the main part.

## Languages

Arabic (right-to-left), French and Spanish translations are in `preview_mode/i18n/`. The template is `preview_mode/i18n/preview_mode.pot`.

## Settings

All optional. An administrator sets them in Settings > Technical > System Parameters.

| Key | Default | Effect |
|---|---|---|
| `preview_mode.enabled` | on | Set to `False` to hide the switch and stop previews for everyone. Reload the page after changing it. A click then runs as in stock Odoo; if the page was opened before the change, it says "Preview Mode is switched off by your administrator." |
| `preview_mode.timeout` | 10 | Seconds a preview may spend in database statements (clamped to 1-120). Past that the popup says it timed out. |
| `preview_mode.max_records` | 0 | Skip the preview when a click acts on more records than this. 0 means no limit. |

## How it works

1. The browser asks `POST /preview_mode/run` before the click.
2. The server runs the clicked method with the user's own rights inside a database savepoint.
3. A recorder on `create`, `write`, `unlink` and `_write` (Odoo 17 flushes delayed writes through `_write`) collects the changes. `flush_all()` runs before the end so delayed writes (recomputed totals, states) are seen.
4. The savepoint is rolled back, always.
5. Raw SQL writes are caught by comparing PostgreSQL's per-transaction row counters before and after.
6. The client shows the popup. On Confirm the real click runs, and the ids it creates are stored for the notification.

## Safety guards during a preview

- `commit` is a no-op on the preview's cursor, and `rollback` marks the preview incomplete.
- Sequences return `(new)`, so no real number is used.
- Emails are recorded, not sent. Queued `mail.mail` rows are listed too.
- Outgoing calls through `requests`, `urllib` and `http.client` are blocked and reported.
- Opening any other database connection (cron, bus) marks the preview incomplete. Post-commit callbacks are dropped.
- One preview per user at a time (advisory lock). For a second one the module asks before it runs the click without a preview.

## What it cannot promise

A preview is an estimate. Sequence numbers, random values, the time and other users' changes can differ at the real run. It can miss plain sockets, files written to the filestore, work in threads, and Python loops that never touch the database (the timeout only bounds SQL statements). A raw `UPDATE` on a table the ORM also wrote in the same click is not detected. When the module sees something it cannot cover, the popup says "Part of this click could not be previewed" instead of an all-clear.

The click runs twice, so a heavy button takes about twice as long.

## Extending the popup

Another module can say in its own words what a click does (`_preview_mode_describe`), add a table to the popup (`preview.mode.section._preview_sections`), or preview a click with several steps as one (`confirmClick`). See the [developer guide](docs/developer-guide.md#extension-points) for working examples.

## Compatibility

Odoo 17.0, Community and Enterprise. It was checked with Enterprise 17.0 (see [docs/enterprise-verification.md](docs/enterprise-verification.md)). On 17.0 a raw `UPDATE` on `res_partner` is not reported (Accounting raises the customer and supplier rank that way). The screenshots in `preview_mode/static/description` were taken on 20.0.

## Documentation

- [Publishing on the Odoo Apps Store](docs/publishing-on-odoo-store.md)
- [User guide](docs/user-guide.md)
- [Developer guide](docs/developer-guide.md)
- [Changelog](CHANGELOG.md)

## Contributing

Every change is a pull request against the version branch. Outside contributions need a DCO sign-off. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Support, security, contributing

- Questions and bugs: [SUPPORT.md](SUPPORT.md)
- Reporting a vulnerability: [SECURITY.md](SECURITY.md)
- Pull requests and branches: [CONTRIBUTING.md](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md)

## License

LGPL-3, see [LICENSE](LICENSE). Author: Samy Mostafa Shaawat.
