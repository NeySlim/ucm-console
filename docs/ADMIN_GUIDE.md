# Administration guide

## The first administrator

On the host of the console, with the same environment as the service (`CONSOLE_DATA_DIR`, `CONSOLE_DATABASE_URL`, the encryption key):

```
python -m ucm_console create-admin --username <name> [--display-name "<name shown>"] [--email <address>]
```

The command applies the pending migrations, creates a `console_admin` and prints a temporary password once, on its standard output only. At the first sign-in, that person chooses a password of their own, then sets up the second factor and receives ten backup codes. The audit journal records the creation with the actor `cli`.

The same command restores access when no administrator can sign in: it creates a new `console_admin`, never changes an existing account, and refuses a name that is taken.

## Roles

| Role | Can |
|---|---|
| `fleet_viewer` | read what the console shows, manage their own account |
| `fleet_operator` | as `fleet_viewer`, and act on instances (later versions) |
| `console_admin` | everything, including operators and console settings |

A `fleet_viewer` or `fleet_operator` sees only the instances of their scope; a `console_admin` sees them all, whatever scope is recorded for them.

## Giving a role and a scope

Set the role when you create the operator, or change it later. Then give the scope with `PUT /api/v1/operators/<id>/scope` (see [API.md](API.md#roles-and-scopes)), which asks for a fresh code. A scope is one of:

- **All instances** (`all`);
- **Instances carrying these labels** (`labels`): an instance is in scope when it carries at least one of them, including instances labelled later;
- **These instances** (`instances`), named by their ids.

An empty scope is refused. Until a scope is given, a new `fleet_viewer` or `fleet_operator` sees no instance. Changing a scope gives every open session of the operator a new id: their browser must sign in again, and the new scope applies at once. Every change is written to the audit log with the scope before and after.

## Operators

Administration is open to `console_admin` only. Every change below asks for a fresh code from the administrator's authenticator app (or one of their backup codes), except lifting a lock.

- **Create an operator**: username (lower case; letters, digits, `.`, `_`, `@`, `-`), display name, optional e-mail, role. The console draws a temporary password and shows it once; give it to the person by a channel you trust. They must replace it and set up their second factor before anything else is open to them.
- **Change the role, the name or the e-mail; disable or enable**. A change of role gives every open session of the operator a new id: their browser must sign in again. Disabling closes all their sessions.
- **Guards**: the last active `console_admin` can be neither disabled nor given another role (`last_admin`), and nobody can disable their own account (`cannot_disable_self`).
- **Reset the password**: a new temporary password, shown once; the operator's sessions are closed. Their second factor stays: they prove it first, then choose a new password.
- **Reset the second factor**: the authenticator secret and the backup codes are deleted and the sessions closed; at the next sign-in the operator sets up a new second factor.
- **Lift the lock** of an account name after too many failures. A lock on an address ends on its own.
- **Close the sessions** of an operator.

## Settings

| Setting | Default | Range | Meaning |
|---|---|---|---|
| `session.idle_minutes` | 30 | 5 to 1440 | a session without any API request for this long is closed |
| `sign_in.lockout_threshold` | 5 | 3 to 50 | failures that lock an account name |
| `sign_in.address_lockout_threshold` | 20 | 5 to 1000 | failures that lock a client address |
| `sign_in.lockout_minutes` | 15 | 1 to 1440 | window in which failures are counted, and length of the lock |

They are changed with `PUT /api/v1/settings` (see [API.md](API.md)), which needs a fresh code.

The network access list (`access.allowed_networks`) is described in [SECURITY.md](SECURITY.md); if it locks every administrator out, `python -m ucm_console reset-access-list` on the console host puts `CONSOLE_ALLOWED_NETWORKS` back in force.

## Your own account

Every operator can change their password (the current one and a fresh code are asked; their other sessions are closed), generate new backup codes (a fresh code is asked; the old codes stop working), see their open sessions and close any of them.
