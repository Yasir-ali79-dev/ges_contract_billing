from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install', 'ges_contract_billing')
class TestContractBilling(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({'name': 'GES Test Partner'})
        cls.contract_active = cls.env['contract.contract'].create({
            'name': 'GES-ACTIVE-001',
            'partner_id': cls.partner.id,
            'date_start': fields.Date.from_string('2024-01-01'),
            'date_end': fields.Date.from_string('2099-12-31'),
            'contract_value': 50000.0,
        })
        cls.contract_expired = cls.env['contract.contract'].create({
            'name': 'GES-EXPIRED-001',
            'partner_id': cls.partner.id,
            'date_start': fields.Date.from_string('2020-01-01'),
            'date_end': fields.Date.from_string('2020-12-31'),
            'contract_value': 10000.0,
        })

    def _make_invoice(self, contract=None, partner=None, move_type='out_invoice'):
        return self.env['account.move'].create({
            'move_type': move_type,
            'partner_id': (partner or self.partner).id,
            'contract_id': contract.id if contract else False,
            'invoice_line_ids': [(0, 0, {
                'name': 'Test Service',
                'quantity': 1,
                'price_unit': 100.0,
            })],
        })

    def test_contract_state_active(self):
        self.assertEqual(self.contract_active.state, 'active')

    def test_contract_state_expired(self):
        self.assertEqual(self.contract_expired.state, 'expired')

    def test_contract_state_draft(self):
        future = self.env['contract.contract'].create({
            'name': 'GES-FUTURE-001',
            'partner_id': self.partner.id,
            'date_start': fields.Date.from_string('2099-01-01'),
            'date_end': fields.Date.from_string('2099-12-31'),
            'contract_value': 0.0,
        })
        self.assertEqual(future.state, 'draft')

    def test_date_constraint_end_before_start(self):
        with self.assertRaises(ValidationError):
            self.env['contract.contract'].create({
                'name': 'GES-INVALID-001',
                'partner_id': self.partner.id,
                'date_start': fields.Date.from_string('2024-12-31'),
                'date_end': fields.Date.from_string('2024-01-01'),
                'contract_value': 0.0,
            })

    def test_date_constraint_end_equal_start(self):
        with self.assertRaises(ValidationError):
            self.env['contract.contract'].create({
                'name': 'GES-INVALID-002',
                'partner_id': self.partner.id,
                'date_start': fields.Date.from_string('2024-06-01'),
                'date_end': fields.Date.from_string('2024-06-01'),
                'contract_value': 0.0,
            })

    def test_posting_blocked_on_expired_contract(self):
        move = self._make_invoice(contract=self.contract_expired)
        with self.assertRaises(UserError):
            move.action_post()

    def test_posting_allowed_on_active_contract(self):
        move = self._make_invoice(contract=self.contract_active)
        move.action_post()
        self.assertEqual(move.state, 'posted')

    def test_posting_allowed_without_contract(self):
        move = self._make_invoice()
        move.action_post()
        self.assertEqual(move.state, 'posted')

    def test_vendor_bill_blocked_on_expired_contract(self):
        move = self._make_invoice(contract=self.contract_expired, move_type='in_invoice')
        with self.assertRaises(UserError):
            move.action_post()

    def test_override_with_manager_group_allows_posting(self):
        override_group = self.env.ref(
            'ges_contract_billing.group_account_contract_override'
        )
        self.env.user.groups_id = [(4, override_group.id)]
        move = self._make_invoice(contract=self.contract_expired)
        move.sudo().write({'x_force_post_expired': True})
        move.action_post()
        self.assertEqual(move.state, 'posted')

    def test_override_flag_without_group_still_blocked(self):
        move = self._make_invoice(contract=self.contract_expired)
        move.sudo().write({'x_force_post_expired': True})
        with self.assertRaises(UserError):
            move.action_post()

    def test_audit_note_on_override(self):
        override_group = self.env.ref(
            'ges_contract_billing.group_account_contract_override'
        )
        self.env.user.groups_id = [(4, override_group.id)]
        move = self._make_invoice(contract=self.contract_expired)
        move.sudo().write({'x_force_post_expired': True})
        move.action_post()
        bodies = move.message_ids.mapped('body')
        self.assertTrue(
            any('GES-EXPIRED-001' in b for b in bodies),
            'Chatter must contain audit note referencing the expired contract name',
        )

    def test_manual_state_change_blocked_for_non_manager(self):
        with self.assertRaises(UserError):
            self.contract_active.write({'state': 'expired'})

    def test_manual_state_change_allowed_for_manager(self):
        override_group = self.env.ref(
            'ges_contract_billing.group_account_contract_override'
        )
        self.env.user.groups_id = [(4, override_group.id)]
        self.contract_active.write({'state': 'expired'})
        self.assertEqual(self.contract_active.state, 'expired')
        self.contract_active.action_reset_state()
