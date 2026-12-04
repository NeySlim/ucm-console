# Administration guide

## The first administrator

On the host of the console, with the same environment as the service (`CONSOLE_DATA_DIR`, `CONSOLE_DATABASE_URL`, the encryption key):

```
python -m ucm_console create-admin --username <name> [--display-name "<name shown>"] [--email <address>]
```

The command applies the pending migrations, creates a `console_admin` and prints a temporary password once, on its standard output only. At the first sign-in, that person chooses a password of their own, then sets up the second factor and receives ten backup codes. The audit log records the creation with the actor `cli`.

The same command restores access when no administrator can sign in: it creates a new `console_admin`, never changes an existing account, and refuses a name that is taken.

## First sign-in

Every new account, and every account whose second factor was reset, goes through these steps before any page of the console opens; until the last one is confirmed, every address of the console comes back to them.

1. Sign in with the username and the temporary password.
2. **Choose your password** (12 to 1024 characters), when the password was set by an administrator.
3. **Set up your second factor**: scan the QR code with an authenticator app (any TOTP app), or type the key shown under it, then enter the 6-digit code the app shows.
4. **Backup codes**: ten codes, each of which opens the account once if the authenticator is lost. They are shown on this page only; download them or write them down, tick "I have saved my backup codes", then continue to the console.

The key and the backup codes are never kept by the browser: a reload of step 3 draws a new key, and the codes cannot be shown again (new ones can be generated from My account).

At each later sign-in, the console asks for the password, then for a code of the authenticator app or a backup code. An unknown username and a wrong password get the same message. A code is accepted once: the same code, or a backup code already used, is refused. After a backup code, the console tells how many are left.

## Roles and scopes

Administration, Roles and scopes shows the three fixed roles and what each may do, as the console's own access table gives it:

| Role | Can |
|---|---|
| `fleet_viewer` | read what the console shows, manage their own account |
| `fleet_operator` | as `fleet_viewer`, and asks for a poll of an instance and acknowledges alerts |
| `console_admin` | everything, including operators, labels, console settings and the audit log |

A `fleet_viewer` or `fleet_operator` sees only the instances of their scope; a `console_admin` sees them all, whatever scope is recorded for them. A scope is one of:

- **All instances** (`all`);
- **Instances with these labels** (`labels`): an instance is in scope when it carries at least one of them, including instances labelled later;
- **These instances** (`instances`), chosen in a list.

An empty scope is refused, and the page says so before anything is sent. The scope is chosen when the operator is created, and changed later in the operator's panel (or with `PUT /api/v1/operators/<id>/scope`, see [API.md](API.md#roles-and-scopes)); both ask for a fresh code. An operator created without a scope (by the API) sees no instance until one is given. Changing a scope gives every open session of the operator a new id: their browser must sign in again, and the new scope applies at once. Every change is written to the audit log with the scope before and after.

## Operators

Administration is open to `console_admin` only: for any other role its pages and the Audit log answer as a page that does not exist, and the rail does not list them. Every change below asks for a fresh code from the administrator's authenticator app (or one of their backup codes) in the dialog of the change, except lifting a lock.

The Operators section lists every account with its role, scope, second factor (set up or pending), state (active, locked or disabled) and last sign-in, with a search on name, username and e-mail and a filter by role. Selecting a name opens the operator's panel.

- **Create an operator**: username (lower case; letters, digits, `.`, `_`, `@`, `-`), display name, optional e-mail, role, and the scope of a fleet role. The console draws a temporary password and shows it once, in a dialog that forgets it when closed; give it to the person by a channel you trust. They must replace it and set up their second factor before anything else is open to them.
- **Change the role, the scope, the name or the e-mail; disable or enable**. A change of role gives every open session of the operator a new id: their browser must sign in again. Disabling closes all their sessions.
- **Guards**, shown in the panel before anything is sent: the last active `console_admin` can be neither disabled nor given another role (`last_admin`), and nobody can disable their own account (`cannot_disable_self`).
- **Reset the password**: a new temporary password, shown once; the operator's sessions are closed. Their second factor stays: they prove it first, then choose a new password.
- **Reset the second factor**: the authenticator secret and the backup codes are deleted and the sessions closed; at the next sign-in the operator sets up a new second factor.
- **Unlock** an account name locked after too many failures. A lock on an address ends on its own.
- **Close all sessions** of an operator: their browser goes back to the sign-in page.

## Adding an instance

Adding, editing and removing instances is open to `console_admin` only, and each change asks for a fresh code (a code of the authenticator app or a backup code). Other roles see neither the "Add an instance" entry nor its page.

"Add an instance", on the Instances page, opens a wizard in three steps.

