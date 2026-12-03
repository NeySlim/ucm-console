# Administration guide

## The first administrator

On the host of the console, with the same environment as the service (`CONSOLE_DATA_DIR`, `CONSOLE_DATABASE_URL`, the encryption key):

```
python -m ucm_console create-admin --username <name> [--display-name "<name shown>"] [--email <address>]
```

The command applies the pending migrations, creates a `console_admin` and prints a temporary password once, on its standard output only. At the first sign-in, that person chooses a password of their own, then sets up the second factor and receives ten backup codes. The audit journal records the creation with the actor `cli`.

The same command restores access when no administrator can sign in: it creates a new `console_admin`, never changes an existing account, and refuses a name that is taken.

## First sign-in

Every new account, and every account whose second factor was reset, goes through these steps before any page of the console opens; until the last one is confirmed, every address of the console comes back to them.

1. Sign in with the username and the temporary password.
2. **Choose your password** (12 to 1024 characters), when the password was set by an administrator.
3. **Set up your second factor**: scan the QR code with an authenticator app (any TOTP app), or type the key shown under it, then enter the 6-digit code the app shows.
4. **Backup codes**: ten codes, each of which opens the account once if the authenticator is lost. They are shown on this page only; download them or write them down, tick "I have saved my backup codes", then continue to the console.

The key and the backup codes are never kept by the browser: a reload of step 3 draws a new key, and the codes cannot be shown again (new ones can be generated from My account).

At each later sign-in, the console asks for the password, then for a code of the authenticator app or a backup code. An unknown username and a wrong password get the same message. A code is accepted once: the same code, or a backup code already used, is refused. After a backup code, the console tells how many are left.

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

## Your account

**My account**, in the avatar menu, is open to every role. Each change there asks for a fresh code (a code of the authenticator app or a backup code) in a confirmation dialog; a wrong code leaves the dialog open and changes nothing.

- **Password**: the current password and the new one. Once changed, every other session of the account is closed.
- **Second factor**: the date it was set up and the number of backup codes left. "Generate new backup codes" shows ten new codes once; the old ones stop working.
- **Sessions**: the open sessions with their address, browser and last activity. "Close the other sessions" keeps only the one in use. The API also closes a single session (`DELETE /api/v1/account/sessions/<id>`).

**Sign out**, in the same menu, closes the session on the server; the browser's Back button then leads to the sign-in page, not to the page left.
