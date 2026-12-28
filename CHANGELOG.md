# Changelog

## 0.1.1

- A ticket is `done` only when its reply was sent. A refused or lost reply goes to `needs_human`.
- A worker whose lease ran out can't reply, or change a ticket another worker has taken.
- The reply is always reviewed by the gate. `Desk` takes a `policy`.
- A failed send is logged and doesn't stop the watcher. One unreadable inbox line doesn't hide the ones after it.
- The database is created with owner-only permissions.
- `Store.finish` takes the claim's attempt number.

## 0.1.0

- First version.
