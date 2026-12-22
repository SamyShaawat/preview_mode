"""Say what a click does in plain words, and separate what the user sees from technical details."""
import logging
import re

from lxml import etree

from odoo import _

from .recorder import HIDDEN, _can_read_field
from .where import kind_name

_logger = logging.getLogger(__name__)

# Log and system records: a person never opens them to do their work.
TECHNICAL_PREFIXES = ('auditlog.', 'ir.', 'bus.', 'res.users.', 'preview.mode.')
TECHNICAL_MODELS = ('mail.message', 'mail.notification', 'mail.followers', 'mail.tracking.value')
STATUS_FIELDS = ('state', 'stage_id', 'status')
NO_NAME = ('', '/', 'New', 'false', 'False')
MAX_VALUES = 4  # values shown for a new record
MAX_NEW_WITH_VALUES = 20  # reading them for hundreds of lines would make the popup slow


def noun(env, model, count=1):
    """What the model is called: 'Journal Entry', 'Journal Entries' (plural in English only)."""
    word = re.sub(r'\s*\(.*\)$', '', kind_name(env, model))  # 'Product Moves (Stock Move Line)'
    word = word[:1].upper() + word[1:]
    if count == 1 or not (env.lang or 'en_US').startswith('en') or word.endswith('s'):
        return word
    # ponytail: plain English rules; add a per-model override if a description ever pluralises badly.
    if word.endswith('y') and word[-2:-1] not in 'aeiou':
        return word[:-1] + 'ies'
    return word + ('es' if word.endswith(('x', 'ch', 'sh')) else 's')


def named(env, model, name):
    """'Contract C-001'; the kind alone when the record has no name, the name alone when it says the kind."""
    kind = noun(env, model)
    if not name or name in NO_NAME or re.fullmatch(r'[a-z0-9_.]+,(\d+|NewId.*)', name):
        return kind
    return name if name.lower().startswith(kind.lower()) else '%s %s' % (kind, name)


def is_technical_model(model):
    return model in TECHNICAL_MODELS or model.startswith(TECHNICAL_PREFIXES)


class FormFields:
    """The fields the user's form of a model shows, with the labels of that form."""

    def __init__(self, env, model, view_id=None):
        self.labels = {}  # field name -> label
        self.status = None  # the field the status bar shows
        self.known = False  # False: the form could not be read, so nothing can be called technical
        try:
            try:
                arch = env[model].get_view(view_id or None, 'form')['arch']
            except Exception:  # noqa: BLE001 - e.g. the id of another model's view
                if not view_id:
                    raise
                arch = env[model].get_view(None, 'form')['arch']
            root = etree.fromstring(arch)
        except Exception:  # noqa: BLE001 - a broken view must not break the preview
            return
        self.known = True
        labels = {n.get('for'): n.get('string') for n in root.iterfind('.//label[@for]') if n.get('string')}
        fields = env[model]._fields
        for node in root.iterfind('.//field[@name]'):
            name = node.get('name')
            parents = list(node.iterancestors())
            if name not in fields or any(p.tag == 'field' for p in parents):  # the columns of an embedded list
                continue
            if any(n.get('invisible') in ('1', 'True', 'true') for n in [node, *parents]):
                continue
            self.labels[name] = node.get('string') or labels.get(name) or fields[name]._description_string(env)
            if node.get('widget') in ('statusbar', 'statusbar_duration') and not self.status:
                self.status = name

    def shows(self, name):
        return not self.known or name in self.labels or name in STATUS_FIELDS or name == 'active'


