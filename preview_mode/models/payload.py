"""Run a button inside safe_run and describe what it would do."""
import json

from odoo import _
from odoo.exceptions import AccessError, UserError
from odoo.tools import json_default

try:  # PORT: Odoo 17 to 20
    from odoo.service.model import call_kw
except ImportError:  # Odoo 16
    from odoo.api import call_kw

from .describe import MAX_NEW_WITH_VALUES, Describer, noun
from .guards import PreviewBlocked, PreviewIncomplete, safe_run
from .rawwrites import snapshot, unexplained
from .recorder import HIDDEN
from .where import candidates, find_path, kind_name

MAX_ROWS = 200
# System parameters (all optional): preview_mode.enabled (kill switch, default on),
# preview_mode.timeout (seconds, default 10), preview_mode.max_records (0 = no limit).
DEFAULT_TIMEOUT = 10
MIN_TIMEOUT, MAX_TIMEOUT = 1, 120  # the parameter is clamped to this range (seconds)
# Buttons on these models change the in-memory registry, caches or installed modules, which a
# savepoint rollback cannot undo. They are never run as a preview: the real click runs as usual.
UNSAFE_MODELS = ('ir.module.module', 'res.config.settings', 'ir.model', 'ir.model.fields', 'ir.ui.view')
UNSAFE_PREFIXES = ('base.module.', 'base.language.')


def _timeout(env):
    # PORT: Odoo 20 has get_float; on 16 to 19 read get_param and convert (bad text counts as unset).
    try:
        seconds = float(env['ir.config_parameter'].sudo().get_param('preview_mode.timeout') or 0)
    except ValueError:
        seconds = 0
    seconds = seconds or DEFAULT_TIMEOUT
    return max(MIN_TIMEOUT, min(MAX_TIMEOUT, seconds))


def _int_param(params, key):
    # PORT: Odoo 20 has get_int; on 16 to 19 read get_param and convert (bad text counts as 0).
    try:
        return int(params.get_param(key) or 0)
    except ValueError:
        return 0


def _merge(changes):
    """One row per record: many writes to the same record become one row.

    A record created in the run stays 'new' (later writes are part of its creation);
    a field written twice keeps its first old value and last new value; unchanged fields drop out.
    """
    by_record = {}
    for c in changes:
        row = by_record.setdefault((c.model, c.res_id), {
            'kind': c.kind, 'model': c.model, 'res_id': c.res_id, 'what': c.display_name, 'values': {}, 'hidden': False})
        if c.kind == 'deleted' or row['kind'] == 'changed':
            row['kind'] = c.kind
        if c.display_name and c.display_name.lower() != 'false':
            row['what'] = c.display_name
        # By technical name: two fields of a record can have the same label.
        for name, (label, old, new) in zip(c.names or [f[0] for f in c.fields], c.fields):
            first_old = row['values'].get(name, (label, old, new))[1]
            row['values'][name] = (label, first_old, new)
    for row in by_record.values():
        row['values'] = {k: v for k, v in row['values'].items() if v[1] != v[2] or v[1] == HIDDEN}
        if row['kind'] == 'new':
            row['values'] = {}  # a new record is listed once, not field by field
        _label_fields(row)
    return [r for r in by_record.values() if r['kind'] != 'changed' or r['values']]


def _label_fields(row):
    """`fields` is what preview.mode.section extensions read: {label: (old, new)}."""
    row['fields'] = {label: (old, new) for label, old, new in row['values'].values()}


def _hide_unreadable(env, recorder, merged, timed_out):
    """Blank what the user may not read: the click can write through sudo, the popup must not show more.

    Must run inside the savepoint, while the records still exist. After a timeout the transaction cannot
    be queried, so access is unknown: rows then only say what kind of record they are.
    """
    cr, uid, context = env.cr, env.uid, env.context  # noqa: F841 - read by _() to pick the language
    ids = {}
    for row in merged:
        if row['kind'] != 'deleted':
            ids.setdefault(row['model'], []).append(row['res_id'])
    readable = {(model, i) for model in ids for i in recorder.readable_ids(env[model].browse(ids[model]))}
    for row in merged:
        key = (row['model'], row['res_id'])
        if key in recorder.unreadable or row['kind'] != 'deleted' and key not in readable:
            description = noun(env, row['model'])
            row['what'] = description if timed_out else _('%s (no access)', description)
            row['values'], row['hidden'] = {}, True
            _label_fields(row)
        else:
            row['fields'] = {label: tuple(_('(hidden)') if v == HIDDEN else v for v in values)
                             for label, values in row['fields'].items()}


