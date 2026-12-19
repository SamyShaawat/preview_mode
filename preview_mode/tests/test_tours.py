from unittest.mock import patch

import requests

from odoo.tests import HttpCase, new_test_user, tagged

from ..models import guards


@tagged('post_install', '-at_install', 'preview_mode')
class TestPreviewTours(HttpCase):
    """Browser tours; need a headless Chrome (HttpCase skips cleanly without one)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # PORT: Odoo 16 builds the page assets slowly, and each test's rollback drops them: a tour that has to
        # rebuild them can pass the browser's 20 seconds. Built here, they last for the whole class.
        cls.env['ir.qweb']._pregenerate_assets_bundles()
        cls.env.ref('base.user_admin').preview_mode_enabled = False
        cls.partner = cls.env['res.partner'].create({'name': 'Tour Partner'})
        # Two test buttons on the partner form, so no extra app is needed:
        # `copy` creates a record, `open_commercial_entity` changes nothing.
        cls.env['ir.ui.view'].create({
            'name': 'preview_mode.test.partner.buttons',
            'model': 'res.partner',
            'inherit_id': cls.env.ref('base.view_partner_form').id,
            'arch': '''<xpath expr="//sheet" position="before">
                <header>
                    <button name="copy" type="object" string="Duplicate Contact"/>
                    <button name="open_commercial_entity" type="object" string="Open Entity"/>
                </header></xpath>''',
        })

    def _tour(self, name, login='admin'):
        url = '/web#action=base.action_partner_form&id=%d&view_type=form' % self.partner.id  # PORT: 17 and later use /odoo/action-...
        self.start_tour(url, name, login=login)

    def test_toggle(self):
        self._tour('preview_mode_toggle')

    def test_blocked_call_opens_the_popup(self):
        runs = []

        def call(records):
            runs.append(guards.guarded() is not None)
            if runs[-1]:
                requests.get('http://example.invalid')

        with patch.object(type(self.partner), 'preview_mode_test_call', call, create=True), \
                patch.object(requests.Session, 'send', guards.guarded_send):
            self.env['ir.ui.view'].create({
                'name': 'preview_mode.test.partner.call',
                'model': 'res.partner',
                'inherit_id': self.env.ref('base.view_partner_form').id,
                'arch': '''<xpath expr="//sheet" position="before">
                    <header><button name="preview_mode_test_call" type="object" string="Call Service"/></header></xpath>''',
            })
            self._tour('preview_mode_blocked_call')
        self.assertEqual(runs, [True], 'only the preview may run before the user confirms')

    def test_popup_confirm_creates_record_with_toast(self):
        self.partner.name = 'Tour Partner WH/OUT/00016'
        self._tour('preview_mode_confirm')
        self.assertEqual(self.env['res.partner'].search_count([('name', '=', 'Tour Partner WH/OUT/00016 (copy)')]), 1)

    def test_confirm_step_keeps_the_button_label(self):
        self.env['ir.ui.view'].create({
            'name': 'preview_mode.test.partner.confirm',
            'model': 'res.partner',
            'inherit_id': self.env.ref('base.view_partner_form').id,
            'arch': '''<xpath expr="//sheet" position="before">
                <header><button name="action_archive" type="object" string="Retire Contact" confirm="Are you sure?"/></header></xpath>''',
        })
        self._tour('preview_mode_confirm_step')
        self.assertTrue(self.partner.active)

    def test_second_click_opens_one_popup(self):
        self.env['ir.ui.view'].create({
            'name': 'preview_mode.test.partner.statusbar',
            'model': 'res.partner',
            'inherit_id': self.env.ref('base.view_partner_form').id,
            'arch': '''<xpath expr="//sheet" position="before">
                <header><field name="type" widget="statusbar" options="{'clickable': '1'}"/></header></xpath>''',
        })
        self._tour('preview_mode_second_click')
        self.assertEqual(self.partner.type, 'contact')

    def test_busy_preview_asks_before_running(self):
        payload = {'show': False, 'busy': True}
        with patch('odoo.addons.preview_mode.controllers.main.build_preview', return_value=payload):
            self._tour('preview_mode_busy')
        self.assertFalse(self.env['res.partner'].search([('name', '=', 'Tour Partner (copy)')]))

    def test_kill_switch_removes_the_toggle(self):
        self.env['ir.config_parameter'].set_param('preview_mode.enabled', 'False')
        self._tour('preview_mode_switched_off')
        self.assertEqual(self.env['res.partner'].search_count([('name', '=', 'Tour Partner (copy)')]), 1)

    def test_no_change_click_has_no_popup(self):
        self._tour('preview_mode_no_popup')

    def test_popup_hides_what_the_user_may_not_read(self):
        new_test_user(self.env, 'pm_tour_user', groups='base.group_user')

        def button(records, default=None):
            records.env['ir.config_parameter'].sudo().create({'key': 'pm.tour.secret', 'value': 'x'})

        with patch.object(type(self.partner), 'copy', button):
            self._tour('preview_mode_no_access', login='pm_tour_user')

    def test_copy_uses_the_currency_decimals(self):
        currency = self.env['res.currency'].create({'name': 'PMD', 'symbol': 'PMD', 'rounding': 0.001})
        self.env.ref('base.user_admin').company_id.currency_id = currency
        # A journal needs Accounting; only its display matters here, so the payload is given.
        payload = {
            'show': True, 'changes': [], 'emails': [], 'warnings': [], 'incomplete': False, 'summary': '', 'sections': [],
            'journal': [{'move': 'PM/1', 'balanced': True, 'lines': [
                {'account': 'Cash', 'debit': 12.345, 'credit': 0}, {'account': 'Sales', 'debit': 0, 'credit': 12.345}]}],
        }
        with patch('odoo.addons.preview_mode.controllers.main.build_preview', return_value=payload):
            self._tour('preview_mode_copy_decimals')
