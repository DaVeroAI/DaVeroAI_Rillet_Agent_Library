# Running the agents on Rillet

The library connects to Rillet through the public API (v4). Rillet can be the **general ledger only** (billing in Maxio, Tabs or Zenskar) or **ledger and billing** (contracts, invoices, usage, cash matching all in Rillet). Switch it on per client in the config (see `config/rillet_client.example.json`):

```json
"systems": {"ledger": "rillet", "billing": "rillet", "payables": "rillet", "p2p": "jobscope"},
"rillet": {"enabled": true, "environment": "sandbox", "api_version": "4", ...}
```

Set `RILLET_API_KEY` in the environment. Keys are created under Rillet's Organization Settings, API access, once Rillet has enabled API access for the account. Start in `sandbox` (100 requests a minute); move to `production` (600 a minute) only after the replay tests pass on the client's data.

## What the connector does on every call

| Convention (from Rillet's Getting Started guide) | How the client handles it |
|---|---|
| Bearer API key | `Authorization: Bearer $RILLET_API_KEY` |
| API version header (the default changes on 2026-08-01) | Always sends `X-Rillet-API-Version: 4` (configurable) |
| Keyset pagination, cursors expire after 2 hours | `paginate()` follows `pagination.next_cursor`, 100 per page |
| Rate limits, HTTP 429 | Waits for `Retry-After`, otherwise exponential backoff with jitter |
| `Idempotency-Key` on POST, kept 24 hours | Derived from the business content, so a re-approved proposal cannot post twice |
| RFC 9457 problem details | Raised as `RilletAPIError` with `title` and `detail` |
| Money as `{"amount": "decimal string", "currency": "ISO"}` | `money()` and `amount_of()` helpers |

## Agent by agent

| # | Agent | Rillet endpoints | Notes |
|---|---|---|---|
| 1 | Contract-to-order intake | `GET/POST /customers`, `POST /draft-contracts` | New deals become **draft** contracts. Rillet's contract approval still applies. External reference stops duplicates. |
| 2 | Usage reconciler | `GET /contracts`, `GET/PATCH /contract-items/{id}/usage` | Sends raw quantities. Rillet prices them with the contract's tiers. |
| 3 | Invoice triage | `GET /invoices`, `PATCH /invoices/{id}/metadata` | "Hold" is an invoice metadata flag (Rillet has no hold status). |
| 4 | Cash application | `GET /bank-transactions`, `POST /bank-transactions/reconcile/transactions` | Matches each receipt to one or more invoices. Bank fees are booked by Rillet's reconciliation adjustment. |
| 5 | Collections | `GET /invoices`, invoice metadata for promises to pay | Emails still go out through the client's mail system after approval. |
| 6 | Revenue edge cases | `POST /contracts/{id}/amendments/preview`, `POST /contracts/{id}/amendments` | Rillet calculates revenue itself. The agent reviews amendments (triggered by the CONTRACT webhook) instead of recomputing them. |
| 7 | Planned PO | n/a | Jobscope (no POs in Rillet). |
| 8 | Three-way match | `GET /bills`, `PUT /bills/{id}`, `PATCH /bills/{id}/metadata` | POs and receipts come from Jobscope or Ramp. Rillet bill lines carry amounts, so matching is on value. |
| 9 | Vendor onboarding | `GET/POST /vendors` | Rillet holds no vendor bank details and has no TIN check. Those stay with the payment platform. |
| 10 | Spend accruals | `POST /journal-entries` with `reversal_date` | Rillet reverses the accrual on day 1 of the next month. |
| 11 | Subledger reconciler | `GET /reports/trial-balance` | Only when billing is outside Rillet. Skipped automatically when Rillet bills. |
| 12 | Recurring entries | `GET /prepaid-expenses`, `GET /capitalized-commissions` | Rillet posts these schedules itself. The agent reviews them and never posts them again. Manual items (payroll accrual) come from `rillet.manual_schedules`. |
| 13 | Close readiness | `GET /close-checklists/{YYYY-MM}/tasks`, `GET /books/periods` | Reads Rillet's own checklist. |
| 14 | Flux explainer | `GET /reports/trial-balance`, `GET /budgets/{id}/entries`, `GET /bills`, ARR waterfall | Revenue drivers from the ARR waterfall; expense drivers from bills by vendor. |
| 15 | Reporting pack | `GET /reports/trial-balance`, `GET /reports/arr-waterfall` | Ties revenue back to the trial balance. |
| 16 | Board-ready presentation | `GET /reports/trial-balance`, `GET /budgets/{id}/entries`, ARR waterfall, `GET /close-checklists/{YYYY-MM}/tasks` | Builds on Rillet reporting and Aura board summaries. Adds outside data (CRM, payroll headcount), KPI traceability, restatement checks and the PowerPoint deck. |
| 17 | Multi-ERP bridge | `POST /journal-entries` into the entity's subsidiary; `GET /reports/trial-balance` for intercompany | Each outside entity needs a Rillet subsidiary in its local currency (add it to `rillet.subsidiaries`). Rillet then translates (average and closing rates, CTA) and eliminates. |
| 18 | Payroll close | `GET /reports/trial-balance` (clearing, PTO, bonus balances), `POST /journal-entries` with `reversal_date` | Rillet's payroll integration posts the runs. The agent never posts them again; it accrues the stub period, bonus and PTO. |

Webhooks (`davero/adapters/rillet/webhooks.py`) verify `X-Rillet-Signature` as documented: HMAC-SHA256 over `timestamp.id.entity.event.body`, keyed with the base64-decoded endpoint token. They then queue the matching agents (for example INVOICE CREATED runs agent 3). A 2xx must go back within 30 seconds, so queue the run instead of running it inline.

## Set up in the client's Rillet before going live

1. Ask Rillet to enable API access. Create a sandbox key first.
2. Create the invoice, customer and bill **metadata definitions** listed under `rillet.metadata`. Metadata writes fail with HTTP 400 if a key is not defined.
3. Create an external reference type for DaveroAI (`rillet.external_reference_type`, default `davero`).
4. Fill the subsidiary, product and account mappings in the client config.
5. Register a webhook endpoint (`POST /webhook-endpoints`) and store the returned token in a secrets manager. It is shown only once.

## Confirm in the sandbox (assumptions in the code)

The public reference does not settle these points. Run `tests/test_rillet_sandbox.py` with a sandbox key and adjust the config:

- **Sign of credit-normal ending balances** in the trial balance (`rillet.credit_balances_negative`).
- **Recurring prices:** whether `price.amount` on a `FIXED_RECURRING` item is per billing interval (assumed) or per month.
- **ARR waterfall rows:** whether they return `total` or `totals` (both are handled).
- **Large accounts:** for clients with many bills, the expense-driver scan reads all unpaid and paid bills. Narrow it once the volume is known.

## MCP

Rillet's MCP server (`https://api.rillet.com/mcp`, OAuth or API key) exposes the same features as the API. Use it for interactive work: discovery calls, demos in Claude, and letting an Agent Builder explore a client's books. The agents themselves use the API for its test environment, idempotency, predictable responses and the DaveroAI approval and audit trail.
