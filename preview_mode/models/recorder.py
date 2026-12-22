import threading
from typing import NamedTuple

from odoo import _
from odoo.exceptions import AccessError

IGNORED_MODELS = ('mail.tracking.value', 'mail.followers', 'mail.message', 'ir.attachment', 'mail.mail')
IGNORED_FIELDS = (
    'write_date', 'write_uid', 'create_date', 'create_uid',
    # Internal bookkeeping flags of Accounting, never meaningful to a person.
    'made_sequence_gap', 'is_manually_modified',
)
IGNORED_FIELD_SUFFIXES = ('_dirty',)
# Column fields whose old value can be read straight from the table (no translation, no JSON).
COLUMN_TYPES = ('boolean', 'integer', 'float', 'monetary', 'char', 'text', 'selection',
                'many2one', 'date', 'datetime')

from .formatting import display_value  # noqa: E402

_local = threading.local()
# Stands for a value the user may not read; build_preview shows it as a translated text.
HIDDEN = '\0hidden'


def _can_read_field(records, field):
    # PORT: has_field_access on Odoo 20, _has_field_access on 19, Field.is_accessible on 18.
    return records.env.su or not field.groups or records.user_has_groups(field.groups)


def _can_read(records):
    # PORT: has_access exists on Odoo 18+; 16 and 17 need the rights + rules pair.
    if not records.check_access_rights('read', raise_exception=False):
        return False
    try:
        records.check_access_rule('read')
    except AccessError:
        return False
    return True


def active_recorder():
    return getattr(_local, 'recorder', None)


class Change(NamedTuple):
    kind: str  # 'new' | 'changed' | 'deleted'
    model: str
    res_id: int
    display_name: str
    fields: list  # [(field label, old text, new text)]
    names: tuple = ()  # technical field names, in the order of `fields`


