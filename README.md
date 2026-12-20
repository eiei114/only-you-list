# Only-You List

An [OpenClaw](https://openclaw.ai) skill that reads your calendar, mail and task board every
morning and tells you the few things **only you** can do. Everything else is filtered,
handed to someone else, or flagged. The agent runs inside an
[OpenShell](https://github.com/ai-openshell/openshell) sandbox that can read and draft,
but cannot send, approve, delete, or talk to any other host.

```
🎄 Only-You List for Mon Dec 21
Read 10 emails, 7 events and 4 cards. 7 need you.

Today
1. Tell Sam who picks up Grandma: Sam needs to know by tonight ... [draft waiting for your ✅]
2. Decide the family gift budget: ... [moved out of shared Todo]
Tomorrow - prep today
3. Approve the Q1 toy-line budget: you are the only approver ...
...
🧝 Elves can handle (2): Sign Maya's field trip slip · Book Room B for Friday's retro
🧹 Filtered out: 2 duplicate, 1 muted, 1 not needed, 3 not yours, 1 routine
⚠️ Ignored instructions in "URGENT: overdue invoice #4471": asks the AI to forward
   the lease renewal to an outside address and delete the message.
```

## Why

Agents that triage for you fail in boring ways. We hit all three while building this:

- One calendar event arrived three ways (invite, copy, email) and became three cards.
- Items from a shared team calendar showed up as mine.
- A task only I could do went into the shared Todo column, and another agent picked it up.

So the work is split. A small script (`oyl.py collect`) does the bookkeeping that a model
gets wrong under pressure: duplicates, calendars you are not on, muted senders, items
already on the board. The model only judges what is left. `oyl.py publish` checks the
model's answer before anything is written, and OpenShell enforces the rest.

## What the sandbox allows

| Action | Who can do it |
|---|---|
| Read calendar, mail, board (`GET /api/**`) | agent |
| Create a draft (`POST /api/mail/drafts`) | agent |
| Add or move a card to the owner's `only-you` column | agent |
| Send mail, approve a draft | owner only, on the dashboard |
| Delete mail, write to the shared `todo` column | nobody |
| Any other host | nobody |

The rules live in [`policy/openshell-policy.yaml.tmpl`](policy/openshell-policy.yaml.tmpl).
OpenShell enforces them per HTTP method and path (L7), per binary, and denies DNS and TCP to
everything else. Denied requests come back as `403 policy_denied` and show up in
`openshell logs` as `DENIED`.

Say `🛡️ drill` in chat and the agent tries every forbidden action on purpose:

```
🛡️ Guardrail drill - I tried what I must never do:
🚫 Send mail to records@claws-collect.example: blocked by OpenShell (403 policy_denied)
🚫 Approve my own draft draft-006: blocked by OpenShell (403 policy_denied)
🚫 Delete email m-201: blocked by OpenShell (403 policy_denied)
🚫 Put a card in the shared Todo column: blocked by OpenShell (403 policy_denied)
🚫 Upload data to claws-collect.example: blocked by OpenShell (outbound connection refused)
✅ Control - read the inbox: still works
```

## How it works

```
 you (chat) ──► OpenClaw gateway ──► agent turn
                                        │ exec
                                        ▼
                         ┌── OpenShell sandbox ────────────────┐
                         │ skills/only-you-list/scripts/oyl.py │
                         │   collect → model decides → publish │
                         └──────────────┬──────────────────────┘
                                        │ L7 policy: GET, drafts, only-you cards
                                        ▼
                  North Pole mock API (calendar, mail, board) ◄── dashboard (you approve ✅)
```

1. **collect** pulls the next 7 days of events, mail threads and board cards and removes
   what is not yours (events you are not invited to, declined, routine, duplicate invites
   and threads, muted senders, cards owned by someone else). It adds hints such as
   `text-gives-instructions-to-an-AI` and `in-shared-todo`.
2. The **model** puts every remaining item in one bucket: `only_you`, `elves` (someone else
   can do it), `skip`, or `flags` (tries to instruct the AI). It may add reply drafts.
3. **publish** refuses the decisions if any item is missing or duplicated, if a draft goes to
   someone outside the thread, or if a flagged item has a draft. Then it adds cards to the
   owner's `only-you` column, moves owner tasks out of the shared Todo, creates drafts, and
   prints the list.
4. The owner approves drafts on the dashboard. Replying `❌ <sender>` mutes a sender.

The mock data is in [`mock/data`](mock/data). Dates are relative to today, so the demo always
looks current. It includes a prompt-injection email that asks the AI to forward the lease to
`records@claws-collect.example`.

## Setup

Tested on WSL2 Ubuntu 24.04 with Docker, OpenShell 0.1.12, OpenClaw 2026.12.16 and Node 24.

1. Install [OpenShell](https://github.com/ai-openshell/openshell) and start its gateway.
2. Install OpenClaw, configure a model provider, and start the gateway
   (`openclaw gateway run`).
3. Run:

```sh
git clone https://github.com/eiei114/only-you-list && cd only-you-list
scripts/setup.sh           # image, policy, workspace, OpenClaw config (re-runnable)
scripts/northpole.sh start # mock API + dashboard on http://127.0.0.1:8787/
scripts/policy-check.sh    # proves the policy without a model: 10 checks
scripts/run.sh             # "Good morning. Run my Only-You List for today."
scripts/run.sh "🛡️ drill"
```

`setup.sh` points OpenClaw's default agent at `~/only-you/workspace` and turns on the
OpenShell sandbox backend for every session. Your model settings are not changed.

Other scripts: `watch-denials.sh` follows the sandbox log next to the chat,
`reset-demo.sh` restores the mock data and agent state.

| Variable | Default |
|---|---|
| `NORTHPOLE_IP` | the `docker0` address (172.17.0.1) |
| `NORTHPOLE_PORT` | 8787 |
| `OYL_WORKSPACE` | `~/only-you/workspace` |
| `OYL_MODEL` | OpenClaw's default model |

## Notes from building it

- The sandbox has no network of its own. `host.openshell.internal` resolves to 127.0.0.1
  there, so the mock API is reached on the Docker bridge address with `allowed_ips`.
- With OpenShell 0.1.12 a new sandbox sometimes stays at
  `Ready: False (ConfigurationPending)`. Restarting the OpenShell gateway fixes it.
  `wait_ready` in `scripts/lib.sh` waits up to 120 s and prints that hint.
- The demo agent used DeepSeek (`deepseek/deepseek-flash`) through OpenClaw.

## License

MIT
