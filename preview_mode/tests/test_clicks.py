import functools
from unittest.mock import patch

from odoo import api
from odoo.tests import HttpCase, tagged

from ..models import guards


class ClickCase(HttpCase):
    """Every kind of click: "Go back" changes nothing, Confirm runs it once, and nothing differs when off."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.admin = cls.env.ref('base.user_admin')
        cls.admin.lang = 'en_US'
        cls.partners = cls.env['res.partner'].create([{'name': 'Click Co 1'}, {'name': 'Click Co 2'}])
        cls.partner = cls.partners[0]
        cls.server_action = cls.env['ir.actions.server'].create({
            'name': 'Mark With Action', 'model_id': cls.env['ir.model']._get_id('res.partner'), 'state': 'code',
            'binding_model_id': cls.env['ir.model']._get_id('res.partner'),
            'code': "records.preview_mode_test_mark()"})
        cls.window_action = cls.env['ir.actions.act_window'].create({
            'name': 'Needs Records', 'res_model': 'res.partner', 'view_mode': 'form', 'target': 'new',
            'context': "{'pm_test_ids': active_ids}"})
        cls.env['ir.ui.view'].create({
            'name': 'preview_mode.test.action.button', 'model': 'res.partner',
            'inherit_id': cls.env.ref('base.view_partner_form').id,
            'arch': '''<xpath expr="//sheet" position="before"><header>
                <button name="%d" type="action" string="Run Action"/>
                <button name="%d" type="action" string="Open Window"/></header></xpath>''' % (
                    cls.server_action.id, cls.window_action.id)})
        cls.list_action = cls.env['ir.actions.act_window'].create({
            'name': 'Click Contacts', 'res_model': 'res.partner', 'view_mode': 'tree,form',
            'domain': [('id', 'in', cls.partners.ids)]})
        cls.screen = cls.env['ir.actions.client'].create({
            'name': 'Test Screen', 'tag': 'preview_mode_test_screen', 'params': {'partner_id': cls.partner.id}})

    def setUp(self):
        super().setUp()
        self.runs = runs = []  # what ran for real
        self.reads = reads = []  # every run of the reading method, previewed or not
        Partner = type(self.env['res.partner'])

        def counted(name):
            original = getattr(Partner, name)

            @functools.wraps(original)  # keeps the marks of `api.model`
            def method(records, *args, **kwargs):
                if guards.guarded() is None:
                    runs.append(name)
                return original(records, *args, **kwargs)
            return method

        def mark(records):
            records.write({'ref': 'Marked'})

        @api.model
        def read(records, source):
            reads.append(source)
            return 7

        @api.model
        def submit(records, partner_id, text):
            records.browse(partner_id).ref = text

        @api.model
        def make(records, name):
            return records.create({'name': name}).id

        @api.model
        def whole(records, partner_id):
            records.create({'name': 'Made by steps'})
            records.browse(partner_id).ref = 'All'

        methods = {'preview_mode_test_mark': mark, 'preview_mode_test_submit': submit,
                   'preview_mode_test_create': make, 'preview_mode_test_whole': whole}
        self.startPatcher(patch.object(Partner, 'preview_mode_test_read', read, create=True))
        for name, method in methods.items():
            self.startPatcher(patch.object(Partner, name, method, create=True))
        for name in ('unlink', 'action_archive', 'action_unarchive', 'copy', *methods):
            self.startPatcher(patch.object(Partner, name, counted(name)))

    def _state(self):
        self.env.invalidate_all()
        partners = self.env['res.partner'].with_context(active_test=False).search(
            ['|', ('name', 'like', 'Click Co'), ('name', '=', 'Made by steps')], order='id')
        files = self.env['ir.attachment'].search([('name', '=', 'steps.txt')])
        return ([(p.name, p.active, p.ref or '') for p in partners], [(f.res_model, bool(f.res_id)) for f in files])

    def _go(self, click, variant):
        self.admin.preview_mode_enabled = variant != 'off'
        if click.startswith('screen'):
            url = '/web#action=%d' % self.screen.id  # PORT: /odoo/... urls are 18+
        elif click.startswith('list'):
            url = '/web#action=%d&view_type=list' % self.list_action.id
        else:
            url = '/web#action=base.action_partner_form&id=%d&view_type=form' % self.partner.id
        self.start_tour(url, 'preview_mode_click_%s%s' % (click, variant and '_' + variant), login='admin')

    def _check(self, click, ran, state):
        """`ran`: the method that must run once; `state`: the database afterwards."""
        before = self._state()
        self._go(click, 'back')
        self.assertEqual(self._state(), before, '"Go back" must change nothing')
        self.assertEqual(self.runs, [])
        self.assertNotIn('click', self.reads)
        # Each way of running it for real starts from the same database.
        for variant in ('confirm', 'off'):
            self.runs.clear()
            with self.subTest(variant), self.env.cr.savepoint() as savepoint:
                self._go(click, variant)
                self.assertEqual(self.runs, ran, 'the click must run exactly once')
                self.assertEqual(self._state(), state)
                savepoint.rollback()
            self.env.invalidate_all()


ONE, TWO = ('Click Co 1', True, ''), ('Click Co 2', True, '')


@tagged('post_install', '-at_install', 'preview_mode')
class TestFormClicks(ClickCase):

    def test_form_delete(self):
        self._check('form_delete', ['unlink'], ([TWO], []))

    def test_form_archive(self):
        self._check('form_archive', ['action_archive'], ([('Click Co 1', False, ''), TWO], []))

    def test_form_unarchive(self):
        self.partner.active = False
        self._check('form_unarchive', ['action_unarchive'], ([ONE, TWO], []))

    def test_form_duplicate(self):
        self._check('form_duplicate', ['copy'], ([ONE, TWO, ('Click Co 1 (copy)', True, '')], []))


@tagged('post_install', '-at_install', 'preview_mode')
class TestListAndActionClicks(ClickCase):

    def test_list_duplicate(self):
        copies = [('Click Co 1 (copy)', True, ''), ('Click Co 2 (copy)', True, '')]
        # PORT: `copy` takes one record at a time before Odoo 18.
        self._check('list_duplicate', ['copy', 'copy'], ([ONE, TWO, *copies], []))

    def test_list_archive(self):
        self._check('list_archive', ['action_archive'], ([('Click Co 1', False, ''), ('Click Co 2', False, '')], []))

    def test_server_action_in_the_actions_menu(self):
        self._check('menu_action', ['preview_mode_test_mark'], ([('Click Co 1', True, 'Marked'), TWO], []))

    def test_button_that_runs_a_server_action(self):
        self._check('button_action', ['preview_mode_test_mark'], ([('Click Co 1', True, 'Marked'), TWO], []))

    def test_button_that_opens_a_window_on_the_record(self):
        # Its context needs the ids of the record: finding out that it only opens a window must not fail.
        self._go('button_window', '')
        self.assertEqual(self.runs, [])


@tagged('post_install', '-at_install', 'preview_mode')
class TestScreenClicks(ClickCase):
    """A custom screen that calls the server through the `orm` service."""

    STEPS = ([('Click Co 1', True, 'All'), TWO, ('Made by steps', True, '')], [('res.partner', True)])

    def test_screen_single_call(self):
        self._check('screen_single', ['preview_mode_test_submit'], ([('Click Co 1', True, 'One'), TWO], []))

    def test_screen_several_calls(self):
        self._check('screen_several', ['preview_mode_test_create'], self.STEPS)

    def test_screen_whole_click_with_one_method(self):
        self._check('screen_whole', ['preview_mode_test_create'], self.STEPS)

    def test_screen_read_only(self):
        self._go('screen_read', '')
        self.assertEqual(self.reads.count('click'), 1, 'reading must not run twice')
        self.assertEqual(self.reads.count('load'), 1)
        self.assertIn('timer', self.reads)
        self.assertEqual(self.runs, [])
