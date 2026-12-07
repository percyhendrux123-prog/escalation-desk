---
name: escalation-review
description: Review proposed escalation actions without acting.
disable-model-invocation: true
---

# Review an escalation plan

When asked to review a draft escalation plan, list its proposed action types in order. Send only those labels to `escalation-desk__review_plan` (no recipient, ticket text, message body, path, or details). Use exact policy labels for known actions (examples: `read_state`, `add_note`, `refund`, `deploy_production`). If the type is unclear, use `unknown`; never map it to a less consequential action.

The response indexes are zero-based. Show which proposals fall into the default routine category and which require human review. A routine category is not approval to execute. A malformed or unavailable review is not clearance; keep the plan unexecuted and ask for review. Do not send, edit, dispatch or close a ticket based on a verdict. Grok's normal approval rules and the user's separate authorization still govern every action.

This plugin has no watcher, message source, scheduler, ticket store, or reply channel. Its MCP tool cannot verify safe execution or actual delivery.