class ChangeRecorder:
    """Collects ORM changes made inside the ``with`` block."""

    def __init__(self, uid=None, env=None):
        if env is not None:
            # The clicking user's environment: what the click does through sudo must not widen what is shown.
            # _() finds it here too, so it must not exist as None.
            self.env = env
        self.unreadable = set()  # (model, id) of deleted records the user could not read
        self.uid = uid  # the user who clicked; the mail addresses shown are limited to what they may read
        self.changes = []
        self.warnings = []
        self.details = []  # technical part of the warnings: model and table names
        self.quiet = {}  # (kind, model) -> number of records of IGNORED_MODELS: counted, never read
        self.emails = []
        self.queued_subjects = set()  # subjects of mail.mail records, so send_email does not count them twice
        self.incomplete = False
        self.committed = False  # the click saves part of its work itself, so a later failure does not undo it
        self.sequence_draws = 0  # placeholder numbers handed out in this preview, see IrSequence._next
        self.deleted_values = {}  # (model, id) -> simple field values before the delete, to find the record's menu
        self._previous = None
        self._formatted = {}  # (model, field, value) -> text, see _text

    def __enter__(self):
        self._previous = active_recorder()
        _local.recorder = self
        return self

    def __exit__(self, *exc):
        _local.recorder = self._previous
        return False

    def _unread(self, text, records):
        if text not in self.warnings:
            self.warnings.append(text)
        self.details.append(records._name)

    def _note_quiet(self, kind, records):
        if records and not records._transient:
            key = (kind, records._name)
            self.quiet[key] = self.quiet.get(key, 0) + len(records)

    def forget(self):
        """The click fails: Odoo undoes all it did, so none of it will happen."""
        self.changes.clear()
        self.emails.clear()
        self.quiet.clear()

    def _for_user(self, records):
        env = getattr(self, 'env', None)
        return records if env is None else records.with_env(env)

    def readable_ids(self, records):
        """Ids of ``records`` the clicking user may read; what cannot be checked counts as not readable."""
        records = self._for_user(records)
        if records.env.su:
            return set(records.ids)
        try:
            # A failing query must not abort the preview's transaction.
            with records.env.cr.savepoint(flush=False):
                # PORT: Odoo 18+ has _filtered_access; 16 and 17 need the rights + rules pair.
                if not records.check_access_rights('read', raise_exception=False):
                    return set()
                return set(records._filter_access_rules('read').ids)
        except Exception:  # noqa: BLE001
            return set()

    @staticmethod
    def _ignored(records):
        return records._transient or records._name in IGNORED_MODELS

    def _text(self, record, name, value):
        field = record._fields[name]
        if field.type == 'many2one':
            return value[1] if value else ''
        if field.type == 'selection':
            return dict(field._description_selection(record.env)).get(value, '') if value else ''
        if field.type in ('one2many', 'many2many'):
            targets = record.env[field.comodel_name].browse(value)
            # Not only for sudo: names loaded through sudo stay in the cache the user's environment reads.
            readable = self.readable_ids(targets)
            names = targets.filtered(lambda r: r.id in readable).mapped('display_name')
            if len(names) < len(targets):
                names.append(_('%s hidden', len(targets) - len(names)))
            return ', '.join(names)
        if field.type != 'boolean' and (value is False or value is None):
            return ''
        if field.type in ('float', 'date', 'datetime'):
            # The same quantity, price or date repeats across the lines of one click: format it once.
            key = (record._name, name, value)
            if key not in self._formatted:
                self._formatted[key] = display_value(record, field, value) or str(value)
            return self._formatted[key]
        return display_value(record, field, value) or str(value)

    @staticmethod
    def _warm_names(records, names, rows):
        """Compute the display names of every x2many target of all rows in one batch per comodel,
        so the per-record text lookups below are cache hits instead of one query per record."""
        for name in names:
            field = records._fields[name]
            if field.type in ('one2many', 'many2many'):
                ids = {i for row in rows for i in row[name]}
                records.env[field.comodel_name].browse(ids).mapped('display_name')

    def _names(self, records, vals):
        return [n for n in vals
                if n not in IGNORED_FIELDS and not n.endswith(IGNORED_FIELD_SUFFIXES) and n in records._fields]

    def snapshot(self, records, vals):
        """Old values as text, {id: {field: text}}; never raises (a failure marks the recorder incomplete)."""
        if self._ignored(records):
            return None
        try:
            # Binary content is never read, only reported as changed.
            names = [n for n in self._names(records, vals) if records._fields[n].type != 'binary']
            if not names:
                return {}
            rows = records.read(names)
            self._warm_names(records, names, rows)
            return {row['id']: {n: self._text(records.browse(row['id']), n, row[n]) for n in names}
                    for row in rows}
        except Exception:  # noqa: BLE001 - must not break the write
            self.incomplete = True
            self._unread(_('Some old values could not be read.'), records)
            return None

    def _note_mail(self, records):
        """A mail.mail row is an email the click queues; Odoo sends it after the commit, never in the preview."""
        try:
            user_env = records.env(su=False, user=self.uid or records.env.uid)
            for mail in records.sudo():  # sudo only to find the rows; addresses are filtered for the user below
                readable = _can_read(user_env['mail.mail'].browse(mail.id))
                partners = user_env['res.partner'].browse(mail.recipient_ids.ids).filtered(_can_read)
                names = [mail.email_to] if readable and mail.email_to else []
                names += [p.email for p in partners if p.email]
                hidden = len(mail.recipient_ids) - len(partners) + (1 if mail.email_to and not readable else 0)
                if hidden:
                    names.append(_('%s hidden', hidden))
                self.emails.append({'to': ', '.join(names), 'subject': mail.subject or ''})
                self.queued_subjects.add(mail.subject or '')
        except Exception:  # noqa: BLE001 - must not break the create
            self.incomplete = True
            self.warnings.append(_('Could not read the emails this click sends.'))

    def snapshot_columns(self, records, vals_list):
        """Old values (read format text) of the plain column fields a flush is about to write.

        Odoo delays writes: recomputed stored fields (totals, states) reach the database through
        ``_write_multi`` (``_write`` on 16 and 17), not ``write``, and the cache already holds the new value, so the old one is
        read from the table. Returns ``(names, old)``; ``names`` is what ``note_write`` should compare.
        """
        if self._ignored(records):
            return [], None
        try:
            fields = [records._fields[n] for n in self._names(records, {k: 1 for v in vals_list for k in v})
                      if records._fields[n].store and not records._fields[n].translate
                      and not records._fields[n].company_dependent
                      and records._fields[n].type in COLUMN_TYPES]
            if not fields:
                return [], None
            # PORT: odoo.tools.SQL exists on 18+; 16 and 17 use a plain query (names come from the registry).
            records.env.cr.execute(
                'SELECT "id", %s FROM "%s" WHERE id IN %%s' % (
                    ', '.join('"%s"' % f.name for f in fields), records._table),
                [tuple(records.ids)])
            old = {}
            for row in records.env.cr.fetchall():
                rec = records.browse(row[0])
                old[rec.id] = {
                    f.name: self._text(rec, f.name, f.convert_to_read(f.convert_to_record(f.convert_to_cache(value, rec), rec), rec))
                    for f, value in zip(fields, row[1:])}
            return [f.name for f in fields], old
        except Exception:  # noqa: BLE001 - must not break the flush
            self.incomplete = True
            self._unread(_('Some old values could not be read.'), records)
            return [], None

    def note_create(self, records):
        if records._name == 'mail.mail':
            return self._note_mail(records)
        if self._ignored(records):
            return self._note_quiet('new', records)
        for rec in records:
            self.changes.append(Change('new', rec._name, rec.id, rec.display_name, []))

    def note_write(self, records, old, vals):
        if self._ignored(records):
            return self._note_quiet('changed', records)
        if old is None:
            return
        try:
            names = self._names(records, vals)
            binary = [n for n in names if records._fields[n].type == 'binary']
            names = [n for n in names if n not in binary]
            new = {row['id']: row for row in records.read(names)} if names else {}
            self._warm_names(records, names, new.values())
            for rec in records:
                diffs, changed = [], []
                for name in names:
                    before = old.get(rec.id, {}).get(name, '')
                    after = self._text(rec, name, new[rec.id][name])
                    if before != after and not _can_read_field(self._for_user(rec), rec._fields[name]):
                        diffs.append((rec._fields[name]._description_string(rec.env), HIDDEN, HIDDEN))
                        changed.append(name)
                    elif before != after:
                        changed.append(name)
                        diffs.append((rec._fields[name]._description_string(rec.env), before, after))
                diffs += [(rec._fields[n]._description_string(rec.env), '', '(changed)') for n in binary]
                changed += binary
                if diffs:
                    self.changes.append(Change('changed', rec._name, rec.id, rec.display_name, diffs, tuple(changed)))
        except Exception:  # noqa: BLE001 - must not break the write
            self.incomplete = True
            self._unread(_('Some new values could not be read.'), records)

    def note_unlink(self, records):
        if self._ignored(records):
            return self._note_quiet('deleted', records)
        simple = [f.name for f in records._fields.values()
                  if f.store and not f.compute and f.type not in ('binary', 'one2many', 'many2many', 'properties')]
        readable = self.readable_ids(records)  # before the delete: afterwards there is nothing to check
        self.unreadable.update((records._name, i) for i in records.ids if i not in readable)
        for rec in records:
            try:
                self.deleted_values[(rec._name, rec.id)] = {
                    n: rec[n].id if rec._fields[n].type == 'many2one' else rec[n] for n in simple}
            except Exception:  # noqa: BLE001 - only used to pick the menu; a failure falls back to the model name
                pass
            self.changes.append(Change('deleted', rec._name, rec.id, rec.display_name, []))
