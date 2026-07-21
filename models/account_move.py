from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = 'account.move'

    contract_id = fields.Many2one(
        'contract.contract',
        string='Contract',
        check_company=True,
        copy=False,
        index=True,
        tracking=True,
    )
    x_force_post_expired = fields.Boolean(
        string='Force Post on Expired Contract',
        default=False,
        copy=False,
        groups='ges_contract_billing.group_account_contract_override',
    )

    @api.onchange('contract_id')
    def _onchange_contract_id(self):
        if not self.contract_id:
            return
        if not self.partner_id:
            self.partner_id = self.contract_id.partner_id
        elif self.partner_id != self.contract_id.partner_id:
            return {
                'warning': {
                    'title': _('Partner Mismatch'),
                    'message': _(
                        'The selected contract belongs to %(contract_partner)s, '
                        'but this document is addressed to %(move_partner)s. '
                        'The partner was not changed.',
                        contract_partner=self.contract_id.partner_id.display_name,
                        move_partner=self.partner_id.display_name,
                    ),
                }
            }

    def _post(self, soft=True):
        for move in self:
            contract = move.contract_id
            if not contract or contract.state != 'expired':
                continue
            if not move.is_invoice(include_receipts=True):
                continue
            force = move.sudo().x_force_post_expired
            if not force:
                raise UserError(
                    _('You cannot post "%(move)s": contract "%(contract)s" '
                      'expired on %(date)s. An Accounting Manager with contract '
                      'override rights can authorize this posting.',
                      move=move.display_name,
                      contract=contract.name,
                      date=contract.date_end)
                )
            if not self.env.su and not self.env.user.has_group(
                'ges_contract_billing.group_account_contract_override'
            ):
                raise UserError(
                    _('Only members of "Accounting Manager - Contract Override" '
                      'may force posting on the expired contract "%(contract)s".',
                      contract=contract.name)
                )
            move.message_post(
                body=_(
                    'Posting forced on expired contract "%(contract)s" '
                    '(ended %(date)s) by %(user)s.',
                    contract=contract.name,
                    date=contract.date_end,
                    user=self.env.user.name,
                )
            )
        return super()._post(soft=soft)