def _journal(env, recorder):
    """Debit/credit lines of the journal entries the click creates or posts (only with Accounting).

    Must run inside the savepoint, while the lines still exist.
    """
    if 'account.move' not in env:
        return []
    changes = recorder.changes
    ids = {c.res_id for c in changes if c.model == 'account.move' and c.kind != 'deleted'}
    result = []
    moves = env['account.move'].browse(ids).exists()
    # PORT: Odoo 20 limits line_ids to what the user may read. Before that, what the click loaded through
    # sudo is in the cache, which is read without a check.
    for move in moves.browse(sorted(recorder.readable_ids(moves))):
        if len(recorder.readable_ids(move.line_ids)) < len(move.line_ids):
            continue  # part of an entry would not balance
        if move.state != 'posted' and not any(c.kind == 'new' and c.res_id == move.id for c in changes):
            continue
        lines = [{'account': line.account_id.display_name or '', 'debit': line.debit, 'credit': line.credit}
                 for line in move.line_ids if line.debit or line.credit]
        if lines:
            result.append({
                'move': move.name or move.display_name,
                'lines': lines,
                'balanced': round(sum(line['debit'] for line in lines) - sum(line['credit'] for line in lines), 6) == 0,
            })
    return result


def _sections(env, model, method, res_ids, merged):
    """Extra tables from other modules (preview.mode.section); a broken extension is skipped."""
    result = []
    for section in env['preview.mode.section']._preview_sections(model, method, list(res_ids), merged):
        columns = [str(c) for c in section.get('columns', [])]
        rows = [[str(c) for c in row] for row in section.get('rows', [])]
        if rows:
            result.append({'title': str(section.get('title', '')), 'columns': columns, 'rows': rows})
    return result


def switched_on(env):
    """The administrator's kill switch: system parameter preview_mode.enabled, on unless set to false."""
    # PORT: Odoo 20 has get_bool; on 16 to 19 read get_param and compare with 'False'.
    value = env['ir.config_parameter'].sudo().get_param('preview_mode.enabled', 'True')
    return str(value).strip().lower() not in ('false', '0', '')


# First key of the per-user advisory lock (second key is the user id).
LOCK_NAMESPACE = 0x70726576


def _skip_notice(env, model, res_ids):
    """Why this click is not previewed (shown to the user), or '' to preview it."""
    # PORT: Odoo 20 has get_str/get_int/get_float; on 16 to 19 use get_param.
    params = env['ir.config_parameter'].sudo()
    if not switched_on(env):
        return _('Preview Mode is switched off by your administrator.')
    limit = _int_param(params, 'preview_mode.max_records')
    if limit and len(res_ids) > limit:
        return _('Too many records to preview (%(count)s, limit %(limit)s).', count=len(res_ids), limit=limit)
    return ''


def _flag_raw_writes(env, recorder, before):
    """Mark the preview incomplete when the click wrote to the database behind the ORM."""
    cr, uid, context = env.cr, env.uid, env.context  # noqa: F841 - read by _() to pick the language
    try:
        tables = unexplained(env, before, recorder.changes)
    except Exception:  # noqa: BLE001 - the safety check must not break the preview
        recorder.incomplete = True
        recorder.warnings.append(_('Could not check whether this click changes anything else.'))
        return
    if tables:
        recorder.incomplete = True
        recorder.warnings.append(_('This click also changes data that the preview cannot show.'))
        recorder.details += tables


def _nothing(**extra):
    """The answer for a click that runs without a popup."""
    return {'show': False, 'changes': [], 'emails': [], 'warnings': [], 'incomplete': False,
            'summary': '', 'journal': [], 'sections': [], **extra}


def _unsafe(env, model, res_ids):
    """True when a rollback could not undo the click (see UNSAFE_MODELS)."""
    models_ = {model}
    if model == 'ir.actions.server':
        # A server action can run on such a model ("Activate Modules" on a list of apps).
        # sudo: only the model's name is read; the run itself checks the user's rights.
        actions = env[model].sudo().browse(res_ids).exists()
        models_ |= set(actions.mapped('model_id.model')) | {env.context.get('active_model') or ''}
    return any(name in UNSAFE_MODELS or name.startswith(UNSAFE_PREFIXES) for name in models_)


def _first_ids(env, model, method, args):
    """The records of a direct call, whose arguments are those of ``orm.call``."""
    if getattr(getattr(type(env[model]), method, None), '_api_model', False) or not args:
        return []
    ids = args[0] if isinstance(args[0], (list, tuple)) else [args[0]]
    return [i for i in ids if isinstance(i, int) and not isinstance(i, bool)]


