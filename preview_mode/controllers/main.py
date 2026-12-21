from odoo.exceptions import AccessError
from odoo.http import Controller, request, route

from ..models.payload import build_preview
from ..models.where import locate

# PORT: the RPC route type is 'jsonrpc' on Odoo 19/20 and 'json' on 16 to 18.
RPC = 'jsonrpc'


def _readable(records):
    # PORT: has_access exists on Odoo 18+; 16 and 17 need the rights + rules pair.
    if hasattr(records, 'has_access'):
        return records.has_access('read')
    if not records.check_access_rights('read', raise_exception=False):
        return False
    try:
        records.check_access_rule('read')
    except AccessError:
        return False
    return True


def _is_child_model(model):
    # A line-like model (a required parent that deletes it by cascade) is part of its parent's
    # link in the toast, e.g. journal items belong to the journal entry.
    return any(f.type == 'many2one' and f.required and f.ondelete == 'cascade' for f in model._fields.values())


def _is_line_of(record, created):
    # A stock move of a delivery made by the same click: the delivery's link is enough.
    return any(
        name in record._fields and record._fields[name].type == 'many2one'
        and (record._fields[name].comodel_name, record[name].id) in created
        for name in ('order_id', 'picking_id'))


def _link_name(record):
    """The name the user sees, or None when the record has none (Odoo then shows "model,id")."""
    try:
        name = record.display_name
    except AccessError:  # a name built from a record the user may not read
        return None
    return None if name == '%s,%s' % (record._name, record.id) else name


class PreviewModeController(Controller):
    # Never readonly: the preview needs a savepoint on a writable cursor.

    @route('/preview_mode/run', type=RPC, auth='user')
    def preview_mode_run(self, model, method, res_ids, args=None, kwargs=None, label='', direct=False,
                         view_id=None):
        # The request's own env and rights, never sudo.
        return build_preview(request.env, model, method, res_ids or [], args or [], kwargs or {}, label,
                             direct=bool(direct), view_id=view_id if isinstance(view_id, int) else None)

    @route('/preview_mode/created', type=RPC, auth='user')
    def preview_mode_created(self, token):
        rows = request.env['preview.mode.created'].search([
            ('token', '=', token), ('create_uid', '=', request.env.uid)])
        env = request.env
        # A deleted record (empty recordset) would pass the access check, so require it to exist.
        created = {(row.model, row.res_id) for row in rows}
        result = []
        for row in rows:
            rec = env[row.model].browse(row.res_id).exists() if row.model in env else None
            name = _link_name(rec) if rec and not _is_child_model(rec) and _readable(rec) else None
            if name and not _is_line_of(rec, created):
                result.append({
                    'model': row.model,
                    'res_id': row.res_id,
                    'name': name,
                    'menu_path': locate(env, row.model, row.res_id),
                })
        rows.unlink()
        return result
