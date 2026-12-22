from unittest.mock import patch

from odoo import api
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, new_test_user, tagged

from ..models import payload as payload_module
from ..models.describe import Describer
from ..models.payload import build_preview
from ..models.recorder import ChangeRecorder

NOTHING_SEEN = 'Nothing you see on this record will change.'
PDF = {'type': 'ir.actions.report', 'report_type': 'qweb-pdf', 'name': 'Card', 'report_name': 'x.card'}


class DescribeCase(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'Plain Co'})
        cls.Partner = type(cls.env['res.partner'])

    def _preview(self, button, user=None, ids=None, **kwargs):
        env = self.env(user=user) if user else self.env
        with patch.object(self.Partner, 'preview_mode_test_button', button, create=True):
            return build_preview(env, 'res.partner', 'preview_mode_test_button',
                                 ids or self.partner.ids, [], {}, 'Go', **kwargs)

    def _main(self, payload):
        return [r for r in payload['changes'] if not r.get('technical')]

    def _form(self, fields):
        """Make this the form of contacts."""
        self.env['ir.ui.view'].create({
            'name': 'pm.plain.form', 'model': 'res.partner', 'type': 'form', 'priority': 0,
            'arch': '<form>%s</form>' % fields})


@tagged('post_install', '-at_install')
class TestHeadline(DescribeCase):
    """Each form of the main sentence."""

    def test_status_change(self):
        # `type` is on the status bar of this form, so it is the status of the record.
        self._form('<header><field name="type" widget="statusbar"/></header><field name="name"/>')
        payload = self._preview(lambda records: records.write({'type': 'invoice'}))
        self.assertEqual(payload['summary'], 'Contact Plain Co will move from Contact to Invoice.')

    def test_deleted(self):
        payload = self._preview(lambda records: records.unlink())
        self.assertEqual(payload['summary'], 'Contact Plain Co will be deleted. This cannot be undone.')
        self.assertFalse(self._main(payload)[0]['technical'])

    def test_several_deleted(self):
        other = self.env['res.partner'].create({'name': 'Second Co'})
        payload = self._preview(lambda records: records.unlink(), ids=[self.partner.id, other.id])
        self.assertEqual(payload['summary'], '2 Contacts will be deleted. This cannot be undone.')

    def test_archived_and_restored(self):
        payload = build_preview(self.env, 'res.partner', 'action_archive', self.partner.ids, [], {}, 'Archive')
        self.assertEqual(payload['summary'], 'Contact Plain Co will be archived. '
                                             'It will be hidden from lists, and you can restore it later.')
        self.partner.active = False
        payload = build_preview(self.env, 'res.partner', 'action_unarchive', self.partner.ids, [], {}, 'Unarchive')
        self.assertEqual(payload['summary'], 'Contact Plain Co will be restored. It will appear in lists again.')

    def test_updated_uses_the_name_on_the_screen(self):
        payload = self._preview(lambda records: records.write({'name': 'Renamed Co'}))
        self.assertEqual(payload['summary'], 'Contact Plain Co will be updated.')

    def test_new_record(self):
        payload = self._preview(lambda records: records.create({'name': 'Brand New'}) and None)
        self.assertEqual(payload['summary'], 'A new Contact will be created.')
        payload = self._preview(lambda records: records.create([{'name': 'N1'}, {'name': 'N2'}]) and None)
        self.assertEqual(payload['summary'], '2 new records will be created (Contacts).')

    def test_new_record_shows_useful_values(self):
        payload = self._preview(lambda records: records.create({'name': 'Brand New', 'email': 'new@example.com'}) and None)
        row = self._main(payload)[0]
        self.assertIn('new@example.com', [f['new'] for f in row['fields']], row)

    def test_a_record_comes_before_its_lines(self):
        def button(records):
            records.env['res.partner.category'].create({'name': 'Line'})
            records.create({'name': 'Parent'})
        rows = self._preview(button)['changes']
        self.assertEqual([r['what'] for r in rows if r['what'] in ('Line', 'Parent')], ['Parent', 'Line'])

    def test_new_record_shows_no_database_id(self):
        self.env['ir.ui.view'].create({
            'name': 'pm.plain.list', 'model': 'res.partner', 'type': 'list', 'priority': 0,
            'arch': '<list><field name="id"/><field name="name"/><field name="phone"/>'
                    '<field name="email" column_invisible="context.get(\'pm\')"/></list>'})
        payload = self._preview(lambda records: records.create({'name': 'Child', 'phone': '123', 'email': 'c@example.com'}) and None)
        self.assertEqual([f['new'] for f in payload['changes'][0]['fields']], ['123'])

    def test_only_opens_a_pdf(self):
        """A button that stores a hidden time and returns a report: the PDF is all the user cares about."""
        self._form('<field name="name"/><field name="comment" invisible="1"/>')

        def button(records):
            records.write({'comment': 'printed'})
            return PDF
        payload = self._preview(button)
        self.assertTrue(payload['show'])
        self.assertEqual(payload['summary'], 'This opens the PDF of Contact Plain Co.')
        self.assertEqual(payload['notes'], [NOTHING_SEEN])
        self.assertEqual(self._main(payload), [])
        self.assertEqual(payload['where'], '')
        self.assertIn('Notes', [f['label'] for r in payload['changes'] for f in r['fields']])

    def test_opens_other_things(self):
        self._form('<field name="name"/>')
        for action, text in (
                ({'type': 'ir.actions.act_window', 'name': 'Orders', 'res_model': 'res.partner'}, 'This opens "Orders".'),
                ({'type': 'ir.actions.act_url', 'url': '/web/content/12?download=true'}, 'This downloads a file.'),
                ({'type': 'ir.actions.act_url', 'url': 'https://example.com'}, 'This opens a web page.'),
                ({'type': 'ir.actions.act_window_close'}, NOTHING_SEEN)):
            def button(records, action=action):
                records.write({'comment': 'x'})
                return action
            self.assertEqual(self._preview(button)['summary'], text)

    def test_change_and_open_says_both(self):
        def button(records):
            records.write({'email': 'x@example.com'})
            return PDF
        payload = self._preview(button)
        self.assertEqual(payload['summary'], 'Contact Plain Co will be updated.')
        self.assertIn('This opens the PDF of Contact Plain Co.', payload['notes'])

    def test_failure_replaces_the_sentence(self):
        def button(records):
            records.write({'name': 'Halfway'})
            raise UserError('Period locked')
        payload = self._preview(button)
        self.assertEqual(payload['warnings'], [{'text': 'This will not work: Period locked', 'blocking': True}])
        self.assertEqual((payload['summary'], payload['notes']), ('', []))
        self.assertEqual(payload['changes'], [], 'what the failed click did halfway will not happen')

    def test_failure_after_a_commit_keeps_what_was_saved(self):
        def button(records):
            records.write({'name': 'Saved'})
            records.env.cr.commit()
            raise UserError('Period locked')
        self.assertTrue(self._preview(button)['changes'])

    def test_no_access_in_the_sentence(self):
        user = new_test_user(self.env, 'pm_plain_reader', groups='base.group_user')
        self.env['ir.access'].create({
            'name': 'pm', 'model_id': self.env['ir.model']._get_id('res.partner'),
            'operation': 'r', 'domain': "[('id', '!=', %d)]" % self.partner.id})
        payload = self._preview(lambda records: records.sudo().write({'email': 'secret@example.com'}), user)
        self.assertEqual(payload['summary'], 'Contact (no access) will be updated.')
        self.assertNotIn('Plain Co', str(payload))
        self.assertNotIn('secret', str(payload))

    def test_server_action_speaks_about_its_records(self):
        action = self.env['ir.actions.server'].create({
            'name': 'A', 'model_id': self.env['ir.model']._get_id('res.partner'), 'state': 'code',
            'code': "record.write({'email': 'a@example.com'})"})
        context = {'active_model': 'res.partner', 'active_id': self.partner.id, 'active_ids': self.partner.ids}
        payload = build_preview(self.env, 'ir.actions.server', 'run', action.ids, [], {'context': context}, 'A')
        self.assertEqual(payload['summary'], 'Contact Plain Co will be updated.')

    def test_server_action_keeps_core_checks(self):
        action = self.env['ir.actions.server'].create({
            'name': 'A', 'model_id': self.env['ir.model']._get_id('res.partner'), 'state': 'code',
            'group_ids': [(6, 0, self.env.ref('base.group_system').ids)],
            'code': "record.write({'email': 'a@example.com'})"})
        user = new_test_user(self.env, 'pm_plain_action', groups='base.group_user')
        context = {'active_model': 'res.partner', 'active_id': self.partner.id, 'active_ids': self.partner.ids}
        payload = build_preview(self.env(user=user), 'ir.actions.server', 'run', action.ids, [], {'context': context}, 'A')
        self.assertTrue(payload['warnings'][0]['blocking'], payload)
        self.assertEqual(payload['changes'], [])

    def test_server_action_on_an_unsafe_model_is_never_run(self):
        action = self.env['ir.actions.server'].create({
            'name': 'A', 'model_id': self.env['ir.model']._get_id('ir.module.module'), 'state': 'code', 'code': 'pass'})
        with patch.object(payload_module, 'call_kw') as call_kw:
            payload = build_preview(self.env, 'ir.actions.server', 'run', action.ids, [], {}, 'A')
        call_kw.assert_not_called()
        self.assertFalse(payload['show'])


