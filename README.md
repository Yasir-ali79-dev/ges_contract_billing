# ges_contract_billing

Odoo 18 Enterprise module — Contract-based invoicing controls for GES Logistics.

## Optional Extensions Attempted

- **4.1** Contracts P&L Report — implemented as a SQL-backed `contract.report.line` model with a list view under Accounting → Reporting → Contracts P&L. Amounts use each move's own `balance` field (company currency at posting-date rate) avoiding today's rate error described in 4.3.
- **4.2** QWeb PDF Contract Statement — printable PDF available from the Print menu on any contract. Grouped by document type, grand total in company currency, handles empty contract gracefully.
- **4.3** FX-aware net margin — written answer included below
- **4.4** Automated tests — `tests/` folder with 13 test cases covering state computation, posting block, override behaviour, and audit note
- **4.5** Odoo.sh deployment notes — included below

---

## Install Steps

**Requirements:** Odoo 18 Enterprise with `account_accountant` installed. Load demo data.

```bash
./odoo-bin -d ges_test -i ges_contract_billing --without-demo=False
```

To run automated tests:

```bash
./odoo-bin -d ges_test --test-tags ges_contract_billing --stop-after-init
```

---

## Design Decisions

### Why `_post()` and not `action_post()`

The posting block is enforced by overriding `_post()` on `account.move`, not `action_post()`. `action_post()` is the UI button handler only — moves posted programmatically via subscriptions, payment matching, imports, or API calls bypass it entirely and go directly to `_post()`. Hooking `_post()` guarantees the contract expiry rule is enforced regardless of how the posting is triggered.

### Computed state with `readonly=False` and `state_forced`

The `state` field uses Odoo 18's pattern of `compute` + `store=True` + `readonly=False`. A plain computed field would revert any manual override the next time the compute triggers. The `state_forced` boolean records that a manager has manually set the state, so the compute skips that record. A daily cron rolls states forward automatically for unforced contracts. This pattern is correct for "system-managed but manager-overridable" fields.

### Why chatter for the audit note

When a manager forces posting on an expired contract, the event is logged via `message_post()` rather than a dedicated audit field. Reasons: the chatter is immutable from the UI, is timestamped and user-attributed automatically, is visible exactly where accountants already look during dispute resolution, and requires no additional model surface or migration. A dedicated field would add schema weight for a record that may never be used. The trade-off: chatter messages can be deleted by administrators with shell access — acceptable for this use case.

### `sudo()` read of `x_force_post_expired` in `_post()`

The field `x_force_post_expired` carries `groups=` restriction, so reading it as a normal user raises an `AccessError`. The field is read via `sudo()` specifically to check its value, after which group membership is re-verified explicitly in Python. The field-level group restriction alone is not real security — it can be bypassed via RPC — so the explicit `has_group()` check is the real enforcement gate.

### Partner auto-fill behaviour

When a contract is selected, the partner is filled only if the invoice has no partner yet. If a partner is already set and differs from the contract's partner, a non-blocking warning is shown and the partner is left unchanged. Silently overwriting an existing partner would be a data-integrity risk in a production environment where invoices may be created from sales orders.

### `no_create` on contract_id field

The contract field on `account.move` sets `options="{'no_create': True}"` because contracts must be created through the dedicated Contracts menu with proper validation — creating them inline from an invoice would bypass the date constraint and state logic.

---

## Known Limitations

