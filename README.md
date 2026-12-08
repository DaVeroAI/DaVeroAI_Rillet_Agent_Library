# DaveroAI Agent Library v0.1

These are 18 starter finance agents built around **Rillet** (the general ledger) and **Maxio, Tabs or Zenskar** (billing and AR), with **Jobscope or Ramp** for purchasing, payroll from **Rippling, Gusto, ADP or Deel**, and entities still on **NetSuite, QuickBooks, Xero or Sage Intacct**. This is a working sandbox: every agent runs end to end on sample data for a fictional company, Acme Analytics. Each agent passes its actions through the same control plane, which handles approvals, autonomy tiers, segregation of duties, the kill switch and the audit log.

| # | Agent | Family | Default tier |
|---|---|---|---|
| 1 | Contract-to-order intake | Order-to-cash | 1 draft |
| 2 | Usage and credit reconciler | Order-to-cash | 1 draft |
| 3 | Invoice exception triage | Order-to-cash | 1 (demo: 2) |
| 4 | Cash application matcher | Order-to-cash | 1 (demo: 2) |
| 5 | Collections and promise-to-pay | Order-to-cash | 1 draft |
| 6 | Revenue edge-case handler | Order-to-cash | 3 never autonomous |
| 7 | Planned PO agent | Procure-to-pay | 1 draft |
| 8 | Three-way match | Procure-to-pay | 1 (demo: 2) |
| 9 | Vendor onboarding and master data | Procure-to-pay | 1; bank changes need 2 people |
| 10 | Spend accrual builder | Procure-to-pay | 1 draft |
| 11 | Intercompany and subledger reconciler | Record-to-report | 1 draft |
| 12 | Accruals and recurring entries | Record-to-report | 1 (demo: 2) |
| 13 | Close readiness monitor | Record-to-report | 0 read |
| 14 | Flux and variance explainer | Record-to-report | 0 read |
| 15 | Last-mile reporting pack | Record-to-report | 1 draft |
| 16 | Board-ready presentation | Record-to-report | 1 draft |
| 17 | Multi-ERP consolidation bridge | Record-to-report | 1 draft |
| 18 | Payroll close and accruals | Record-to-report | 1 draft |

**New here? Follow the step-by-step [Rillet Agents Setup Guide](docs/DaveroAI%20Rillet%20Agents%20Setup%20Guide.docx) (Word).**

## Rillet native vs DaVeroAI agents (all 18)

Rillet already automates a lot inside the ledger. Each DaVeroAI agent adds data Rillet does not hold, client-specific policy, or a human checkpoint, and never re-posts what Rillet posts itself. Based on Rillet's public product pages and docs as of December 2026; confirm in the client's account before scoping.

| # | Agent | Rillet already does | The agent adds |
|---|---|---|---|
| 1 | Contract-to-order intake | Aura AI reads uploaded contracts and builds contract, billing and revenue schedules; contract approval | Starts from the CRM closed-won deal; checks contract vs CRM, discount policy and non-standard terms; creates the customer and a draft contract for approval |
| 2 | Usage and credit reconciler | Usage-based billing prices raw quantities with contract tiers | Cleans the usage feed first (duplicates, unknown customers, spikes, prepaid credit drawdowns); loads usage after approval |
| 3 | Invoice exception triage | Invoicing, approvals and audit logs | Checks draft invoices against contract, PO and tax rules; holds exceptions with a reason and releases them when fixed |
| 4 | Cash application matcher | Bank feeds and automated cash matching | Works the remainder: remittance emails, one receipt across invoices, short pays within bank-fee tolerance |
| 5 | Collections and promise-to-pay | AR aging; Aura Flows AR reminders | Contact policy, tailored emails after approval, promises to pay and follow-up when broken |
| 6 | Revenue edge-case handler | Automated ASC 606 analysis; revenue on amendments calculated natively | Reviews amendments instead of recomputing; flags judgement calls with a memo; never autonomous |
| 7 | Planned PO agent | No purchase orders in Rillet | Draft POs from Jobscope or Ramp planned orders with vendor, price and approval-limit checks |
| 8 | Three-way match | Bills with AI bill reader; coexists with the client's AP tool | Matches bills to POs and receipts from Jobscope or Ramp on value; codes or holds with a note |
| 9 | Vendor onboarding and master data | Vendor records | TIN check, duplicate detection; bank changes need a call-back and two approvers |
| 10 | Spend accrual builder | Continuous Close Accruals from history, with rationale | Adds received-not-billed from PO receipts and flags irregular vendors; auto-reversing entries |
| 11 | Intercompany and subledger reconciler | Eliminations post with each entry; nothing to tie when Rillet bills | Ties Maxio, Tabs or Zenskar subledgers to the GL daily; explains differences; pairs intercompany |
| 12 | Accruals and recurring entries | Posts prepaid and capitalized-commission schedules itself | Reviews them and runs manual schedules; never re-posts Rillet's |
| 13 | Close readiness monitor | Close checklist and period status | Daily readiness score, blocked tasks, system checks, Slack nudges |
| 14 | Flux and variance explainer | Flux Analysis module; Aura variance commentary | Drivers from outside the GL (billing, vendor bills, budget owners); read-only |
| 15 | Last-mile reporting pack | Real-time GAAP, SaaS metrics, ARR waterfall, exportable charts | Monthly board, lender and investor pack with covenant tests, tie-out and CFO approval |
| 16 | Board-ready presentation | Budget vs actual, SaaS metrics; Aura drafts board summaries | PowerPoint deck in the client's format; outside KPIs with sources; restatement check; variance explanations; CFO approval |
| 17 | Multi-ERP consolidation bridge | Consolidates its own subsidiaries: eliminations, translation, CTA | Monthly import of entities still on NetSuite, QuickBooks, Xero or Sage Intacct: balanced, mapped, intercompany agreed |
| 18 | Payroll close and accruals | Rippling, Gusto, ADP, Paylocity, Justworks post one entry per pay run | Checks runs reached the books; unmapped departments; paid after termination; stub, bonus and PTO accruals |

