# Enterprise Vendor Management

A governed vendor lifecycle: decide whether to buy, route risk, wait for a named person's approval, and prove the exit. Try the live template: [Enterprise Vendor Management on Grok Bot](https://x.ai/bot/WfiZCLR39n4_-HT2p9QuZ).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/demo/evm-walkthrough-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/demo/evm-walkthrough-light.svg">
    <img alt="Enterprise Vendor Management 3-step CLI walkthrough: intake, approval gate, and offboarding digest" src="docs/demo/evm-walkthrough-dark.svg" width="100%">
  </picture>
</p>

## Why this exists & expected results

Companies buy software faster than they track it. Enterprise Vendor Management puts one governed record and the same rules behind every vendor, so:

- **Fewer duplicate or unnecessary purchases.** Stage 1 checks an existing tool, an internal build, or an AI agent like Grok Bot before anything is bought.
- **Faster, consistent onboarding.** A script scores the same risk questions for every request and routes it to the approvers its tier requires.
- **Audit-ready offboarding with no zombie access.** Usage audits catch idle spend, and an exit cannot close until every recorded access is revoked with proof and a named approver signs.

## Architecture

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/architecture-light.svg">
    <img alt="4-stage vendor lifecycle with a fail-closed human approval gate" src="docs/architecture-dark.svg" width="100%">
  </picture>
</p>

## The lifecycle in four stages

| Stage | Question | Who decides | Main commands |
|---|---|---|---|
| 1. Do we even need a vendor? | Does an existing tool, an internal build, or an AI agent like Grok Bot already cover it? | A named owner: `skip`, `partly` or `buy` | `scripts.need_vendor` |
| 2. Onboard | What does it touch, which tier, who must sign? | Scripts route; named approvers decide | `scripts.run`, `scripts.tier`, `scripts.record_approval`, `scripts.ticket --close` |
| 3. Monitor usage and re-evaluate | Is it still used, still safe, still needed? | The business owner, at each review | `scripts.usage_audit`, `scripts.review` (asks the stage 1 question again) |
| 4. Offboard or replace with Grok Bot | Revoke, export, cancel, prove it | Owner opens; a named approver signs | `scripts.offboard`, `scripts.offboard_run` |

## Quickstart

```bash
make need SAMPLE=figma
make run SAMPLE=figma
python3 -m scripts.usage_audit
python3 -m scripts.offboard_run lumen
make eval
```

## Safety invariants

- **Dry run by default.** Research reads public pages. Nothing is sent unless you pass `--live` with `CURSOR_API_KEY` set.
- **A named human for anything irreversible.** The bot never approves, never signs, and never stores a bank detail, tax ID, SSN, password, or API key value. Silence is never a yes.
- **Packet-hash bound approvals.** Any edit to intake or the research pack clears prior sign-offs.
- **Real data stays out.** See [DATA-HANDLING.md](DATA-HANDLING.md).

## Production hooks & roadmap

- **Enterprise ITSM connectors:** Wire ticket creation and approvals directly into Jira or ServiceNow.
- **Dynamic tier routing:** Scale research model selection and intake questions automatically by risk tier.
- **Compliance extensions:** Add hash-chained immutable audit logs, live sanctions checks, and SIG/CAIQ tracking.

## Documentation

- [Reference](docs/reference.md)
- [Offboarding](docs/offboarding.md)
- [Data handling](DATA-HANDLING.md)