@tagged('post_install', '-at_install')
class TestMainOrTechnical(DescribeCase):
    """What is in the main part, what is folded, and that nothing is lost."""

    def test_document_before_its_lines(self):
        """Odoo creates the lines first; the user reads about the document."""
        rows = [{'kind': 'new', 'model': model, 'res_id': n, 'values': {}, 'hidden': False, 'what': 'x'}
                for n, model in enumerate(('res.currency.rate', 'res.currency.rate', 'res.currency'), 1)]
        describer = Describer(self.env, ChangeRecorder(self.env.uid, self.env), rows, 'res.partner', self.partner.ids)
        describer.classify(lambda model: True)
        self.assertEqual([r['model'] for r in rows], ['res.currency', 'res.currency.rate', 'res.currency.rate'])
        self.assertEqual(describer.headline('make', ''), 'A new Currency will be created.')
        # Also when the click was on such a line: a payment is registered from the lines of an invoice.
        describer.model, describer.ids = 'res.currency.rate', [99]
        describer.classify(lambda model: True)
        self.assertEqual(rows[0]['model'], 'res.currency')
        self.assertEqual(describer.headline('make', ''), 'A new Currency will be created.')

    def test_logs_and_hidden_fields_are_technical(self):
        self._form('<field name="name"/><field name="email" string="Mail address"/>')

        def button(records):
            records.write({'email': 'x@example.com', 'comment': 'internal'})
            records.env['ir.config_parameter'].create({'key': 'pm.log', 'value': '1'})
        payload = self._preview(button)
        main = self._main(payload)
        self.assertEqual([(r['type'], r['what']) for r in main], [('Contact', 'Plain Co')])
        shown = [(f['label'], f['new']) for f in main[0]['fields'] if not f['technical']]
        self.assertEqual(shown, [('Mail address', 'x@example.com')], 'the label of the form')
        self.assertIn('Notes', [f['label'] for f in main[0]['fields'] if f['technical']])
        self.assertEqual([r['what'] for r in payload['changes'] if r['technical']], ['pm.log'])

    def test_field_in_a_hidden_group_is_technical(self):
        self._form('<field name="name"/><group invisible="1"><field name="comment"/></group>'
                   '<field name="child_ids"><list><field name="email"/></list></field>')
        payload = self._preview(lambda records: records.write({'comment': 'x', 'email': 'e@example.com'}))
        self.assertEqual(self._main(payload), [], 'the column of an embedded list is not a field of the form')

    def test_every_recorded_change_is_shown_somewhere(self):
        self._form('<field name="name"/><field name="email"/>')
        recorders = []

        class Spy(ChangeRecorder):
            def __init__(self, *args):
                super().__init__(*args)
                recorders.append(self)

        def button(records):
            records.write({'email': 'x@example.com', 'comment': 'internal', 'ref': 'R'})
            records.env['ir.config_parameter'].create({'key': 'pm.log', 'value': '1'})
            records.env['ir.attachment'].create({'name': 'f', 'raw': b'x'})
            tag = records.env['res.partner.category'].create({'name': 'Tag'})
            records.create({'name': 'Child', 'parent_id': records.id})
            tag.unlink()
        with patch('odoo.addons.preview_mode.models.guards.ChangeRecorder', Spy):
            payload = self._preview(button)
        recorded = recorders[0]
        rows = {(r['kind'], r['type'], r['what']): r for r in payload['changes']}
        for change in recorded.changes:
            kinds = {'deleted'} if change.model == 'res.partner.category' else {change.kind, 'new'}
            match = [r for (kind, _type, what), r in rows.items() if kind in kinds and what == change.display_name]
            self.assertTrue(match, change)
            for label, _old, new in change.fields if match[0]['kind'] == 'changed' else ():
                self.assertIn(new, [f['new'] for f in match[0]['fields']], label)
        self.assertIn('Attachment: 1 new', payload['quiet'])
        # The popup decides with these two flags only, so each is one or the other.
        self.assertTrue(all(isinstance(r['technical'], bool) for r in payload['changes']))
        self.assertTrue(all(isinstance(f['technical'], bool) for r in payload['changes'] for f in r['fields']))

    def test_unreadable_business_record_is_in_the_main_part(self):
        user = new_test_user(self.env, 'pm_plain_hidden', groups='base.group_user')
        tag = self.env['res.partner.category'].create({'name': 'Secret tag', 'color': 1})
        self.env['ir.access'].create({
            'name': 'pm', 'model_id': self.env['ir.model']._get_id('res.partner.category'),
            'operation': 'r', 'domain': "[('name', '!=', 'Secret tag')]"})
        payload = self._preview(lambda records: tag.with_env(records.env).sudo().write({'color': 5}), user)
        self.assertEqual([r['what'] for r in self._main(payload)], ['Partner Tag (no access)'])
        self.assertNotIn('Secret tag', str(payload))

    def test_broken_form_hides_nothing(self):
        with patch.object(self.Partner, 'get_view', side_effect=ValueError):
            payload = self._preview(lambda records: records.write({'comment': 'x'}))
        self.assertFalse([f for r in payload['changes'] for f in r['fields'] if f['technical']])

    def test_activity_names_the_person(self):
        if 'mail.activity' not in self.env:
            self.skipTest('mail is not installed')
        user = new_test_user(self.env, 'pm_plain_todo', groups='base.group_user', name='Dana Reviewer')
        payload = self._preview(lambda records: records.activity_schedule(
            'mail.mail_activity_data_todo', summary='Check it', user_id=user.id) and None)
        self.assertEqual(payload['told'], [{'who': 'Dana Reviewer', 'what': 'Check it'}])