class Describer:
    """Builds the plain part of the popup. Use it inside the savepoint, while the records still exist."""

    def __init__(self, env, recorder, merged, model, res_ids, view_id=None, names=None):
        self.env = env
        self.cr, self.uid, self.context = env.cr, env.uid, env.context  # read by _() to pick the language
        self.recorder = recorder
        self.merged = merged
        self.names = names or {}  # the names before the click
        self.view_id = view_id
        self.clicked_model = model
        self.model, self.ids = self._subject(model, res_ids)
        self._forms = {}

    # -- what the click is about -------------------------------------------------

    def _subject(self, model, res_ids):
        """The record the user acts on; a wizard or a server action stands for the records it was opened on."""
        env = self.env
        if model != 'ir.actions.server' and not env[model]._transient:
            return model, list(res_ids)
        active = env.context.get('active_model')
        ids = env.context.get('active_ids') or [env.context.get('active_id')]
        ids = [i for i in ids if isinstance(i, int) and i] if isinstance(ids, (list, tuple)) else []
        if active in env and not env[active]._abstract and not env[active]._transient and ids:
            return active, ids
        if model != 'ir.actions.server':
            # The document the wizard points at, when the click touches it.
            touched = {(row['model'], row['res_id']) for row in self.merged}
            wizard = env[model].browse(res_ids[:1]).exists()
            for field in wizard._fields.values() if wizard else ():
                if field.type == 'many2one' and (field.comodel_name, wizard[field.name].id) in touched:
                    return field.comodel_name, wizard[field.name].ids
        return model, []

    def form(self, model):
        if model not in self._forms:
            self._forms[model] = FormFields(self.env, model, self.view_id if model == self.clicked_model else None)
        return self._forms[model]

    def is_clicked(self, row):
        return row['model'] == self.model and row['res_id'] in self.ids

    # -- main part or technical details --------------------------------------------

    def classify(self, has_menu):
        """Mark each row and each of its fields as technical or not, and put the main ones first."""
        form = self.form(self.model)
        related = {self.env[self.model]._fields[n].comodel_name for n in form.labels
                   if self.env[self.model]._fields[n].type in ('one2many', 'many2many')}
        for row in self.merged:
            model = row['model']
            row['clicked'] = self.is_clicked(row)
            shown = {}
            for name in row['values']:
                shown[name] = self.form(model).shows(name)
            row['shown'] = shown
            if row['clicked'] or model == self.model:
                technical = False
            elif is_technical_model(model) or model == 'mail.activity':  # activities are listed by person
                technical = True
            elif row['kind'] == 'deleted' or row['hidden'] or model in related:
                technical = False
            else:
                technical = not has_menu(model)
            if row['kind'] == 'changed' and not row['hidden'] and not any(shown.values()):
                technical = True
            row['technical'] = technical
        order = {'deleted': 0, 'new': 1, 'changed': 2}
        lines = self._line_models()
        # An order comes before its lines.
        self.merged.sort(key=lambda r: (
            r['technical'], not r['clicked'], order[r['kind']], r['model'] in lines, r['model'] != self.model))

    def _line_models(self):
        """The models whose new records are lines of another new record (Odoo creates the lines first)."""
        new = {r['model'] for r in self.merged if r['kind'] == 'new' and not r['technical']}
        return {model for model in new for name, field in self.env[model]._fields.items()
                if field.type == 'many2one' and field.comodel_name in new - {model}
                and (field.required and field.ondelete == 'cascade' or name in ('order_id', 'picking_id'))}

    @property
    def main(self):
        return [row for row in self.merged if not row['technical']]

    def label(self, model, name, label):
        """The label the user's form shows. A field called `state` is labelled "State" by default: say Status."""
        label = self.form(model).labels.get(name, label)
        return _('Status') if name == 'state' and label == 'State' else label

    def new_values(self, row):
        """The columns the model's own list shows: what its developer finds most useful."""
        model = self.recorder._for_user(self.env[row['model']])
        try:
            with self.env.cr.savepoint(flush=False):
                # PORT: the view type is 'list' on Odoo 18 to 20.
                root = etree.fromstring(model.get_view(None, 'tree')['arch'])
                record = model.browse(row['res_id'])
                names = []
                for node in root.iterfind('./field[@name]'):
                    field = model._fields.get(node.get('name'))
                    if (field is None
                            or field.name in (model._rec_name, 'id', 'display_name', 'company_id', 'currency_id')
                            or field.type in ('boolean', 'binary', 'one2many', 'many2many', 'html', 'json', 'properties')
                            or node.get('widget') == 'handle' or node.get('optional') == 'hide'
                            or node.get('invisible') in ('1', 'True', 'true')
                            # Often a condition on where the list was opened from: not known here.
                            or node.get('column_invisible') not in (None, '0', 'False')
                            or not _can_read_field(model, field)):
                        continue
                    names.append((field.name, node.get('string') or field._description_string(self.env)))
                values = record.read([n for n, _label in names])[0] if names else {}
                result = []
                for name, label in names:
                    text = self.recorder._text(record, name, values[name])
                    if text and text != row['what']:
                        result.append({'label': _('Status') if (name, label) == ('state', 'State') else label,
                                       'old': '', 'new': text, 'technical': False})
                return result[:MAX_VALUES]
        except Exception:  # noqa: BLE001 - only an extra
            return []

    # -- sentences -------------------------------------------------------------------

    def subject(self):
        """The clicked record by name, or how many there are."""
        if len(self.ids) > 1:
            if (self.env.lang or 'en_US').startswith('en'):
                return '%s %s' % (len(self.ids), noun(self.env, self.model, len(self.ids)))
            return _('%(count)s records (%(what)s)', count=len(self.ids), what=noun(self.env, self.model))
        if not self.ids:
            return ''
        row = next((r for r in self.merged if self.is_clicked(r)), None)
        if row and row['hidden']:
            return row['what']
        name = self.names.get((self.model, self.ids[0]))
        if not name or name in NO_NAME:
            name = row and row['what']
        if not name:
            record = self.env[self.model].browse(self.ids).exists()
            if record and record.id not in self.recorder.readable_ids(record):
                return _('%s (no access)', noun(self.env, self.model))
            name = record.display_name if record else ''
        return named(self.env, self.model, name)

    def _status(self, rows):
        """(old, new) when every clicked record makes the same status change the user may see."""
        moves = set()
        for row in rows:
            for name in (self.form(self.model).status, *STATUS_FIELDS):
                if name in row['values'] and row['shown'].get(name):
                    _label, old, new = row['values'][name]
                    if HIDDEN not in (old, new):
                        moves.add((old, new))
                    break
            else:
                return None
        move = moves.pop() if len(moves) == 1 else None
        return move if move and all(move) else None

    def headline(self, method, opens):
        """The one main sentence."""
        env, many = self.env, len(self.ids) > 1
        subject = self.subject()
        mine = [r for r in self.main if r['clicked']]
        if mine and len(mine) == len(self.ids):
            if all(r['kind'] == 'deleted' for r in mine):
                return _('%s will be deleted. This cannot be undone.', subject)
            if all('active' in r['values'] for r in mine):
                records = env[self.model].sudo().browse(self.ids).exists()
                if records and not any(records.mapped('active')):
                    return (_('%s will be archived. They will be hidden from lists, and you can restore them later.', subject)
                            if many else
                            _('%s will be archived. It will be hidden from lists, and you can restore it later.', subject))
                if records and all(records.mapped('active')):
                    return (_('%s will be restored. They will appear in lists again.', subject) if many else
                            _('%s will be restored. It will appear in lists again.', subject))
            move = self._status(mine)
            if move:
                return _('%(record)s will move from %(old)s to %(new)s.', record=subject, old=move[0], new=move[1])
        if mine:
            return _('%s will be updated.', subject)
        new = [r for r in self.main if r['kind'] == 'new']
        if new:
            top = new[0]['model']
            count = sum(r['model'] == top for r in new)
            if method in ('copy', 'copy_multi') and top == self.model and subject:
                return _('A copy of %s will be created.', subject)
            if count == 1:
                return _('A new %s will be created.', noun(env, top))
            return _('%(count)s new records will be created (%(what)s).', count=count, what=noun(env, top, count))
        others = self.main
        if others:
            row = others[0]
            if len(others) == 1:
                text = row['what'] if row['hidden'] else named(env, row['model'], row['what'])
                return (_('%s will be deleted. This cannot be undone.', text) if row['kind'] == 'deleted'
                        else _('%s will be updated.', text))
            if all(r['kind'] == 'deleted' for r in others):
                return _('%s records will be deleted. This cannot be undone.', len(others))
            return _('%s records will be changed.', len(others))
        if opens:
            return opens
        if self.recorder.emails:
            count = len(self.recorder.emails)
            return _('An email will be sent.') if count == 1 else _('%s emails will be sent.', count)
        return _('Nothing you see on this record will change.') if self.ids else _('Nothing you see will change.')

    def opens(self, action):
        """What the click opens afterwards, read from the action the method returned."""
        if not isinstance(action, dict):
            return ''
        kind, name, subject = action.get('type'), action.get('name') or '', self.subject()
        url = str(action.get('url') or '')
        pdf = (kind == 'ir.actions.report' and action.get('report_type') == 'qweb-pdf'
               or kind == 'ir.actions.act_url' and ('/report/pdf' in url or url.split('?')[0].lower().endswith('.pdf')))
        if pdf:
            if subject:
                return _('This opens the PDF of %s.', subject)
            return _('This opens the PDF "%s".', name) if name else _('This opens a PDF.')
        if kind == 'ir.actions.act_url':
            if '/web/content' in url or 'download=' in url:
                return _('This downloads a file.')
            return _('This opens a web page.')
        if kind in ('ir.actions.report', 'ir.actions.act_window') or kind == 'ir.actions.client' and action.get(
                'tag') not in ('display_notification', 'reload', 'soft_reload'):
            return _('This opens "%s".', name) if name else _('This opens another screen.')
        return ''

    def told(self):
        """Activities, with the person they are for."""
        result = []
        ids = [r['res_id'] for r in self.merged if r['model'] == 'mail.activity' and r['kind'] == 'new']
        if not ids:
            return result
        # sudo: an activity for someone else may be unreadable; the person's name follows the user's rights.
        readable = self.recorder.readable_ids(self.env['mail.activity'].browse(ids))
        for activity in self.env['mail.activity'].sudo().browse(ids):
            user = activity.user_id
            seen = user and user.id in self.recorder.readable_ids(user)
            what = _('(hidden)')
            if activity.id in readable:
                what = activity.summary or activity.activity_type_id.name or ''
            result.append({'who': user.name if seen else _('(no access)') if user else '', 'what': what})
        return result

    def from_module(self, model, method, res_ids):
        """The optional ``_preview_mode_describe`` of the clicked model."""
        records = self.env[model].browse(res_ids)
        hook = getattr(records, '_preview_mode_describe', None)
        if hook is None:
            return {}
        try:
            with self.env.cr.savepoint(flush=False):
                said = hook(method) or {}
                return {
                    'summary': str(said.get('summary') or ''),
                    'notes': [str(n) for n in said.get('notes') or []],
                    'emails': [{'to': str(m.get('to') or ''), 'subject': str(m.get('subject') or '')}
                               for m in said.get('emails') or []],
                }
        except Exception:  # noqa: BLE001 - another module's text must never break the preview
            _logger.warning('_preview_mode_describe of %s failed for %s', model, method, exc_info=True)
            return {}