def _quiet_texts(env, recorder):
    """Attachments, messages and followers: only counted, so only said in the technical part."""
    cr, uid, context = env.cr, env.uid, env.context  # noqa: F841 - read by _() to pick the language
    texts = {'new': _('%(what)s: %(count)s new'), 'changed': _('%(what)s: %(count)s changed'),
             'deleted': _('%(what)s: %(count)s deleted')}
    return [texts[kind] % {'what': noun(env, model), 'count': count} for (kind, model), count in recorder.quiet.items()]


def _clean(env, recorder, before):
    """True when the call changed nothing at all, so its result is good and it need not run again."""
    return not (recorder.changes or recorder.quiet or recorder.emails or recorder.incomplete
                or recorder.sequence_draws or env.cr.precommit._funcs or env.cr.postcommit._funcs
                or snapshot(env) != before)


def build_preview(env, model, method, res_ids, args, kwargs, label, direct=False, view_id=None):
    """Same contract as call_button (args after the ids); no allow-list: any model, any method.

    With ``direct`` the call comes from a custom screen: ``args`` are those of ``orm.call``, and a call
    that changed nothing returns its result (``done``), so that reading never runs twice.
    """
    cr, uid, context = env.cr, env.uid, env.context  # noqa: F841 - read by _() to pick the language
    if model not in env or env[model]._abstract:
        # One error for unknown and abstract models, so the response cannot be used to list models.
        raise AccessError(_('Invalid model.'))
    if direct:
        res_ids = _first_ids(env, model, method, args)
    notice = _skip_notice(env, model, res_ids)
    if notice:
        return _nothing(notice=notice)
    if method.startswith('_') or method == 'init':
        # Same rule as RPC: never run a private method (call_kw adds @api.private on 20).
        raise AccessError(_('Private methods cannot be previewed.'))
    # The context the click runs in: where the user was, for a wizard or a server action.
    env = env(context={**env.context, **(kwargs.get('context') or {})})
    if _unsafe(env, model, res_ids):
        return _nothing()
    # One preview at a time per user (CWE-770). The lock lasts until the request's
    # transaction ends.
    env.cr.execute('SELECT pg_try_advisory_xact_lock(%s, %s)', (LOCK_NAMESPACE, env.uid))
    if not env.cr.fetchone()[0]:
        # `busy`: the client asks before it runs the click, it never runs it silently.
        return _nothing(busy=True)
    warnings = []
    seconds = _timeout(env)
    timed_out = failed = False
    result = None
    # Translated before the run: after a cancelled query the transaction is unusable until rollback.
    timeout_text = _('The preview timed out after %s seconds. Confirming may still work.', seconds)
    with safe_run(env) as recorder:
        names = _names_before(env, recorder, model, res_ids)
        # SET LOCAL ends with the savepoint's rollback, so the normal timeout is back afterwards.
        env.cr.execute('SET LOCAL statement_timeout = %s', [int(seconds * 1000)])
        try:
            before = snapshot(env)
            # call_kw refuses private methods exactly like a real RPC would.
            result = call_kw(env[model], method, list(args) if direct else [list(res_ids), *args], kwargs)
            # Delayed writes (recomputed totals, states) only reach the recorder when flushed, and the
            # savepoint rollback drops them unflushed.
            env.flush_all()
            if direct and _clean(env, recorder, before):
                # Serialized here, like the normal route would, in case a value still reads the database.
                return _nothing(done=True, result=json.loads(json.dumps(result, default=json_default)))
            _flag_raw_writes(env, recorder, before)
        except UserError as e:  # also AccessError, ValidationError
            failed = True
            if not recorder.committed:
                recorder.forget()
            warnings.append({'text': _('This will not work: %s', e.args[0] if e.args else e), 'blocking': True})
        except (PreviewBlocked, PreviewIncomplete):
            failed = True  # already recorded as incomplete by the guard
        except Exception as e:  # noqa: BLE001
            if getattr(e, 'pgcode', None) != '57014':  # query_canceled: the statement timeout hit
                raise
            timed_out = True
            recorder.incomplete = True
            recorder.warnings.append(timeout_text)
        try:
            journal = [] if timed_out else _journal(env, recorder)
        except Exception:  # noqa: BLE001 - the extra view must never break the preview
            journal = []
        merged = _merge(recorder.changes)
        _hide_unreadable(env, recorder, merged, timed_out)
        # Needs the records, so it runs before the rollback; menus are looked up once per model.
        menus = {}

        def cands(name):
            if name not in menus:
                menus[name] = candidates(env, name)
            return menus[name]

        def path(row):
            return find_path(env, row['model'], row['res_id'], cands(row['model']),
                             recorder.deleted_values.get((row['model'], row['res_id'])))

        opens, said, told, where, headline = '', {}, [], '', ''
        if timed_out:
            # The transaction cannot be queried any more: nothing can be looked up, so nothing is folded away.
            for row in merged:
                row.update(technical=False, clicked=False, shown={}, path='', extra=[])
            plain = None
        else:
            plain = Describer(env, recorder, merged, model, res_ids, view_id, names)
            reachable = {}

            def has_menu(name):
                if name not in reachable:
                    reachable[name] = bool(find_path(env, name, cands=cands(name)))
                return reachable[name]

            plain.classify(has_menu)
            for i, row in enumerate(merged[:MAX_ROWS]):
                row['path'] = path(row) or ''
                row['extra'] = (plain.new_values(row) if row['kind'] == 'new' and not row['hidden']
                                and not row['technical'] and i < MAX_NEW_WITH_VALUES else [])
            opens = plain.opens(result)
            said = {} if failed else plain.from_module(model, method, res_ids)
            told = plain.told()
            headline = said.get('summary') or plain.headline(method, opens)
            clicked = next((r for r in plain.main if r['clicked']), None)
            where = clicked and clicked.get('path') or next((r['path'] for r in plain.main[:MAX_ROWS] if r.get('path')), '')
        try:
            sections = [] if timed_out else _sections(env, model, method, res_ids, merged)
        except Exception:  # noqa: BLE001 - a third-party section must never break the preview
            sections = []
        rows = [_row(env, row, plain) for row in merged[:MAX_ROWS]]
        quiet = _quiet_texts(env, recorder)
    # The savepoint is rolled back here; the rows already hold plain text.
    warnings += [{'text': text, 'blocking': False} for text in dict.fromkeys(recorder.warnings)]
    if len(merged) > MAX_ROWS:
        rows.append({'kind': 'more', 'what': _('and %s more', len(merged) - MAX_ROWS), 'where': '', 'fields': [],
                     'technical': all(row['technical'] for row in merged[MAX_ROWS:])})
    main = any(not row['technical'] for row in merged)
    emails = recorder.emails + said.get('emails', [])
    notes = said.get('notes', [])
    nothing_seen = _('Nothing you see on this record will change.')
    if opens and opens != headline and not said.get('summary'):
        notes = [*notes, opens]
    if merged and not main and not timed_out and headline != nothing_seen and not emails:
        notes = [*notes, nothing_seen]
    # A blocking error is shown once, as a warning. An unfinished preview must not say that nothing happens.
    if any(w['blocking'] for w in warnings) or recorder.incomplete and not main and not said.get('summary'):
        headline, notes = '', said.get('notes', [])
    # Attachments and messages are data too; followers and tracking values come along with other changes.
    files = any(name in ('ir.attachment', 'mail.message') for _kind, name in recorder.quiet)
    return {
        # The client decides on `show`, never on `changes == []`.
        'show': bool(rows or warnings or recorder.incomplete or emails or sections or files or direct and recorder.quiet),
        'changes': rows,
        'emails': emails,
        'told': told,
        'warnings': warnings,
        'incomplete': recorder.incomplete,
        'summary': headline,
        'notes': notes,
        'where': where,
        'quiet': quiet,
        'details': sorted(set(recorder.details)),
        'journal': journal,
        'sections': sections,
    }


