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
What the pages of the console show and how to read them. Every page shows only the instances of your scope, narrowed further by the label chosen in the scope selector.
## Instances
The inventory: what is enrolled, where it runs and how the console reaches it. One row per instance:
- **Instance**: its name, which opens the instance page, and its address.
- **State**: the state the collector last recorded (see [ADMIN_GUIDE.md](ADMIN_GUIDE.md#instance-states)).
- **Version**, **Mode** (single node, or HA with the number of nodes and how many are late), **Package** and **Database**: what the instance reported at its last answer. A stopped node is a clean stop: it is counted neither in the nodes nor among the late ones.
- **Labels**: grouped by environment, the `env` label is the group and is not repeated.
- **Posture**: the worst verdict of the instance's posture dimensions (hover it for its meaning). The dimensions are described in [POSTURE.md](POSTURE.md).
- **Read**: how long ago the instance last answered. It turns red when the instance no longer answers or when that answer is old: what the row shows is then from that answer.
"By environment" groups the rows by the `env` label, "By client" by the `client` label, "Flat" lists them all by name. An instance without that label goes to the "Other" group, last. The grouping is kept in the address (`?group=client`, `?group=flat`).
"Export" downloads the instances of the current scope as CSV (any role): the key's prefix at most, never a key. "Add an instance" opens the add wizard, for a `console_admin` only ([ADMIN_GUIDE.md](ADMIN_GUIDE.md#adding-an-instance)).
An empty list says why: no instance enrolled yet (a `console_admin` is pointed to the wizard), no instance in your scope (ask a `console_admin` to widen it), or no instance carrying the label chosen in the scope selector ("Reset the filters" goes back to the whole fleet). The list reads itself again every 30 seconds.
## Instance page
The page of one instance, at `/instances/<id>`. It reads what the console holds; opening it sends nothing to the instance. An instance outside your scope and an identifier that does not exist give the same page, "This instance is not in your scope or no longer exists."
The heading gives the name and state, the address, the environment and the other labels, and when the collector last polled the instance (and which node answered, for a cluster). Its buttons:
- **Poll now** (`fleet_operator` and `console_admin`): asks the collector for a poll and waits for it; the button is unavailable meanwhile. It is refused within 10 seconds of the previous request for the same instance, and while a changed certificate or identity waits for a `console_admin`; the page says which.
- **Open its interface**: the instance's own address, in a new tab, without anything of your console session.
- **More actions** (`console_admin`): Edit, and Remove from the console.
Above the cards, a band says when the values below cannot be taken as fresh:
- the instance presents another TLS certificate: nothing authenticated is sent until a `console_admin` compares and confirms it ("Review" opens the review), and the band gives the age of the figures;
- the instance no longer answers, refuses the key or reports another identity, or its last answer is old: "The values below are from the last successful poll", with its age;
- nothing has been read yet: the first poll is pending.
The cards:
- **Posture**: the dimensions of the posture for this instance, each with its verdict glyph and its sentence. Revocation is not shown: instances do not report it yet.
- **Cluster nodes**: for a cluster, each node with its role (leader or follower), its state (current, late, or stopped, a clean stop shown neutral), version, last heartbeat and installation; the node that answered the last poll is marked. A single node is one sentence.
- **Readiness checks**: the checks of the instance's health as it reports them, its messages shown as plain text.
- **Identity**: version and update channel, installation, mode, database, FIPS mode and the instance ID, as the instance last reported them.
- **Console link**: the key's prefix (never the key), its scopes, expiry and source addresses, the TLS trust mode and, for a pinned key, the pinned public key's SHA-256 in full, which can be copied. A key that never expires or that is accepted from any address is a warning. "Replace the key" (`console_admin`) pastes a new one.
- **Last 30 days**: the state changes the collector recorded, newest first: when, from, to and cause.