1. **Address and key.** On the instance, open My account, API keys, and create a key for this console with `read:instance` alone, or with the Instance management (fleet console) preset if the console starts backups and updates (this version starts neither); that preset carries `read:settings`, which the console flags with a warning. Restrict it to the console's address as the instance sees it (the wizard names it once an administrator has set it in Console settings) and give it an expiry. Create it on an administrator account of UCM (only an administrator can put these scopes on a key), one for this console only, so the instance's audit log names it. In the console, give a name (the host of the address when left empty), the HTTPS address of the instance (or of its load balancer for a cluster) and labels separated by commas. "Connect" opens a TLS connection without any key and reads the certificate the instance presents.
2. **Certificate.** Compare the fingerprint, shown in full, with the one the instance shows in Settings, HTTPS, Fingerprint (SHA256). Choose how the console trusts the instance: its public key pinned (offered first; a certificate renewed on the same key still passes), a CA you paste in PEM, or the system CAs (offered only when they trust the certificate). "Next" stays unavailable until you tick "I compared the fingerprint with the instance's and they match"; changing the address on the first step drops that confirmation.
3. **Checks.** Paste the key and a fresh code, then "Add the instance". The key field is a password field the browser is asked not to fill or keep; it is emptied whenever you leave this step and once the instance is added. The console sends the key only now, and only to the certificate you confirmed: it reads the state of the instance, then the key's scopes, networks and expiry, and stores the key encrypted. It is never shown again. The step then lists what was read (version, single node or cluster, instance ID, scopes) and each warning.