def _names_before(env, recorder, model, res_ids):
    """The name of the clicked record before the click: the one the user has on the screen."""
    if model == 'ir.actions.server' or env[model]._transient:
        model, res_ids = env.context.get('active_model'), env.context.get('active_ids') or [env.context.get('active_id')]
    if model not in env or not isinstance(res_ids, (list, tuple)) or len(res_ids) != 1 or not isinstance(res_ids[0], int):
        return {}
    try:
        with env.cr.savepoint(flush=False):
            record = env[model].browse(res_ids).exists()
            if record and record.id in recorder.readable_ids(record):
                return {(model, record.id): record.display_name}
    except Exception:  # noqa: BLE001 - the name after the click is used instead
        pass
    return {}


def _row(env, row, plain):
    model, what = row['model'], row['what']
    label = plain.label if plain else lambda _model, _name, text: text
    if what == '%s,%s' % (model, row['res_id']):  # a record without a name of its own
        what = kind_name(env, model)
    return {
        'kind': row['kind'],
        'what': what,
        'type': noun(env, model),
        'path': row['path'],
        'where': row['path'] or kind_name(env, model),
        'clicked': row['clicked'],
        'technical': row['technical'],
        'fields': [{'label': label(model, name, text), 'technical': not row['shown'].get(name, True),
                    'old': _('(hidden)') if old == HIDDEN else old, 'new': _('(hidden)') if new == HIDDEN else new}
                   for name, (text, old, new) in row['values'].items()] + row['extra'],
    }