Payroll register and outside-ERP adapters run on sample data in the sandbox; `davero/adapters/platforms.py` has the client adapters to complete (Rippling, Gusto, Deel; NetSuite, QuickBooks, Xero, Sage Intacct).

## Quick start

You need Python 3.10 or later. Without an API key the sandbox runs offline, using deterministic rules only. The sample data in `sample_data/` is generated by `tools/build_sample_data.py` the first time you run anything.

```bash
pip install -r requirements.txt          # pytest and python-pptx; anthropic is only needed for Claude mode
python -m davero list                    # agents and their tiers for this client
python -m davero run all                 # run all 18 agents on the sample data
python -m davero queue                   # proposals waiting for a person
python -m davero approve P-xxxxxxxx --as billing.specialist
python -m davero audit                   # outputs/audit_log.jsonl
python -m davero cards                   # writes cards/*.md and *.json (one agent card per agent)
python -m davero reset                   # back to the original sample data
python -m pytest                         # replay tests + Rillet adapter tests (55; 3 more run with a sandbox key)
```

**Claude mode:** run `pip install anthropic`, set `ANTHROPIC_API_KEY`, and set `DAVERO_MODEL` to the Claude model your account uses. Claude then reads contracts and remittances, using tool use with a forced tool choice so the output always matches a JSON schema. It also drafts collection emails, ASC 606 memos, flux commentary and the board-pack summary. All matching, maths and policy checks stay deterministic in code. To force rules-only mode, set `DAVERO_OFFLINE=1`.

## How it fits together

```
config/<client>.json      tiers, limits, approvers, policy thresholds  (layer 4: per client)
davero/agents/            18 agents; each has an AgentCard + execute()  (layer 3: library)
davero/core/llm.py        Claude for documents and drafting             (layer 2: shared skills)
davero/adapters/          base.py interfaces = common finance data model (layer 1)
                          mock.py = sandbox; rillet/ = live Rillet adapters;
                          platforms.py = Maxio, Tabs, Zenskar, Jobscope, Ramp skeletons
davero/core/control.py    control plane: tiers, approvals, SoD, kill switch, audit log
tests/test_agents.py      replay tests: the planted edge cases each agent must catch
```

An agent never writes to a system directly. It makes **proposals**, and the control plane decides what happens to each one:

- **Tier 0:** the proposal is reported only. Internal Slack notifications are always allowed.
- **Tier 1:** it is queued for a named approver.
- **Tier 2:** it is applied automatically if the action is on the agent's `auto_actions` list and stays within the client's `max_amount` and `min_confidence`. Otherwise it is queued.
- **Tier 3**, and any proposal marked `requires_second_approver`: it is always queued, and needs two different people when marked.

Approvals are refused for agents, for people not on the approver list, and for the same person approving twice. Setting `"paused": true` on one agent, or `"kill_switch_all": true` for all of them, stops agents at once.

## Running on Rillet

Live Rillet adapters (ledger, billing and AR, bank feed, payables, webhooks) are in `davero/adapters/rillet/`. Set `"rillet": {"enabled": true, ...}` in the client config and export `RILLET_API_KEY`. See [docs/RILLET.md](docs/RILLET.md) for the endpoint used by each agent, the setup inside Rillet, and the points to confirm in the sandbox. Tests run against an in-memory fake Rillet (`tests/fake_rillet.py`). Read-only smoke tests run against the real sandbox when a key is set (`tests/test_rillet_sandbox.py`).

## Taking an agent to a client

1. Copy `config/demo_client.json`, then set the client's systems, approvers, limits and policies. Start every agent at tier 1.
2. Implement the adapter methods the agent uses (see `platforms.py`) against the client's sandbox.
3. Replace the sample data in the agent's replay tests with anonymised history from the client, and pass them.
4. Run in shadow mode for one cycle, then live at tier 1. Promote to tier 2 only after two clean cycles at 95% or more accepted without edits.

## Notes and limits

- All sample data is invented. The accounting logic, including ASC 606 modification rules, accrual estimates and cash-application tolerances, is a starting point. The client's controller or auditor must review it before production use.
- Rillet is connected (API v4). Maxio, Tabs, Zenskar, Jobscope and Ramp endpoints are still left out of `platforms.py`. Confirm them from each platform's partner documentation.
- Credentials belong in environment variables or a secrets manager, scoped to the actions on each agent card.
