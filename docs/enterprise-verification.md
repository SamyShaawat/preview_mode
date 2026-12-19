# Enterprise verification (`web_enterprise`)

Preview Mode depends only on `base` and `web`. This page records what was checked with Odoo Enterprise installed.

## Results

| Version | Enterprise source locally | Result | Notes |
|---|---|---|---|
| 17.0 | Yes (`odoo-17.0/enterprise`) | PASS | See the 17.0 details. |
| 18.0 | Yes (`odoo-18.0/enterprise`) | PASS | Observed on a fresh database with `web_enterprise` installed. |
| 19.0 | Yes (`odoo-19.0/enterprise`) | PASS | See the 19.0 details. |

### 19.0 + `web_enterprise`, observed in Chrome (own port, clone of `pm19e`)

| Check | Result |
|---|---|
| Toggle visible in the top bar (systray) | PASS (dark and light colour scheme) |
| Click turns it on, `aria-checked` becomes `true` | PASS |
| Reload keeps the state (stored per user) | PASS |
| Popup opens on a data-changing button (Scheduled Action > Run Manually), title, warning banner, footer `Run Manually` / `Go back` | PASS |
| Popup not clipped (dialog height equals window height, body not cut) | PASS |
| Console errors after load | PASS (none; the console was only tracked after the page had loaded, so load-time errors were not captured) |
| Toggle OFF state on the white Enterprise top bar (light scheme) | FAIL before the fix: white knob on a white-ish track, only the eye was visible. |
| Same, with `currentColor` colours (this PR) | PASS: grey track and dark knob visible, checked by injecting the new CSS into the page. |

Cause: `web_enterprise` sets `$o-navbar-background: $o-white` in the light scheme, while the toggle used fixed white colours made for a dark bar. The same fixed colours were in the 20.0 file. The fix in `static/src/preview.scss` uses `currentColor`, which follows the top bar text colour. The ON state (purple track, white knob) is unchanged. Every version branch carries the fix. The redesign of 2026-12-19 later replaced the purple track with a filled one in the same `currentColor`.

### 18.0 + `web_enterprise`, observed in Chrome (own port, fresh database with sale, account, stock, crm)

| Check | Result |
|---|---|
| Toggle visible in the Enterprise top bar, click turns it on (`aria-checked` true), state kept after reload | PASS |
| Popup on Sales Order Confirm, on invoice Post (journal table) and on list Archive | PASS |
| Popup not clipped on a 1300 px and on a 400 px wide window, long partner name wraps | PASS |
| Console errors after load and after the clicks | PASS (none) |

## Checklist

Run on a DB with Enterprise installed and Preview Mode installed. Use `?debug=1` only to reach Scheduled Actions.

1. Log in as admin. In the top bar, find the eye with the small switch. Expected: visible in the top right, next to the user menu.
2. Settings > Users & Companies > Users > your user > Preferences: set Colour scheme to Light, reload. Expected: the OFF switch shows a grey track with a dark knob (not invisible).
3. Same with Colour scheme Dark. Expected: light knob visible.
4. Click the switch. Expected: filled track with the knob on the other side, an open eye and the label "Preview mode" (label on wide screens only), tooltip stays. Reload the page. Expected: still on.
5. Settings > Technical > Scheduled Actions > open any action > Run Manually (button). Expected: popup `Preview: Run Manually`, neutral "This is a preview" notice (yellow only for warnings), buttons `Run Manually` and `Go back`, nothing clipped, long text wraps.
6. Resize the window to phone width. Expected: popup fits, footer buttons visible, body scrolls.
7. Open the browser console. Expected: no red errors while doing steps 1 to 6.
8. Switch the language to Arabic. Expected: the knob slides from the right side and the popup mirrors.
9. Click `Go back`. Expected: nothing changed. Turn the switch off again.
10. Write PASS/FAIL per step in the table above and commit it.
