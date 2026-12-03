# User guide

## Overview

The Overview ("Fleet posture") is the page the console opens on. It answers one question for the scope chosen in the rail: what needs a decision, before the detail of any one instance. Every figure on it is the server's answer for that scope; an instance outside the scope appears nowhere, not even in a total. Changing the scope reads every figure again.

### Tiles

- **Instances answering**: instances that answered the collector, out of the instances in scope; "to look at" counts the others.
- **Authorities**: instances whose certificate authorities are in order, and how many have a CA expiring within 90 days (UCM's own threshold).
- **Backups within objective**: instances whose newest archive is within the backup objective of their labels.
- **On the current release**: instances running the current release of their update channel, which the tile names.

Each tile opens the fleet view of its subject.

### To handle

One line per cause, not per instance, sorted by urgency, then by age: a changed TLS certificate, a key the instance refuses, an unreachable instance, a cluster node that stopped answering, a console key or TLS certificate close to its end, a CA close to its end, a failed or late backup, a version two releases behind or more, FIPS mode requested but not active. Each line names the instance, how long the cause has lasted, and an action that opens the place to deal with it (the instance, Expiry, Backups or Versions). An administrator reviews a changed certificate from the line itself.

### Expiry horizon and versions

The horizon places each expiry of the next twelve months on its row (authorities, console keys, instance TLS certificates); a mark names the object, its instance and its date, on hover and to the keyboard, and opens the instance. The versions card shows how many instances run each version, the current one marked.

### Posture by instance

The matrix has a row per instance, grouped by the `env` label, and a column per dimension: availability, expiry, backup, version, compliance, console link. Each cell carries a glyph and, as its name and tooltip, the sentence that justifies it; it opens the fleet view of its dimension (or the instance for availability, compliance and the console link). A name opens the instance.

### Not read

"Not read" (the dash glyph) means the console has no fresh answer for that dimension: the instance did not answer the last poll, its answer is too old, or the console stopped polling it (access refused, certificate or identity changed, unsupported version). A dimension not read is never shown as in order. The rules are in [POSTURE.md](POSTURE.md).
