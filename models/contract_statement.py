from odoo import _, api, fields, models


class ContractContract(models.Model):
    _inherit = 'contract.contract'

    def action_print_statement(self):
        return self.env.ref(
            'ges_contract_billing.action_report_contract_statement'
        ).report_action(self)

    def _get_statement_moves(self):
        self.ensure_one()
        return self.env['account.move'].search([
            ('contract_id', '=', self.id),
            ('state', '=', 'posted'),
            ('move_type', 'in', ['out_invoice', 'out_refund', 'in_invoice', 'in_refund']),
        ], order='invoice_date asc, id asc')