@tagged('post_install', '-at_install')
class TestDescribeHook(DescribeCase):
    """The optional `_preview_mode_describe` of another module's model."""

    def _with_hook(self, hook, button):
        with patch.object(self.Partner, '_preview_mode_describe', hook, create=True):
            return self._preview(button)

    def test_text_is_added_and_hides_nothing(self):
        def hook(records, method):
            assert method == 'preview_mode_test_button'
            return {'summary': 'The review of %s starts.' % records.name, 'notes': ['You cannot edit it meanwhile.'],
                    'emails': [{'to': 'boss@example.com', 'subject': 'Please review'}]}
        payload = self._with_hook(hook, lambda records: records.write({'email': 'x@example.com'}))
        self.assertEqual(payload['summary'], 'The review of Plain Co starts.')
        self.assertIn('You cannot edit it meanwhile.', payload['notes'])
        self.assertEqual(payload['emails'], [{'to': 'boss@example.com', 'subject': 'Please review'}])
        self.assertTrue(self._main(payload), 'the detected changes stay')

    def test_runs_as_the_user_after_the_click(self):
        seen = []

        def hook(records, method):
            seen.append((records.env.su, records.email))
        self._with_hook(hook, lambda records: records.write({'email': 'x@example.com'}))
        self.assertEqual(seen[0][1], 'x@example.com', 'it runs before the rollback')

    def test_error_is_logged_and_ignored(self):
        def broken(records, method):
            records.env.cr.execute('SELECT no_such_column')
        with self.assertLogs('odoo.addons.preview_mode.models.describe', 'WARNING'), patch('odoo.sql_db._logger.error'):
            payload = self._with_hook(broken, lambda records: records.write({'email': 'x@example.com'}))
        self.assertEqual(payload['summary'], 'Contact Plain Co will be updated.')
        self.assertTrue(payload['changes'])

    def test_does_not_open_a_popup_for_a_click_that_changes_nothing(self):
        payload = self._with_hook(lambda records, method: {'summary': 'Hello', 'notes': ['x']}, lambda records: None)
        self.assertFalse(payload['show'])