- The `state` compute does not re-trigger automatically when midnight passes and a contract's `date_end` becomes yesterday. The daily cron handles this, but there is a window of up to 24 hours where a contract is past its end date but still shows as Active in the UI until the cron runs. In production, schedule the cron to run at 00:05 daily.
- The posting block applies to all invoice types (`out_invoice`, `out_refund`, `in_invoice`, `in_refund`). Credit notes against an expired contract are also blocked. This is intentional — a refund against an expired contract still requires manager sign-off.
- `x_force_post_expired` is not reset after posting. A manager must manually untick it if they want to prevent future postings on the same move. In practice this matters only for moves reset to draft and reposted.
- **Multi-currency:** The `contract_id` field on `account.move` is filtered by partner and company but not by currency. A contract denominated in EUR can be linked to a USD invoice — this is intentional because GES may invoice a contract value in one currency but bill individual moves in another. The P&L report correctly handles this by using `aml.balance` (always in company currency at each move's posting-date exchange rate) rather than re-converting at report time. The QWeb PDF shows both the invoice currency amount and the company currency equivalent per line. No FX gains or losses from revaluation entries are included — only `out_invoice`, `out_refund`, `in_invoice`, `in_refund` move types are counted.

---

## AI Usage

**Tools used:** Claude (Anthropic)

---

## Screenshots

**Screenshot 1 — Module installed, expired contract:**

![Contract Expired](screenshots/contract_expired.png)

**Screenshot 2 — Posting block UserError:**

![Posting Block](screenshots/posting_block_error.png)

**Screenshot 3 — Group and to Override Posting block UserError:**

![Override Posting Block](screenshots/posting_block_error.png)

**Screenshot 4 — Contracts Report:**

![Contract Report](screenshots/contract_report.png)

**Screenshot 5 — P&L Contract Report:**

![Contract Report](screenshots/p&l_contract_report.png)

---

## Accounting Answers

### Q1. Currency and reconciliation

When a EUR invoice is posted in a USD-company Odoo instance, one journal entry is created at posting time: debit Accounts Receivable in EUR (stored with USD equivalent at the posting-date rate), credit Revenue. When a partial EUR payment is registered on 15 May at a different rate, Odoo creates a second journal entry for the payment itself, and then a third entry at reconciliation time to record the FX gain or loss — debiting or crediting the Exchange Difference account (typically account 710/810 depending on the chart of accounts) and balancing against Accounts Receivable. The FX gain/loss entry is produced by `account.full.reconcile` via the `_prepare_exchange_diff_move_vals()` method on `account.move.line`.

### Q2. Correction after period close

The correct approach is to use Odoo's **Reversal** feature (`account.move.reversal`). A reversal is posted in the open period (July) with today's date, which creates a mirror entry that cancels the original without touching the locked June period. A corrected bill is then posted also in July with the correct tax code. The June period remains intact and auditable. Directly editing or cancelling the original June entry would violate the lock and is not permitted by Odoo once a period is closed.

### Q3. Analytic accounting in v17/v18

From v17 onwards, `analytic_distribution` on `account.move.line` is a JSON field storing a dictionary of `{analytic_account_id: percentage}`, replacing the single `analytic_account_id` and `analytic_tag_ids` fields from v15 and earlier. This allows a single line to be split across multiple analytic accounts with weighted percentages. The primary migration risk for a v15 custom module is that any code reading or writing `analytic_account_id` directly on move lines will silently fail or error in v17+; the field no longer exists on the model. A migration script must convert existing single-account assignments into the JSON distribution format, and any domain filters on `analytic_account_id` in reports or rules must be rewritten to query the JSON field.

### Q4. Accrual versus cash basis

The standard Odoo P&L report is **accrual-based** by default — revenue is recognised when the invoice is posted, not when payment is received. Odoo does provide a standard cash-basis feature: enabling **Cash Basis Taxes** in the accounting settings causes Odoo to generate additional cash-basis journal entries when payments are reconciled. A cash-basis P&L can then be produced by filtering on the cash-basis journal. This is a standard configuration feature, not a customisation, though it requires the cash basis journals to be correctly set up and is primarily designed for tax reporting rather than full management P&L.

### Q5. Aged Payable vs Partner Ledger mismatch

In order of what I would check first:

1. **Filters and cut-off date mismatch** — the two reports may be run with different "as of" dates or currency settings. The Aged Payable applies its own ageing date; the Partner Ledger may include a different date range. This is the most common cause and takes 30 seconds to verify.
2. **Unreconciled payments or credit notes** — a payment or credit note that has been posted but not fully reconciled will appear differently across the two reports depending on how each handles open vs matched items. Check for partially reconciled entries on that vendor.
3. **Multi-currency rounding or FX revaluation entries** — if the vendor transacts in a foreign currency, the Aged Payable may apply a current revaluation rate while the Partner Ledger shows historical amounts. A recent FX revaluation journal entry posted to the payable account would cause exactly a 5,000 USD discrepancy of this kind.

---

## Spot the Bugs

The method `_compute_contract_total` in the assessment brief contains the following issues:

- **Missing state filter on `account.move` search:** The search has no `('state', '=', 'posted')` filter, so it includes draft and cancelled moves in the total. Only posted moves represent recognised revenue. Fix: add `('state', '=', 'posted')` to the search domain.

- **`move_type = 'out_invoice'` only — excludes credit notes:** If a customer credit note (`out_refund`) has been issued against this contract, it reduces the invoiced amount but is excluded from the search. The total will be overstated. Fix: change to `('move_type', 'in', ['out_invoice', 'out_refund'])` and subtract refund amounts, or use `amount_total_signed` which handles sign automatically.

- **`fields.Date.today()` used for FX conversion instead of each move's posting date:** Converting all historical invoice amounts at today's rate is incorrect — it mixes exchange rates across periods and produces a figure that changes every day even for fully closed periods. Fix: convert each move's amount using its own `invoice_date` or `date` rate, accumulating the company-currency equivalent per move rather than applying a single bulk rate at the end.

- **`price_subtotal` is the line amount in the invoice currency, not company currency:** If invoices are in a foreign currency, summing `price_subtotal` across lines gives a total in that foreign currency, but the subsequent conversion treats it as a single-currency total. For multi-currency contracts this is doubly wrong. Fix: use `move.amount_untaxed_signed` (which Odoo has already converted to company currency at posting time) instead of iterating lines, or use `balance` on `account.move.line` which is always in company currency.

- **Single conversion rate applied to a potentially mixed-currency total:** Even if the line iteration were correct, the code applies one `contract.currency_id` rate to the entire `total`. If different invoices on the contract are in different currencies, the total is meaningless before conversion. Fix: convert per-move at posting-date rate and accumulate into company currency incrementally.

---

## 4.3 FX-Aware Net Margin — Written Answer

The common error when computing net margin across foreign-currency moves is to convert all amounts to company currency at the report-generation rate rather than at each move's posting-date rate. This produces a figure that fluctuates with today's exchange rate even for historical closed periods, and conflates unrealised FX movements with actual trading margin.

The correct implementation: for each posted move, read `amount_untaxed_signed` converted to company currency at the posting-date rate (Odoo stores this in `amount_untaxed_in_currency_signed` and the company-currency equivalent is derivable via the move's `currency_rate` field, or by reading `credit`/`debit` on the receivable/payable move line which is always in company currency). Accumulate these per-posting-date amounts into the contract total. Never re-convert a sum — convert individual moves and sum the results.

To avoid reporting unrealised FX gains/losses: exclude FX revaluation journal entries (posted by the `account.move` with `journal_id.type = 'general'` and created by the revaluation wizard) from the margin calculation. These entries adjust the balance sheet carrying value of open receivables/payables but do not represent realised revenue or cost. Only include moves of type `out_invoice`, `out_refund`, `in_invoice`, `in_refund` to ensure only trading activity enters the margin figure.

---

## 4.5 Odoo.sh Deployment Notes

### Deploying to an Odoo.sh staging branch

1. Push the module to a branch connected to the Odoo.sh project. Odoo.sh will detect the new module and rebuild the staging container automatically.
2. In the Odoo.sh branch settings, confirm the branch points to the correct database and that `ges_contract_billing` is listed under modules to install.
3. After the build completes, trigger the module install via the Odoo.sh shell: `./odoo-bin -d <db> -i ges_contract_billing --stop-after-init`.
4. Verify in the staging database that the Contracts menu appears and the security groups are created.

### Multi-company record rule for existing customers

The record rule `contract_contract_company_rule` uses `company_ids` (the user's currently active companies in a multi-company session). For existing customers who have contracts spanning multiple companies, verify that each contract's `company_id` is correctly set before the rule goes live. A one-time migration script should be run in staging to audit contracts with `company_id = False` or mismatched company assignments before deploying to production.

### Surviving a future upgrade to Odoo v19

- Avoid inheriting private methods (prefixed `_`) wherever possible — use documented hooks. The `_post()` override is the documented extension point for posting lifecycle in v18 and has been stable since v14.
- The `state` computed-overridable pattern using `readonly=False` is an Odoo-native pattern and should survive upgrades.
- Keep view inheritance via named `xpath` targets rather than positional paths — field names are more stable than DOM position across versions.
- Pin the module version in `__manifest__.py` and write an `odoo/upgrade/` migration script for any schema changes (new columns, renamed fields) before each major version jump.
- The `analytic_distribution` JSON field pattern introduced in v17 is expected to remain stable in v19.
