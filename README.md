# escalation-desk

[![CI](https://github.com/percyhendrux123-prog/escalation-desk/actions/workflows/ci.yml/badge.svg)](https://github.com/percyhendrux123-prog/escalation-desk/actions/workflows/ci.yml)

- **What it does:** catches an agent's escalation, sends a holding line, works the ticket through a leased dispatcher, checks the actions the handler reports against a fail-closed approval gate, replies once and keeps the evidence.
- **Why it matters:** it is a standalone version of the loop I run for live agents. The night below was handled while the person was on a video call, with no one in a chat window.
- **Run it:** `python3 -m escalation_desk demo` (Python 3.9+, standard library, nothing to install).
- **Tests:** `python3 -m unittest` (30 tests). CI runs them and the demo on Linux (Python 3.9 to 3.13) and macOS (3.11 to 3.13).

> **Part of the seat**, a collection of Hermes plugins that work together: watch, decide, act, prove, hand off. This one covers **hand off**: a stuck agent gets an answer. [See the whole collection](https://github.com/percyhendrux123-prog#the-seat-a-collection-of-hermes-plugins).

When an agent gets stuck, someone has to answer. This is the loop that does it without a person sitting in a chat window.

I run two businesses and two client systems on a team of Hermes agents. Each client has their own agent on their own Mac. When a client's agent hits something it can't handle, it messages my operator agent. This repo is a clean, standalone version of the loop that takes it from there: catch the escalation, tell the person it landed, work the problem, check what the fix is allowed to do, reply once, and keep the evidence.

## A real night

At 6:31 PM a client's agent wrote in: the desktop chat app wasn't showing a usable window during an intake, so it was holding a launch post rather than guessing where to send it. The client was on a video call.

- 6:35 PM: the watcher saw the message and sent a holding line. A ticket opened.
- A worker picked up the ticket and checked the client's machine. The app was running, but its main window was closed. Nothing was broken.
- It didn't reopen the window, because that might have popped up on a screen share.
- 6:38 PM: one reply went out explaining what to click after the call. A note went into the agent's instructions, with a backup, so it can handle this on its own next time. The ticket closed with the window list and call state as evidence.

Nobody had a chat open. `python -m escalation_desk demo` replays a version of that night.

## How it works

```
 inbound messages ──> WATCHER ──> holding line (once)
                          │
                          └──> ticket (one per message, ever)
                                   │
                              DISPATCHER  (claims with a lease)
                                   │
                               handler  ──> reply + evidence + actions
                                   │
                                 GATE
                       ┌───────────┴───────────┐
                  all allowed              anything held
                       │                       │
              reply sent (once)          needs_human, no reply
              ticket done + evidence     that claims it's done
```

- **Watcher** (`Desk.watch_once`) reads new messages after a saved cursor. Only messages addressed to the operator (`Axiom, ...`, `Operator: ...`) escalate. Change the trigger to fit your setup.
- **Dispatcher** (`Desk.work_once`) claims a ticket inside a database transaction, so two workers can't take the same one. The claim is a lease. If a worker dies, the lease runs out and another worker retries the ticket. After three failed attempts it goes to a person.
- **Gate** (`gate.review`) sorts each action the handler wants to take. Reversible, private work runs on its own. Anything that moves money, deletes data, makes a new price or promise, contacts a stranger, or deploys to production waits for a human. An action the gate doesn't recognize also waits. It fails closed. The reply itself is always reviewed as `reply_in_thread`. Pass your own `policy` to `Desk` to change the list.

## What it promises

| Promise | How |
|---|---|
| One ticket per escalation | `UNIQUE` on the source message id |
| No double-texting | every send reserves an idempotency key first; a repeat send is a no-op |
| Holding line survives a crash before the send | every pass checks for it and the key keeps it to one |
| Crashed worker doesn't strand a ticket | lease expiry hands it to the next worker; the old one can no longer reply or close it |
| `done` means the reply was sent | a reply the channel refused, or one lost in a crash, sends the ticket to `needs_human` |
| No reported consequential action goes through | the gate holds it and the ticket goes to `needs_human` |
| An evidence trail | every state change is a row in `events`; closed tickets carry their evidence |

**Tradeoff, on purpose:** sends are at-most-once. If the process dies between reserving a send and the channel accepting it, that message is not retried. For client messaging I would rather miss one message than send it twice. A send the channel refused is logged as `send_failed`. A ticket whose reply may be missing goes to `needs_human`.

## Known limits

- **The gate reviews what the handler reports. It can't stop a handler that acts on its own.** If your handler has a payment tool and uses it, the desk finds out only if the handler lists the action. Give the handler tools that can't do the held things, and let a person do those.
- **Nobody is paged.** `needs_human` is a status in the database. Read `store.tickets()` and alert someone yourself.
- The trigger is a word at the start of a message, not proof of who sent it. Treat the ticket text as untrusted when you hand it to an agent.
- A holding line reserved just before a crash is not sent again and leaves no `send_failed` row.
- A line in the JSONL inbox that can't be read is skipped and counted in an `unreadable_messages` event. Message ids must be numbers that go up.
- The database holds message text. It is created for its owner only (`0600`), is not encrypted, and is never cleaned up. If it can't be written, nothing is sent.
- "Reversible, private work" is the list in `gate.py`. The desk doesn't check that an action really is reversible.

## What it doesn't do

- It doesn't decide what the fix is. That's your handler, usually an agent with tools. This repo is the part around it that keeps it safe and observable.
- The included source and channel are JSONL files so it runs anywhere. In production I read iMessage on a Mac and reply through it. Write a class with `since(last_id)` for your source and `send(thread, text)` for your channel.
- No scheduler. Run `watch_once` and `work_once` from launchd, cron, systemd, or a loop.

## Grok Build

On Grok: `/escalation-review` calls a local stdio MCP tool (Python 3.9+) to classify proposed action type labels under the default policy. Unknown labels are held. The tool takes no message text and never authorizes an action, opens a ticket, runs a handler, or sends a reply. No watcher, scheduler, store, or live channel is bundled in the Grok manifest.

## Run it

Python 3.9+, standard library only.

```sh
python3 -m escalation_desk demo
python3 -m unittest -v
```

<details><summary>Sample demo output</summary>

```text
$ python3 -m escalation_desk demo
watcher opened tickets: [1, 2]
second pass (nothing new): []

tickets
  E1  done         App running with main window closed; reopen after the call.
  E2  needs_human  Held for a person: refund

outbox
  -> client-1: Got it. This is with the operator now and you'll hear back shortly.
  -> client-2: Got it. This is with the operator now and you'll hear back shortly.
  -> client-1: Nothing's broken. The chat app is running but its main window is closed, so your agent has

files in <temp dir>
```

</details>

## Use it

```python
from escalation_desk import Action, Desk, JsonlChannel, JsonlSource, Resolution, Store

desk = Desk(Store("desk.db"), JsonlSource("inbox.jsonl"), JsonlChannel("outbox.jsonl"))

def handler(ticket):
    # look into ticket["body"], fix what you can, report what you saw
    return Resolution(
        reply="Fixed. Here's what happened...",
        summary="one line for the log",
        evidence={"checked": "what you actually observed"},
        actions=[Action("reply_in_thread")],
    )

desk.watch_once()
desk.work_once(handler)
```

## Security and license

Report a security problem privately: [SECURITY.md](SECURITY.md). Changes: [CHANGELOG.md](CHANGELOG.md). MIT.
