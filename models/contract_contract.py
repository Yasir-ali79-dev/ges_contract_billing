from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class ContractContract(models.Model):
    _name = 'contract.contract'
    _description = 'Service Contract'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_end desc, id desc'
    _check_company_auto = True

    name = fields.Char(required=True, tracking=True)
    partner_id = fields.Many2one(
        'res.partner',
        string='Partner',
        required=True,
        tracking=True,
        check_company=True,
    )
    date_start = fields.Date(string='Start Date', required=True, tracking=True)
    date_end = fields.Date(string='End Date', required=True, tracking=True)
    state = fields.Selection(
        selection=[
            ('draft', 'Draft'),
            ('active', 'Active'),
            ('expired', 'Expired'),
        ],
        compute='_compute_state',
        store=True,
        readonly=False,
        tracking=True,
        copy=False,
    )
    state_forced = fields.Boolean(copy=False)
    currency_id = fields.Many2one(
        'res.currency',
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    contract_value = fields.Monetary(currency_field='currency_id', tracking=True)
    company_id = fields.Many2one(
        'res.company',
        required=True,
        default=lambda self: self.env.company,
    )

    @api.depends('date_start', 'date_end')
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for contract in self:
            if contract.state_forced:
                continue
            if not contract.date_start or not contract.date_end:
                contract.state = 'draft'
            elif contract.date_end < today:
                contract.state = 'expired'
            elif contract.date_start <= today:
                contract.state = 'active'
            else:
                contract.state = 'draft'

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for contract in self:
            if (
                contract.date_start
                and contract.date_end
                and contract.date_end <= contract.date_start
            ):
                raise ValidationError(
                    _('The end date of contract "%(name)s" must be after its start date.',
                      name=contract.name)
                )

    def write(self, vals):
        if 'state' in vals and not self.env.context.get('contract_state_auto'):
            if not self.env.su and not self.env.user.has_group(
                'ges_contract_billing.group_account_contract_override'
            ):
                raise UserError(
                    _('Only members of "Accounting Manager - Contract Override" '
                      'may change a contract state manually.')
                )
            vals = dict(vals, state_forced=True)
        return super().write(vals)

    def action_reset_state(self):
        self.with_context(contract_state_auto=True).write({'state_forced': False})
        self._compute_state()

    @api.model
    def _cron_update_state(self):
        today = fields.Date.context_today(self)
        to_expire = self.search([
            ('state_forced', '=', False),
            ('state', '!=', 'expired'),
            ('date_end', '<', today),
        ])
        to_expire.with_context(contract_state_auto=True).write({'state': 'expired'})
        to_activate = self.search([
            ('state_forced', '=', False),
            ('state', '=', 'draft'),
            ('date_start', '<=', today),
            ('date_end', '>=', today),
        ])
        to_activate.with_context(contract_state_auto=True).write({'state': 'active'})