@tagged('post_install', '-at_install')
class TestDirectCalls(DescribeCase):
    """Calls of custom screens: `args` as in `orm.call`, and reading runs once."""

    def _call(self, method, args):
        with patch.object(self.Partner, 'preview_mode_test_call', method, create=True):
            return build_preview(self.env, 'res.partner', 'preview_mode_test_call', [], args, {}, 'Go', direct=True)

    def test_reading_returns_its_result(self):
        payload = self._call(lambda records: {'names': records.mapped('name'), 'on': records.create_date}, [self.partner.ids])
        self.assertTrue(payload['done'])
        self.assertEqual(payload['result']['names'], ['Plain Co'])
        self.assertIsInstance(payload['result']['on'], str, 'as the normal route sends it')

    def test_a_change_is_never_done(self):
        @api.model
        def submit(records, partner_id):
            records.browse(partner_id).ref = 'X'
            return True
        payload = self._call(submit, [self.partner.id])
        self.assertNotIn('done', payload)
        self.assertTrue(payload['show'])
        self.assertFalse(self.partner.ref)

    def test_hidden_effects_are_never_done(self):
        """What the recorder does not list still has to run for real."""
        def attach(records):
            records.env['ir.attachment'].create({'name': 'f', 'raw': b'x'})

        def raw(records):
            records.env.cr.execute("UPDATE res_partner SET ref = 'raw' WHERE id = %s", records.ids)

        def number(records):
            return records.env['ir.sequence'].next_by_code('pm.none') or records.env['ir.sequence'].create(
                {'name': 's', 'code': 'pm.one'}).next_by_id()

        def after_commit(records):
            records.env.cr.postcommit.add(lambda: None)
        for method in (attach, raw, number, after_commit):
            self.assertNotIn('done', self._call(method, [self.partner.ids]), method.__name__)
