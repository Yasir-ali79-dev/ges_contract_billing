from odoo import fields, models


class ContractReportLine(models.Model):
    _name = 'contract.report.line'
    _description = 'Contract P&L Report Line'
    _auto = False
    _order = 'contract_id'
    _rec_name = 'contract_id'

    contract_id = fields.Many2one('contract.contract', string='Contract', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Partner', readonly=True)
    total_invoiced = fields.Monetary(string='Total Invoiced', currency_field='currency_id', readonly=True)
    total_billed = fields.Monetary(string='Total Billed', currency_field='currency_id', readonly=True)
    net_margin = fields.Monetary(string='Net Margin', currency_field='currency_id', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)

    def init(self):
        self._cr.execute('DROP VIEW IF EXISTS contract_report_line')
        self._cr.execute("""
            CREATE VIEW contract_report_line AS (
                SELECT
                    c.id AS id,
                    c.id AS contract_id,
                    c.partner_id AS partner_id,
                    c.company_id AS company_id,
                    comp_cur.id AS currency_id,
                    COALESCE(SUM(
                        CASE WHEN am.move_type IN ('out_invoice', 'out_refund')
                        THEN aml.balance ELSE 0 END
                    ) * -1, 0) AS total_invoiced,
                    COALESCE(SUM(
                        CASE WHEN am.move_type IN ('in_invoice', 'in_refund')
                        THEN aml.balance ELSE 0 END
                    ), 0) AS total_billed,
                    COALESCE(SUM(
                        CASE WHEN am.move_type IN ('out_invoice', 'out_refund')
                        THEN aml.balance ELSE 0 END
                    ) * -1, 0) -
                    COALESCE(SUM(
                        CASE WHEN am.move_type IN ('in_invoice', 'in_refund')
                        THEN aml.balance ELSE 0 END
                    ), 0) AS net_margin
                FROM contract_contract c
                JOIN res_company comp ON comp.id = c.company_id
                JOIN res_currency comp_cur ON comp_cur.id = comp.currency_id
                LEFT JOIN account_move am ON am.contract_id = c.id
                    AND am.state = 'posted'
                    AND am.move_type IN ('out_invoice', 'out_refund', 'in_invoice', 'in_refund')
                LEFT JOIN account_move_line aml ON aml.move_id = am.id
                    AND aml.display_type = 'product'
                GROUP BY c.id, c.partner_id, c.company_id, comp_cur.id
            )
        """)
