# User guide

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