The key is refused when it lacks `read:instance` or holds any scope other than `read:instance`, `write:backups`, `write:updates` and `read:settings`, wildcards included (`*`, `admin:*`, `read:*`, `*:settings`…): the refusal names the scopes in excess, and "Add the instance" stays unavailable until another key is pasted. `read:settings` is accepted with a warning. Other warnings, which do not stop the enrolment: a key bound to no network, a key that never expires, a key that expires within 14 days, an instance of UCM 3.1 to 3.4 (its key reaches more than its scopes, see [SECURITY.md](SECURITY.md#the-key-of-an-instance)), and a cluster, whose key network binding only holds when its load balancer is declared to UCM as a trusted proxy.

An instance already in the console, by its address or by the `instance_id` it reports, is refused: the wizard goes back to the address. If the instance presents another certificate between your comparison and the add, nothing is sent with the key: the wizard goes back to the certificate step with the new fingerprint, to compare again.

### What the diagnostics mean

Each failure of the wizard, and of the boxes below, is told by one sentence.

| Diagnostic | Meaning |
|---|---|
| No answer since … | The connection closed before a complete answer, or the instance answered with a server error. |
| The instance did not answer within … s | No connection, TLS handshake or answer in time: check the address, the route and the firewall. |
| The console could not connect to … | The name does not resolve, the connection is refused, or the TLS handshake failed. |
| The certificate presented is not trusted | The CA you pasted, or the system CAs, do not trust the certificate: pin its key or provide its CA. |
| The instance presents a different key from the one confirmed | The pinned key changed: see [When the certificate changes](#when-the-certificate-changes). |
| The instance at this address now reports another instance ID | A reinstallation, or a database restored or copied: review the identity or remove the instance. |
| The API key was refused (401) | The key is revoked, expired or mistyped. |
| The key is not allowed from the console's address (403) | The key's allowed networks do not hold the console's address: add it on the instance. |
| The instance's administration access list refuses the console's address (403) | The instance's own access list refuses the console. |
| The instance is in safe mode | UCM runs in safe mode on the instance, with the reason it gives. |
| The instance answered with a redirect | The console follows no redirect: enter the final address. |
| This instance has no state route | UCM 3.1 or later is required. |
| The instance reports state schema … | This console does not read that schema: update the console. |
| The answer is larger than … | The answer went past the size limit and was refused. |
| The answer does not match the state contract | The instance answered something else than UCM's recorded answers. |
| This address is refused | Loopback, link-local and cloud metadata addresses are never contacted, whatever name leads to them. |
| This key carries more than the console needs | The scopes in excess are named: create a key with `read:instance` alone, or with the Instance management (fleet console) preset if the console starts backups and updates; that preset carries `read:settings`, which the console flags with a warning. |
| This key lacks … | The key has no `read:instance`. |
| The key could not be found among its owner's keys | Paste the key in full, as the instance showed it. |
| This instance is already in the console as … | Another entry has this address or this instance ID. |

## Editing an instance

"Edit" changes the name, the address and the labels; "Save" asks for a fresh code. Changing the address shows the certificate of the new address first, to compare and confirm as in the wizard, and **erases the stored key**: the console then asks for the key again ("Replace the key", `PUT /api/v1/instances/<id>/key`), and it goes only to the new address. The erased key stays valid on the instance until you revoke it there; the audit log keeps its prefix. "Change the trust mode" changes it alone (a pasted CA included) on the certificate the address presents now, with the same effect on the key.

"Replace the key" pastes a new key, checked as in the wizard, through the trust already confirmed.

## When the certificate changes

With a pinned key, a certificate renewed on the same key passes unnoticed. A new key stops every authenticated request to the instance ("The instance presents a different key from the one confirmed"). "Review the certificate" shows the public key confirmed before and the one presented now, side by side, with the certificate presented (fingerprint, subject, issuer, validity). Compare the fingerprint with the one the instance shows, tick the box, give a fresh code, then "Trust the new key": the key of the console is kept, and requests go through again on the new key. Nothing is trusted without the box and the code. With a provided CA or the system CAs, any certificate they trust passes.

When the instance reports another `instance_id` (a reinstallation), "Review the identity" shows the known and the reported ID. Accept the new identity only if the reinstallation was on purpose; otherwise remove the instance and look for the cause. A key that belongs to another instance than the one known is refused.

## Removing an instance

"Remove" asks for the name of the instance, typed exactly as it is, and a fresh code; the button stays unavailable until both are given. The console asks the instance to revoke the console's key, then deletes its copy of the key and everything it kept about the instance (labels, state and its history, causes, alerts and daily aggregates); only the audit log keeps the entries that name it, and nothing on the instance is deleted. If the instance does not answer, the removal goes on and the answer says so with the prefix of the key: revoke that key on the instance yourself. The audit log keeps the removal and how the revocation went. A removal refused because another change came first (`changed`) has already revoked the key on the instance: load the instance again and remove it again.

## Instance states

The collector polls each instance once a period and keeps what it last read; the inspector and every view read that, never the instance itself. "Poll now" (`fleet_operator` and up, in their scope) asks for a poll at the next step, at most once every 10 seconds per instance, and is written to the audit log.

| State | Meaning | What to do |
|---|---|---|
| `pending` | added, not read yet | wait for the first poll, or poll now |
| `up` | the instance answers and reports its health `ok` | nothing |
| `degraded` | it reports its health `degraded` (a failed check), or a node of the cluster is late | read the checks or the nodes on the instance |
| `maintenance` | it reports a maintenance (an HA restore, a migration) | wait for its end |
| `safe_mode` | it answers 503: UCM runs in safe mode | read the reason in `detail` and fix it on the instance |
| `down` | three polls in a row failed to connect or to get an answer; any answer, a safe mode, a refused key or a refused address included, starts the count again | check that the instance runs and that the console reaches it |
| `auth_failed` | the key is refused (401), refused from the console's address (403), the administration access list of the instance refuses that address (403), or the key lacks `read:instance` (403, cause `keyMissingScope` and the key flag `key_missing_scope`; any other 403 gives the cause `invalid`); a refusal never counts towards `down` | check the key on the instance, its scopes, its networks, or the access list |
| `tls_mismatch` | the instance presents another public key than the one confirmed, or a certificate its trust mode no longer accepts; polling stops, nothing authenticated is sent | compare the new fingerprint out of band, then confirm it ("Trust the new key"); polling resumes |
| `identity_changed` | it reports another `instance_id` than the one enrolled; polling stops | accept the new identity only after a reinstallation made on purpose, otherwise remove the instance |
| `unsupported` | no state route (UCM older than 3.1) or a state of an unknown shape | update the instance |

In `down`, `auth_failed`, `tls_mismatch` and `identity_changed`, the values shown are those of the last answer, with their age; they are never shown as fresh. An instance that reports no usable `instance_id` (none, empty, unprintable, more than 64 characters) stays polled, with its identity shown as unconfirmed. One enrolled without an `instance_id` keeps the first one it reports, unless another enrolled instance already has it; a later change is then `identity_changed`. Every change of state is kept, with its cause, for `collector.retention_days`.

Once an hour the collector also reads its key again: the scopes, networks and expiry shown are refreshed, a scope wider than the console allows is flagged (the key is kept: replace it with a narrower one), and on UCM 3.1 to 3.4 a key of the same account that the console does not hold is flagged.

## Labels

A label is `key:value` (`env:production`, `client:acme`, `site:paris`) or one word (`fips`, `partner`): lower case letters, digits, `.`, `_` and `-`, at most 64 characters. Scopes are built on labels.

Administration, Labels lists each label with the number of instances that carry it and the number of operators whose scope names it. **Rename** renames it on the instances, in the scopes and in the objectives at once. A new name that is already a label is refused before sending (two labels are not merged); when the scopes of some operators already name the new name, the dialog lists them before the code: their scope then reaches the instances of the renamed label. **Delete** removes it from the instances that carry it; a label that a scope or an objective uses cannot be deleted, and the page says how many operators it scopes instead of sending the deletion. Both ask for a fresh code.

## Backup objectives

Administration, Objectives and baselines shows the backup objectives: one row per label that has one, and the default, for instances without an objective. An objective is the age the newest archive may reach, in whole hours from 1 to 87600; an instance is compared with the strictest objective among its labels. The default is 7 days and `env:production` is preset to 24 hours.

Change an age, **Add an objective** for a label (key:value or one word, each label once), or **Remove** one: the changes stay a draft until **Save**. Save first asks the server which instances would change backup verdict and shows their number and names under **Instances concerned**, then sends the whole table with a fresh code. Nothing is written without the code, and each change is written in the audit log with the objectives before and after. A renamed label carries its objective along, and a label an objective names cannot be deleted. Only a `console_admin` opens this section; the server refuses the change and its preview to any other role.

## Console settings

Administration, Console settings groups what the console's own settings change; **Save** sends only the changed values and asks for a fresh code, **Discard the changes** puts the stored values back.

| Setting | Shown as | Default | Range | Meaning |
|---|---|---|---|---|
| `access.allowed_networks` | Allowed networks | `CONSOLE_ALLOWED_NETWORKS` | 0 to 256 networks | addresses or CIDR ranges that may reach the console, one per line; empty: every address |
| `console.address` | Console address seen by instances | empty | one IP address, or empty | the address instances see the console come from; the add wizard and the diagnostics tell to restrict keys to it, and name no address while it is empty |
| `session.idle_minutes` | Sign out after inactivity | 30 | 5 to 1440 | a session without any API request for this long is closed |
| `sign_in.lockout_threshold` | Failed attempts before a delay | 5 | 3 to 50 | failures that lock an account name |
| `sign_in.address_lockout_threshold` | (API only) | 20 | 5 to 1000 | failures that lock a client address |
| `sign_in.lockout_minutes` | (API only) | 15 | 1 to 1440 | window in which failures are counted, and length of the lock |
| `collector.period_seconds` | Poll every (seconds) | 60 | 10 to 3600 | how often each instance is polled (each interval drawn within 10 % of it) |
| `collector.retention_days` | Keep state history for (days) | 30 | 1 to 3650 | how long the history of state changes is kept |
| `posture.legacy_warning` | (API only) | off | on or off | flags UCM 3.1 to 3.4 in the console link (`legacy_instance`, a watch) |

The page refuses, before sending, an access list that would leave out the address the console sees for your own session, and the server refuses it as well (`would_lock_out`). About shows the version of the console and where its encryption key was read (the key file or the environment, both outside the database), never the key. The same settings are changed with `PUT /api/v1/settings` (see [API.md](API.md)).

The network access list is described in [SECURITY.md](SECURITY.md); if it locks every administrator out, `python -m ucm_console reset-access-list` on the console host puts `CONSOLE_ALLOWED_NETWORKS` back in force.

## Audit log

The Audit log, open to `console_admin` only, lists what was done through the console, newest first: when, by which operator, the action, its target (an instance, a label or an operator), the outcome (succeeded, failed or refused) and the client address. A search covers operator, action, address, browser, instance and details; filters choose one action or one outcome. Selecting an action opens the whole entry as text: its browser, details, chain hash and the hash of the entry before it.

**Verify the chain** checks every entry from the first one: the page says how many entries were verified, or names the first entry at fault, which opens in one click. **Export the log** downloads as CSV the entries that the search and filters of the page keep (cells that a spreadsheet would run as a formula are neutralised); **JSON** downloads the whole log, whatever the filters, in a form that can be verified away from the console. Verifications and exports are entries of the log themselves. Nothing in the console edits or deletes an entry.

## Your account

**My account**, in the avatar menu, is open to every role. Each change there asks for a fresh code (a code of the authenticator app or a backup code) in a confirmation dialog; a wrong code leaves the dialog open and changes nothing.

- **Password**: the current password and the new one. Once changed, every other session of the account is closed.
- **Second factor**: the date it was set up and the number of backup codes left. "Generate new backup codes" shows ten new codes once; the old ones stop working.
- **Sessions**: the open sessions with their address, browser and last activity. "Close the other sessions" keeps only the one in use. The API also closes a single session (`DELETE /api/v1/account/sessions/<id>`).

**Sign out**, in the same menu, closes the session on the server; the browser's Back button then leads to the sign-in page, not to the page left.
