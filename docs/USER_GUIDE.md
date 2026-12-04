# User guide

What the pages of the console show and how to read them. Every page shows only the instances of your scope, narrowed further by the label chosen in the scope selector.

## Overview

The Overview ("Fleet posture") is the page the console opens on. It answers one question for the scope chosen in the rail: what needs a decision, before the detail of any one instance. Every figure on it is the server's answer for that scope; an instance outside the scope appears nowhere, not even in a total. Changing the scope reads every figure again.

### Tiles

- **Instances answering**: instances that answered the collector, out of the instances in scope; "to look at" counts the others.
- **Authorities**: the active CAs of the instances read at the last poll ("–" when none was read, never 0), how many instances have a CA expiring within 90 days (UCM's own threshold), or else how many to watch; with nothing found and an instance not read, it says "Not read" rather than "None expires within 90 days".
- **Backups within objective**: instances whose newest archive is within the backup objective of their labels.
- **On the current release**: of the instances whose version the last poll read, those running a current release, which the tile names; the instances not read are counted apart ("Current release: 3.5 · 2 not read"), as on the Versions card.

Each tile opens the fleet view of its subject.

### To handle

One line per cause, not per instance, sorted by urgency, then by age: a changed TLS certificate, a key the instance refuses, an unreachable instance, a cluster node that stopped answering, a console key or TLS certificate close to its end, a CA close to its end, a failed or late backup, a version two releases behind or more, FIPS mode requested but not active. Each line names the instance, how long the cause has lasted, and an action that opens the place to deal with it (the instance, Expiry, Backups or Versions). An administrator reviews a changed certificate from the line itself.

### Expiry horizon and versions

The horizon places each expiry of the next twelve months on its row (authorities, console keys, instance TLS certificates); a mark names the object, its instance and its date, on hover and to the keyboard, and opens the instance. The versions card shows how many instances run each version read at the last poll, the current one marked; the instances not read are apart.

### Posture by instance

The matrix has a row per instance, grouped by the `env` label, and a column per dimension: availability, expiry, backup, version, compliance, console link. Each cell carries a glyph and, as its name and tooltip, the sentence that justifies it; it opens the fleet view of its dimension (or the instance for availability, compliance and the console link). A name opens the instance.

### Not read

"Not read" (the dash glyph) means the console has no fresh answer for that dimension: the instance did not answer the last poll, its answer is too old, or the console stopped polling it (access refused, certificate or identity changed, unsupported version). A dimension not read is never shown as in order. The rules are in [POSTURE.md](POSTURE.md).

## Instances

The inventory: what is enrolled, where it runs and how the console reaches it. One row per instance:

- **Instance**: its name, which opens the instance page, and its address.
- **State**: the state the collector last recorded (see [ADMIN_GUIDE.md](ADMIN_GUIDE.md#instance-states)).
- **Version**, **Mode** (single node, or HA with the number of nodes and how many are late), **Package** and **Database**: what the instance reported at its last answer. A version not read at the last poll is greyed with a clock: it is kept from an earlier answer and counts in no version figure. An instance never read shows, unmarked, the version found when it was added. A stopped node is a clean stop: it is counted neither in the nodes nor among the late ones.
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

- the instance presents another TLS certificate: nothing authenticated is sent until a `console_admin` compares and confirms it ("Review" opens the review), and the band adds "The values below are … old, read before the change: no verdict rests on them";
- the instance no longer answers, refuses the key or reports another identity, or its last answer is old: "The values below (version, mode, nodes) are the last ones read", with when they were read, and "No verdict rests on them: what depends on them reads “Not read”";
- nothing has been read yet: the first poll is pending.

The cards:

- **Posture**: the dimensions of the posture for this instance, each with its verdict glyph and its sentence. Revocation is not shown: instances do not report it yet.
- **Cluster nodes**: for a cluster, each node with its role (leader or follower), its state (current, late, or stopped, a clean stop shown neutral), version, last heartbeat and installation; the node that answered the last poll is marked. A single node is one sentence.
- **Readiness checks**: the checks of the instance's health as it reports them, its messages shown as plain text.
- **Identity**: version and update channel, installation, mode, database, FIPS mode and the instance ID, as the instance last reported them.
- **Console link**: the key's prefix (never the key), its scopes, expiry and source addresses, the TLS trust mode and, for a pinned key, the pinned public key's SHA-256 in full, which can be copied. A key that never expires or that is accepted from any address is a warning. "Replace the key" (`console_admin`) pastes a new one.
- **Last 30 days**: the state changes the collector recorded, newest first: when, from, to and cause.

Every page reads what the collector last kept, on the scope chosen at the top of the rail: choosing a label narrows every figure and every list to the instances that carry it. An instance the console could not read again is listed with "Not read", never counted as in order.

## Expiry

Expiry lists everything that stops working on a date across the scope, soonest first: the nearest end of a certification authority of each instance (counted by the instance, so no CA is named: "Nearest authority expiry"), the key this console uses on each instance, and the TLS certificate of each instance. Choose the horizon with **30 days**, **90 days** (the default) or **12 months**; an end already past stays listed.

The Horizon card places each line on a time axis, one row per kind: red within 30 days, amber within 90, grey later. A mark names its object, instance and date, and opens the instance. The table gives the object, its kind, the instance, when it expires and how it is renewed: a console key is renewed by hand, on the instance (a key cannot extend itself); the other dates are renewed on the instance. A CA date that comes from a state the console has not read again is marked "Not read".

Revocation data (CRL, OCSP), CA names and certificate counts are not read by this version.

## Backups

Backups answers whether each instance of the scope could be restored today. Four tiles give the server's counts: instances within their objective out of those read, with the objectives that apply; instances whose last scheduled run failed; instances without a schedule; instances not read.

The table gives, per instance, its verdict (Within objective, Late, Failed, Not scheduled or Not read), when its newest archive was written, its age against the objective, the objective that applies and the outcome of its last run. The bar is twice the objective long and its vertical mark is the objective: an archive past the mark is late. The objective comes from the instance's labels, the strictest one winning (see Backup objectives in the administration guide). The console never downloads, opens or stores an archive, and never sees a backup password.

## Versions

Versions and drift shows which UCM release runs where. Releases in the fleet draws the instances per version and marks the current release; "Current release" names it per update channel, and its tooltip says where it comes from: the highest release an instance announced as available, otherwise the highest release running. The instance it comes from is named only when it lies inside your scope. The current release is information only: nothing on the page starts from it.

The table gives, per instance, what its last poll read: its version and update channel, its verdict against the current release of its channel, its package (DEB, RPM, container) and its database. An instance not read at its last poll shows no version, channel, package or database, never values kept from an earlier answer. An instance too old to be read (UCM 3.0) is "Too old".

Settings drift from a label's baseline is not read by this version.

## Alerts

Alerts lists one alert per cause of the queue "To handle", on the scope chosen at the top of the rail. An alert opens when three polls in a row see the cause, in "Action required" or "Needs attention", and closes by itself when three polls in a row no longer see it; no one closes an alert by hand. A changed TLS certificate or identity opens its alert at the first poll: the console then stops polling the instance until an administrator confirms. The severity shown is the cause's current one: a cause that grows worse keeps its alert.

**Open** lists the live alerts, those acknowledged included; **All, 30 days** adds those closed in the last 30 days. Each row gives the alert with the glyph of its severity (a closed alert shows a check and reads "Cause gone: " before its title), the instance, since when (for a closed alert, since it closed), its state (Open, Acknowledged or Closed by itself) and who acknowledged it. A `fleet_operator` or a `console_admin` acknowledges an open alert with **Acknowledge**: the alert stays listed with their name until its cause goes, and the acknowledgement is written to the audit log. A `fleet_viewer` reads the alerts without acknowledging them.

The number beside Alerts in the rail counts the alerts of the scope that are open and not yet acknowledged; it is absent at zero, and shows a neutral "?" ("Alert count not read") while its last read failed. An alert holds the instance, the cause, the state and the times, never a line of a log, a certificate subject or any text an instance sent. Nothing is sent by e-mail or webhook by this version, and an alert cannot be silenced.

## Reports

Reports produces evidence for someone who does not sign in to the console, always for one scope: the scope chosen at the top of the rail, never wider than your own. Each card is a report, with **PDF** and **CSV** buttons: Fleet posture, Expiry forecast, Backup evidence, Release currency and, for a `console_admin` only, Console activity. **Period** picks a calendar month among the month under way and the 13 months the console keeps before it (for Console activity, any month since January 2000: the audit log is never purged); the previous month is chosen by default. The buttons of Overview and Expiry open the page with their report chosen.

Preview shows what the chosen report will say: its scope, month and number of instances, then figures read from the same tables as the file, so the preview and the file give the same numbers for the same choices. A day without a measure is counted as such ("Days without a measure"), never as a good day; a scope without instance says so. Console activity shows the result of the audit chain check the report makes.

A file is produced by a request that carries the session's CSRF token and is written to the audit log ("Generated report"); the browser receives it from that answer, with no address that names the report. A label outside your scope, or a report of another role, is refused by the console and the page says so. The contents of each report are listed in [REPORTS.md](REPORTS.md).
