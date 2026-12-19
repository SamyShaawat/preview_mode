import json

from odoo.exceptions import AccessError
from odoo.tests.common import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestController(HttpCase):

    def make_jsonrpc_request(self, route, params):
        # PORT: Odoo 16 has no make_jsonrpc_request on HttpCase; 17+ has.
        response = self.url_open(route, data=json.dumps({'jsonrpc': '2.0', 'method': 'call', 'params': params}),
                                 headers={'Content-Type': 'application/json'})
        body = response.json()
        if 'error' in body:
            raise Exception(body['error'])
        return body['result']

    def test_created_endpoint_returns_and_clears(self):
        admin = self.env.ref('base.user_admin')
        self.env['res.partner'].with_user(admin).with_context(preview_mode_token='t1').create({'name': 'Real run'})
        self.authenticate('admin', 'admin')
        first = self.make_jsonrpc_request('/preview_mode/created', {'token': 't1'})
        self.assertEqual(len(first), 1, first)
        self.assertEqual(first[0]['model'], 'res.partner')
        self.assertEqual(first[0]['name'], 'Real run')
        self.assertEqual(self.make_jsonrpc_request('/preview_mode/created', {'token': 't1'}), [])

    def test_created_endpoint_skips_child_lines(self):
        admin = self.env.ref('base.user_admin')
        partner = self.env['res.partner'].with_user(admin).with_context(preview_mode_token='t9').create({'name': 'P'})
        self.env['res.partner.bank'].with_user(admin).with_context(preview_mode_token='t9').create({
            'partner_id': partner.id, 'acc_number': '123456'})
        self.authenticate('admin', 'admin')
        models = [r['model'] for r in self.make_jsonrpc_request('/preview_mode/created', {'token': 't9'})]
        self.assertEqual(models, ['res.partner'])

    def test_run_route_returns_payload(self):
        partner = self.env['res.partner'].create({'name': 'Route Co'})
        self.authenticate('admin', 'admin')
        payload = self.make_jsonrpc_request('/preview_mode/run', {
            'model': 'res.partner', 'method': 'copy', 'res_ids': [partner.id],
            'args': [], 'kwargs': {}, 'label': 'Duplicate'})
        self.assertTrue(payload['changes'], payload)
        self.assertEqual(payload['changes'][0]['kind'], 'new')
        self.assertEqual(self.env['res.partner'].search_count([('name', 'like', 'Route Co')]), 1)

    def test_run_route_previews_field_write(self):
        # A status bar click is previewed as a plain `write` of the field.
        partner = self.env['res.partner'].create({'name': 'Before Co'})
        self.authenticate('admin', 'admin')
        payload = self.make_jsonrpc_request('/preview_mode/run', {
            'model': 'res.partner', 'method': 'write', 'res_ids': [partner.id],
            'args': [{'name': 'After Co'}], 'kwargs': {}, 'label': 'After'})
        self.assertTrue(payload['show'], payload)
        fields = payload['changes'][0]['fields']
        self.assertEqual((fields[0]['old'], fields[0]['new']), ('Before Co', 'After Co'))
        self.assertEqual(partner.name, 'Before Co')

    def test_sudo_create_returned_when_the_user_may_read_it(self):
        # Odoo creates an invoice from a sales order through sudo.
        user = new_test_user(self.env, 'preview_sudo', password='preview_sudo', groups='base.group_user')
        env = self.env(user=user, context={'preview_mode_token': 't2'})
        env['res.partner'].sudo().create({'name': 'Made by sudo'})
        env['ir.config_parameter'].sudo().create({'key': 'preview_mode.sudo_secret', 'value': 'x'})
        rows = self.env['preview.mode.created'].search([('token', '=', 't2')])
        self.assertNotIn('preview_mode.sudo_secret', str(rows.read()), 'the user can read these rows')
        self.authenticate('preview_sudo', 'preview_sudo')
        result = self.make_jsonrpc_request('/preview_mode/created', {'token': 't2'})
        self.assertEqual([r['name'] for r in result], ['Made by sudo'])

    def test_record_without_a_name_not_returned(self):
        # Its display name is only "model,id", like a partial reconcile of Accounting.
        admin = self.env.ref('base.user_admin')
        partner = self.env['res.partner'].with_user(admin).with_context(preview_mode_token='t4').create({'name': 'P'})
        self.authenticate('admin', 'admin')
        # PORT: the display name of a contact is stored on Odoo 16; 17+ computes it when read.
        partner.display_name = 'res.partner,%s' % partner.id
        self.assertEqual(self.make_jsonrpc_request('/preview_mode/created', {'token': 't4'}), [])

    def test_lines_of_a_new_delivery_not_returned(self):
        if 'stock.picking' not in self.env:
            self.skipTest('needs stock')
        admin = self.env.ref('base.user_admin')
        env = self.env(user=admin, context={'preview_mode_token': 't6'})
        picking_type = env['stock.picking.type'].search([('code', '=', 'outgoing')], limit=1)
        picking = env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'location_id': picking_type.default_location_src_id.id,
            'location_dest_id': env.ref('stock.stock_location_customers').id})
        product = self.env['product.product'].create({'name': 'Toast product'})
        env['stock.move.line'].create({
            'picking_id': picking.id, 'product_id': product.id,
            'location_id': picking.location_id.id, 'location_dest_id': picking.location_dest_id.id})
        self.assertIn('stock.move.line', self.env['preview.mode.created'].search([('token', '=', 't6')]).mapped('model'))
        self.authenticate('admin', 'admin')
        models = [r['model'] for r in self.make_jsonrpc_request('/preview_mode/created', {'token': 't6'})]
        self.assertEqual(models, ['stock.picking'])

    def test_name_is_the_one_after_the_click(self):
        admin = self.env.ref('base.user_admin')
        partner = self.env['res.partner'].with_user(admin).with_context(preview_mode_token='t5').create({'name': 'Draft'})
        partner.name = 'Final'
        self.authenticate('admin', 'admin')
        result = self.make_jsonrpc_request('/preview_mode/created', {'token': 't5'})
        self.assertEqual([r['name'] for r in result], ['Final'])

    def test_unreadable_record_not_returned(self):
        user = new_test_user(self.env, 'preview_reader', password='preview_reader', groups='base.group_user')
        param = self.env['ir.config_parameter'].create({'key': 'preview_mode.secret', 'value': 'x'})
        Created = self.env['preview.mode.created'].with_user(user)
        Created.create({'token': 't3', 'model': 'ir.config_parameter', 'res_id': param.id})
        Created.create({'token': 't3', 'model': 'res.partner', 'res_id': user.partner_id.id})
        self.authenticate('preview_reader', 'preview_reader')
        result = self.make_jsonrpc_request('/preview_mode/created', {'token': 't3'})
        self.assertEqual([r['name'] for r in result], [user.partner_id.name])
        self.assertFalse(self.env['preview.mode.created'].search([('token', '=', 't3')]))

    def _two_users_with_rows(self, token):
        user_a = new_test_user(self.env, 'preview_iso_a', password='preview_iso_a', groups='base.group_user')
        user_b = new_test_user(self.env, 'preview_iso_b', password='preview_iso_b', groups='base.group_user')
        self.env['preview.mode.created'].with_user(user_a).create({
            'token': token, 'model': 'res.partner', 'res_id': user_a.partner_id.id})
        # sudo only in the test, to see the rows regardless of ACL.
        rows_a = self.env['preview.mode.created'].sudo().search([('token', '=', token)])
        self.assertEqual(len(rows_a), 1)
        return user_a, user_b, rows_a

    def test_other_user_gets_nothing_and_deletes_nothing(self):
        user_a, user_b, rows_a = self._two_users_with_rows('iso1')
        self.authenticate('preview_iso_b', 'preview_iso_b')
        self.assertEqual(self.make_jsonrpc_request('/preview_mode/created', {'token': 'iso1'}), [])
        self.assertEqual(len(rows_a.exists()), 1)

    def test_other_user_cannot_read_rows_via_orm(self):
        user_a, user_b, rows_a = self._two_users_with_rows('iso2')
        Created = self.env['preview.mode.created'].with_user(user_b)
        self.assertFalse(Created.search([('token', '=', 'iso2')]))
        with self.assertRaises(AccessError):
            Created.browse(rows_a.ids).read(['res_id'])
        with self.assertRaises(AccessError):
            Created.browse(rows_a.ids).unlink()
        with self.assertRaises(AccessError):
            Created.browse(rows_a.ids).write({'res_id': 1})
        self.assertEqual(rows_a.res_id, user_a.partner_id.id)

    def test_owner_gets_own_records_and_rows_removed(self):
        user_a, user_b, rows_a = self._two_users_with_rows('iso3')
        self.authenticate('preview_iso_a', 'preview_iso_a')
        result = self.make_jsonrpc_request('/preview_mode/created', {'token': 'iso3'})
        self.assertEqual([r['name'] for r in result], [user_a.partner_id.name])
        self.assertFalse(rows_a.exists())

    def test_kill_switch_hides_the_toggle_in_session_info(self):
        self.env.ref('base.user_admin').preview_mode_enabled = True
        self.authenticate('admin', 'admin')
        info = self.make_jsonrpc_request('/web/session/get_session_info', {})
        self.assertTrue(info['preview_mode_enabled'])
        self.assertTrue(info['preview_mode_available'])
        self.env['ir.config_parameter'].set_param('preview_mode.enabled', 'False')
        info = self.make_jsonrpc_request('/web/session/get_session_info', {})
        self.assertFalse(info['preview_mode_enabled'])
        self.assertFalse(info['preview_mode_available'])

    def test_session_has_company_currency(self):
        # The journal table in the popup formats its totals with the company currency.
        self.authenticate('admin', 'admin')
        info = self.make_jsonrpc_request('/web/session/get_session_info', {})
        companies = info['user_companies']['allowed_companies']
        company = self.env.ref('base.user_admin').company_id
        self.assertEqual(companies[str(company.id)]['currency_id'], company.currency_id.id)
