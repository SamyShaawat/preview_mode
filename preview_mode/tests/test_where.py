from odoo.tests.common import TransactionCase, new_test_user, tagged

from ..models.recorder import ChangeRecorder
from ..models.where import _parent_field, candidates, find_path, kind_name, locate


@tagged('post_install', '-at_install')
class TestWhere(TransactionCase):
    # res.partner has no menu with only base/web installed (it comes with
    # contacts), so the menu tests use res.users (Settings › Users & Companies › Users).

    def test_where_uses_menu_path(self):
        path = locate(self.env, 'res.users')
        self.assertIn('›', path)
        self.assertTrue(path.endswith('Users'), path)

    def test_where_hides_inaccessible_menu(self):
        user = new_test_user(self.env, 'preview_where', groups='base.group_user')
        path = locate(self.env(user=user), 'res.users')
        self.assertEqual(path, self.env['res.users']._description)

    def test_where_falls_back_to_parent(self):
        self.assertEqual(locate(self.env, 'res.users.apikeys'), locate(self.env, 'res.users'))

    def test_where_never_names_the_menu_of_the_contact_the_record_is_for(self):
        # A bank account cannot outlive its contact, but "Contacts" is not where the user finds it.
        self.assertIsNone(_parent_field(self.env['res.partner.bank']))

    def test_where_reads_menus_that_run_a_server_action(self):
        # Like Inventory › Operations › Transfers: each menu runs code, so only the shared part is certain.
        model = 'res.users.log'
        self.assertIsNone(find_path(self.env, model))
        action = self.env['ir.actions.server'].create({
            'name': 'PM open', 'model_id': self.env['ir.model']._get(model).id, 'state': 'code', 'code': 'action = {}'})
        menu = self.env['ir.ui.menu'].create({'name': 'PM root'})
        folder = self.env['ir.ui.menu'].create({'name': 'Transfers', 'parent_id': menu.id})
        for name in ('Receipts', 'Deliveries'):
            self.env['ir.ui.menu'].create({
                'name': name, 'parent_id': folder.id, 'action': 'ir.actions.server,%d' % action.id})
        self.assertEqual(find_path(self.env, model), 'PM root › Transfers')

    def test_where_prefers_the_app_that_owns_the_model(self):
        # A bridge module can add a menu for sales orders to CRM: Sales is still where they live.
        action = self.env['ir.actions.act_window'].create({'name': 'PM Logs', 'res_model': 'res.users.log'})
        for sequence, (module, app) in enumerate((('pm_other', 'Other'), ('base', 'Owner'))):
            root = self.env['ir.ui.menu'].create({'name': app, 'sequence': sequence})
            self.env['ir.model.data'].create(
                {'module': module, 'name': 'pm_root', 'model': 'ir.ui.menu', 'res_id': root.id})
            self.env['ir.ui.menu'].create({
                'name': 'Logs', 'sequence': sequence, 'parent_id': root.id,
                'action': 'ir.actions.act_window,%d' % action.id})
        self.assertEqual(find_path(self.env, 'res.users.log'), 'Owner › Logs')

    def test_kind_is_named_in_the_language_of_the_user(self):
        self.env['res.lang']._activate_lang('fr_FR')
        self.env['ir.model']._get('res.partner').with_context(lang='fr_FR').name = 'Fiche contact'
        self.assertEqual(kind_name(self.env(context={'lang': 'fr_FR'}), 'res.partner'), 'Fiche contact')

    def test_where_picks_menu_whose_action_fits_the_record(self):
        root = self.env['ir.ui.menu'].create({'name': 'PM root'})
        for name, domain in (('Companies', "[('ref', '!=', False)]"), ('People', "[('ref', '=', False)]")):
            action = self.env['ir.actions.act_window'].create({'name': name, 'res_model': 'res.partner', 'domain': domain})
            self.env['ir.ui.menu'].create({'name': name, 'parent_id': root.id, 'action': '%s,%d' % (action._name, action.id)})
        company = self.env['res.partner'].create({'name': 'PM Co', 'ref': 'X'})
        person = self.env['res.partner'].create({'name': 'PM Joe'})
        # only the test menus, so installed apps do not change the answer
        cands = [c for c in candidates(self.env, 'res.partner') if c['path'].startswith('PM root')]
        self.assertEqual(locate(self.env, 'res.partner', company.id, cands), 'PM root › Companies')
        self.assertEqual(locate(self.env, 'res.partner', person.id, cands), 'PM root › People')

    def test_where_prefers_menu_whose_filter_picks_the_state(self):
        if 'notification_type' not in self.env['res.users']._fields:
            self.skipTest('needs the mail app (res.users.notification_type)')
        # The second menu's default filter tests a selection field the record matches, so it beats the first.
        root = self.env['ir.ui.menu'].create({'name': 'PM state root'})
        view = self.env['ir.ui.view'].create({
            'name': 'pm.users.search', 'model': 'res.users', 'type': 'search',
            'arch': '<search><filter name="pm_a" domain="[(\'notification_type\', \'=\', \'%s\')]"/></search>' % self.env.user.notification_type})
        for name, ctx in (('Plain', '{}'), ('Internal', "{'search_default_pm_a': 1}")):
            action = self.env['ir.actions.act_window'].create({
                'name': name, 'res_model': 'res.users', 'context': ctx, 'search_view_id': view.id})
            self.env['ir.ui.menu'].create({'name': name, 'parent_id': root.id, 'action': '%s,%d' % (action._name, action.id)})
        cands = [c for c in candidates(self.env, 'res.users') if c['path'].startswith('PM state root')]
        self.assertEqual(len(cands[1]['filters']), 1)
        self.assertEqual(locate(self.env, 'res.users', self.env.uid, cands), 'PM state root › Internal')

    def test_where_deleted_record_uses_its_values_from_before_the_delete(self):
        root = self.env['ir.ui.menu'].create({'name': 'PM del root'})
        for name, domain in (('Companies', "[('ref', '!=', False)]"), ('People', "[('ref', '=', False)]")):
            action = self.env['ir.actions.act_window'].create({'name': name, 'res_model': 'res.partner', 'domain': domain})
            self.env['ir.ui.menu'].create({'name': name, 'parent_id': root.id, 'action': '%s,%d' % (action._name, action.id)})
        cands = [c for c in candidates(self.env, 'res.partner') if c['path'].startswith('PM del root')]
        company = self.env['res.partner'].create({'name': 'PM Del Co', 'ref': 'X'})
        person = self.env['res.partner'].create({'name': 'PM Del Joe'})
        with ChangeRecorder() as recorder:
            (company | person).unlink()
        for partner, expected in ((company, 'PM del root › Companies'), (person, 'PM del root › People')):
            values = recorder.deleted_values[('res.partner', partner.id)]
            self.assertEqual(locate(self.env, 'res.partner', partner.id, cands, values), expected)

    def test_where_parent_is_only_a_cascade_parent(self):
        # A required many2one that is not a cascade parent (like the customer of an order) is no place to look.
        self.assertIsNone(_parent_field(self.env['res.country.state']))  # country_id: restrict
        self.assertEqual(_parent_field(self.env['res.users.apikeys']).name, 'user_id')
