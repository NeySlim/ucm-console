# API

Routes are under `/api/v1/` and speak JSON. A success answers `{"data": …}`, a refusal `{"error": {"code": "…", "message": "…"}}`; the `code` is stable, the message is for people.

## Conventions

- **Session**: the cookie `__Host-ucm_console_session`, set by the console.
- **CSRF**: with a session, every `POST`, `PUT`, `PATCH` and `DELETE` sends `X-CSRF-Token`. The console returns its value in the response header `X-CSRF-Token` whenever the session id changes, and in `GET /auth/session`. Missing or wrong: 403 `csrf_refused`.
- **Fresh code**: routes marked "code" below need `X-Fresh-Code` with a TOTP code or a backup code; it is spent only once the request is otherwise valid (a password change refused for its form, such as a weak new password, leaves it unspent; a wrong current password spends it and counts as a failed sign-in). Missing or wrong: 403 `fresh_code_required`, and nothing changes but the failed sign-in count. While sign-in is locked for the account or the address: 429 `locked` with `retry_after` and `Retry-After`, whatever the code.
- **Common refusals**: 401 `unauthenticated` (no signed-in session), 401 `session_expired` (closed after inactivity), 403 `forbidden` (role too low).

## Health

| Route | Answer |
|---|---|
| `GET /health` | `{"status": "ok"}`, without a session and from any address, outside the network access list, for health probes; it lies outside `/api/v1/` |

## Sign-in

| Route | Body | Answer |
|---|---|---|
| `POST /auth/login` | `username`, `password` | `state`: `second_factor` (whenever a second factor is set up), else `enrollment`; `csrf_token`; `username` |
| `POST /auth/second-factor` | `code` (TOTP or backup code) | `state: active` and `operator`, or `state: enrollment` when a temporary password must be replaced first; `csrf_token`, `backup_codes_left` |
| `POST /auth/logout` | | `state: anonymous` |
| `GET /auth/session` | | `state`: `anonymous`, `expired`, `second_factor`, `enrollment` or `active`; `csrf_token`; `idle_minutes`; `operator` when active (`id`, `username`, `display_name`, `role`, `second_factor_since`) and `scope`: `whole_fleet`, `instances` (the count in the operator's scope) and `labels` it may narrow to (`name`, `instances`): every label carried in the fleet for the whole fleet, else the labels of a `labels` scope, none for an `instances` scope |

Refusals of `login`: 400 `bad_request` (a username or password missing, or not UTF-8 text, or a username holding NUL; the latter two count as a failed attempt), 401 `refused` (the same for an unknown name and a wrong password), 403 `disabled` (right password, disabled account), 429 `locked` or `rate_limited` with `retry_after` in seconds and the `Retry-After` header. `second-factor`: 401 `refused`, 401 `no_pending_sign_in`, 429 as above.

## Enrollment

Open only to a session in the `enrollment` state; any other session gets 401 `not_enrolling`.

| Route | Body | Answer |
|---|---|---|
| `POST /auth/enroll/password` | `new_password` (12 to 1024 characters) | the session state: still `enrollment`, or `active` if a second factor is already set up (it was proven before) |
| `POST /auth/enroll/totp` | | `secret`, `otpauth_uri`, `qr_code` (the URI drawn as an SVG `data:` URI); the only answer that carries the secret |
| `POST /auth/enroll/totp/confirm` | `code` | `state: active`, `operator`, `csrf_token`, `backup_codes` (ten, shown only here) |

Refusals: 409 `password_change_required`, `password_already_changed`, `already_enrolled`, `enrollment_not_started`; 400 `weak_password`, `same_password`, `refused`.

## Own account (any role)

| Route | Code | Body | Answer |
|---|---|---|---|
| `PUT /account/password` | yes | `current_password`, `new_password` | `other_sessions_closed`, `csrf_token` |
| `GET /account/backup-codes` | | | `remaining` |
| `POST /account/backup-codes` | yes | | `backup_codes` (ten new ones; the old ones stop working) |
| `GET /account/sessions` | | | list of `id`, `state`, `created_at`, `last_seen`, `address`, `user_agent`, `current` |
| `DELETE /account/sessions` | yes | | `closed`: the other sessions |
| `DELETE /account/sessions/<id>` | yes | | `closed`; 404 `not_found` for a session that is not yours |

Refusals of `PUT /account/password`: 400 `refused` (the current password is wrong), `weak_password`; 409 `changed` (the password changed while it was being checked: try again).

## Operators (`console_admin`)

| Route | Code | Body | Answer |
|---|---|---|---|
| `GET /operators` | | | list of operators |
| `GET /operators/<id>` | | | one operator |
| `POST /operators` | yes | `username`, `display_name`, `email`, `role`, and optionally `scope` (`kind` and `values`, as in `PUT /operators/<id>/scope`) | 201, `operator`, `temporary_password` (shown only here) |
| `PATCH /operators/<id>` | yes | any of `display_name`, `email`, `role`, `state` (`active`, `disabled`) | the operator |
| `POST /operators/<id>/reset-password` | yes | | `operator`, `temporary_password` (shown only here) |
| `POST /operators/<id>/reset-second-factor` | yes | | the operator |
| `POST /operators/<id>/unlock` | | | the operator |
| `DELETE /operators/<id>/sessions` | yes | | `operator`, `closed` |

An operator is shown as `id`, `username`, `display_name`, `email`, `role`, `state`, `second_factor_enrolled`, `second_factor_since`, `must_change_password`, `last_sign_in_at`, `locked`, `open_sessions`, `scope` (`kind` and `values`, `null` when none was set), `created_at`, `updated_at` (times in seconds since the epoch). A scope sent with `POST /operators` is written in the same transaction as the operator: refused (400 `scope_empty` or `invalid_scope`), nothing is created. Refusals: 400 `invalid_operator`, 409 `username_taken`, `last_admin`, `cannot_disable_self`, 404 `not_found`.

## Roles and scopes

| Route | Role | Code | Body | Answer |
|---|---|---|---|---|
| `GET /roles` | any | | | `roles` (`role`, `includes`, `whole_fleet`) and `actions` (`action`, `phase`, `allowed` per role: `yes`, `in_scope` or `no`) |
| `GET /operators/<id>/scope` | `console_admin` | | | the scope |
| `PUT /operators/<id>/scope` | `console_admin` | yes | `kind` and `values` | the scope |

A scope is `{"operator_id": 4, "kind": "labels", "values": ["env:production"], "whole_fleet": false}`. `kind` is `all` (no values), `labels` (instances carrying at least one of these labels, stored in lower case) or `instances` (their numeric ids); `null` when none was ever set, and such an operator sees no instance. `whole_fleet` is true for `all` and for every `console_admin`. Refusals of `PUT`: 400 `scope_empty` (no label or instance), 400 `invalid_scope` (unknown kind, malformed value, instance that does not exist), 404 `not_found`.

A route about one instance answers 404 `not_found`, with the same body, whether the instance does not exist or lies outside the caller's scope. Lists and counts only hold the instances of the caller's scope.

## Instances

| Route | Role | Code | Body | Answer |
|---|---|---|---|---|
| `GET /instances` | any | | | `instances` (in the caller's scope; `?scope=<label>` narrows it) and `total` |
| `GET /instances/<id>` | any | | | one instance, with `fingerprint`, `public_key_sha256` and `ca_pem` |
| `GET /instances/export.csv` | any | | | the instances of the caller's scope as CSV (`?scope=` as above) |
| `POST /instances/probe` | `console_admin` | | `url` | `url` (canonical) and `certificate`: `fingerprint` (SHA-256 of the certificate), `public_key_sha256`, `subject`, `issuer`, `not_before`, `not_after`, `trusted_by_system`, `untrusted_reason`; no request is sent |
| `POST /instances` | `console_admin` | yes | `name`, `url`, `api_key`, `fingerprint`, `trust`, `labels` | 201, the instance and its `warnings` |
| `PATCH /instances/<id>` | `console_admin` | yes | any of `name`, `labels`, `url`, `trust`; `fingerprint` with `url` or `trust` | the instance and `key_erased` |
| `PUT /instances/<id>/key` | `console_admin` | yes | `api_key` | the instance and its `warnings` |
| `POST /instances/<id>/trust` | `console_admin` | yes | `fingerprint` of the certificate presented now | the instance; the key is kept |
| `POST /instances/<id>/identity` | `console_admin` | yes | `instance_id` the instance reports now | the instance |
| `DELETE /instances/<id>` | `console_admin` | yes | `name`, typed as it is | `removed`, `revocation` (`revoked`, `not_found`, `unreachable`, `no_key`), and `key_prefix` when `unreachable` |

`trust` is `{"mode": "pin"}` (the default: the public key of the confirmed certificate), `{"mode": "ca", "ca_pem": "…"}` or `{"mode": "system"}`. `fingerprint` is the SHA-256 of the certificate, 64 hexadecimal digits with or without colons; it must be the one the instance presents at that moment. `labels` is a list (see Labels). A change of `url` or `trust` erases the stored key: `has_key` turns false until `PUT …/key`.

An instance is shown as `id`, `name`, `url`, `labels`, `trust_mode`, `has_key`, `key_prefix`, `key_scopes`, `key_networks`, `key_expires_at`, `instance_id` (the one the instance reports), `generation` (`recent` for UCM 3.5 and later, `legacy` for 3.1 to 3.4), `version`, `ha`, `created_at`, `updated_at`. `key_scopes`, and the `scopes` of `instance_added` and `key_replaced` `ok` entries, list every scope the key holds, on all CAs or on some, and every scope stored on the key. The key itself is never in an answer.

Warnings, which do not refuse: `read_settings`, `key_no_network`, `key_no_expiry`, `key_expires_soon` (with `expires_at` and `days`, under 14 days), `legacy_instance`, `ha_trusted_proxies`.

Refusals: 400 `invalid_instance`, `invalid_url`, `invalid_key`, `invalid_trust`, `invalid_label`, `fingerprint_required`, `name_mismatch`; 400 `keyTooWide` and `keyMissingScope` with `scopes`, the scopes in excess or missing (never the key; `keyTooWide` judges every scope the key holds on all CAs or on some, and every scope stored on the key); 400 `keyNotFound`; 409 `fingerprintMismatch` with the `certificate` presented now, `duplicate` with the `instance` already there (same `url` or same `instance_id`), `identity_changed` (`known`, `reported`: the key belongs to another instance), `identity_mismatch` (`reported`), `key_missing`, `changed` (another change came first: load the instance again); a diagnostic of the instance (`connect`, `timeout`, `tlsUntrusted`, `redirect`, `401`, `403network`, `403allowlist`, `503`, `noRoute`, `schema`, `tooLarge`, `invalid`; 502, with `params`) or `forbiddenAddress` (400).

## Collector

| Route | Role | Answer |
|---|---|---|
| `GET /collector` | any | `state` (`running`, `late`: no full round for three periods, `stopped`: no collector holds the lease), `last_round_at`, `period_seconds`, and `instances`: `answering` and `total` of the caller's scope (`?scope=<label>` narrows it) |
| `GET /instances/<id>/state` | any | the last state the console holds (below); no request goes to the instance |
| `GET /instances/<id>/history` | any | `retention_days` and `transitions` within it, newest first: `at`, `from`, `to`, `cause` |
| `POST /instances/<id>/poll` | `fleet_operator` | 202, `requested_at`: the collector polls the instance at its next step; 429 `too_many_requests` (with `Retry-After`) within 10 s of the last request for that instance, 409 `suspended` (`tls_mismatch` or `identity_changed` not yet confirmed) or `key_missing` |

The state of an instance: `state` (one of `pending`, `up`, `degraded`, `maintenance`, `safe_mode`, `down`, `auth_failed`, `tls_mismatch`, `identity_changed`, `unsupported`, see [ADMIN_GUIDE.md](ADMIN_GUIDE.md#instance-states)), `cause` (a typed code: `ok`, `healthDegraded`, `nodeLate`, `maintenance`, `identityChanged`, `keyMissingScope` (a 403 of the state route, the key read again lacking `read:instance`), or a diagnostic of the instance client such as `down`, `timeout`, `401`, `tlsMismatch`, `503`, `noRoute`, `schema`, `invalid`), `detail` (bounded text of the last failure), `since`, `last_poll_at`, `last_answer_at`, `age_seconds` (since the last answer), `fresh` (true only when the last poll was answered within two periods), `failures` (consecutive), `next_poll_at`, `certificate_expires_at` (of the certificate the instance presented), `identity` (`confirmed`, or `unconfirmed` when the instance reports no `instance_id` or one that cannot be learnt (empty, a character that is not printable, more than 64 characters; the `instance_added` or `key_replaced` entry then carries `instance_id_ignored: true`), reports another one (`identity_changed`), or reports one another enrolled instance already holds), `suspended`, `data` (the last state the instance answered, reduced to the fields of its contract) and `key`: `checked_at` and `flags` (the warnings of enrolment, `key_too_wide` with `scopes`, `key_missing_scope`, `key_not_found`, `unknown_key` with `key_prefixes` on UCM 3.1 to 3.4, `key_check_failed`, `key_unsealable` when the stored key does not open with the console key: the instance is then asked nothing).

## Labels

| Route | Role | Code | Answer |
|---|---|---|---|
| `GET /labels` | any | | `labels`: `name` and `instance_count` (instances of the caller's scope carrying it); a label none of them carries is listed for a `console_admin` only, with `in_use` |
| `POST /labels` | `console_admin` | | 201; body `name` |
| `PATCH /labels/<name>` | `console_admin` | yes | body `name`: the new name; instances, scopes and objectives follow |
| `DELETE /labels/<name>` | `console_admin` | yes | the label is taken off its instances |

A label is `key:value` or one word, lower case letters, digits, `.`, `_` and `-`, at most 64 characters; it is stored in lower case. Refusals: 400 `invalid_label`, 404 `not_found`, 409 `label_exists`, 409 `label_in_use` (a scope or an objective uses it).

## Settings (`console_admin`)

| Route | Code | Body | Answer |
|---|---|---|---|
| `GET /settings` | | | every setting and its value |
| `PUT /settings` | yes | an object of settings | every setting; 400 `unknown_setting`, `invalid_setting`, `would_lock_out` |
| `GET /settings/about` | | | `key_source`: where the encryption key was read, `file` (`master.key`), `env` (`CONSOLE_KEY_ENCRYPTION_KEY`) or `null` (none); never the key |

The settings of sign-in, sessions and the collector are listed in [ADMIN_GUIDE.md](ADMIN_GUIDE.md).

## Posture

Read from the state the collector keeps, on the caller's scope; every route takes `?scope=<label>`, which only narrows it. Rules, thresholds and what "Not read" means: [POSTURE.md](POSTURE.md).

| Route | Role | Code | Answer |
|---|---|---|---|
| `GET /posture/overview` | any | | `dimensions` (the six shown: revocation is not), `tiles` (`instances`, `by_worst` and `by_dimension`: instances per verdict, `queue_actions`, `queue_watches`, `authorities`: `active`, the active CAs of the fresh answers, and `read`, the instances that gave a count), `queue`, `matrix` (per instance: `instance_id`, `name`, `labels`, `worst`, `dimensions`), `horizon` (`days` 30, 90, 365 and the `entries` of the expiries within them, past ones included), `versions` (`current`, `distribution`: `version` and `instances` running it, as read at the last poll, `null` for the instances whose last poll read none; `on_current`: the instances whose version read is a current one, `read`: the instances with a version read, `unread`: the others) |
| `GET /posture/instances/<id>` | any | | `instance_id`, `name`, `labels`, `state`, `fresh`, `worst`, the seven `dimensions`, `causes` (lines of the queue), `objective` (`backup_max_age_hours`, `label` it comes from or `null` for the default), `current_versions` |
| `GET /posture/expiry` | any | | `horizon` and `expiries`, soonest first: `instance_id`, `name`, `kind` (`ca`, `console_key`, `tls_certificate`), `expires_at`, `days`, `renewal` (`on_the_instance`, `by_hand_on_the_instance`); a `ca` line adds `expiring_90_days`, `expiring_365_days` and `fresh`. `?horizon=` is 30, 90 (default) or 365; else 400 `invalid_horizon` |
| `GET /posture/backups` | any | | `backups`: `instance_id`, `name`, `url`, `verdict`, `code`, `params`, `scheduled`, `last_archive_at`, `last_outcome`, `objective`; `by_verdict`, and `by_code` (rows per phrase code) |
| `GET /posture/versions` | any | | `current`, `flagged`, `versions` (`instance_id`, `name`, `url`, `version`: the one read at the last poll, `null` when it read none (neither a kept answer's nor the enrolment's), `channel`, `verdict`, `code`, `params`, `package`: the install family, `database`: `engine` and `server_version`; `channel`, `package` and `database` are of the last poll too, null when it read none or did not give them) `distribution`, `on_current`, `read` and `unread`, counted as in the overview |
| `GET /objectives` | any | | `default_hours` and `objectives`: `label`, `backup_max_age_hours`; outside a `console_admin`'s whole fleet, only the labels an instance in view carries |
| `POST /objectives/preview` | `console_admin` | | the body of `PUT /objectives`; nothing is written: `count` and `instances` (`instance_id`, `name`, `before`, `after`) whose backup verdict the change would turn, on the whole fleet |
| `PUT /objectives` | `console_admin` | yes | the same body, which replaces every objective: hours from 1 to 87600, labels as in Labels, each once; 400 `invalid_objectives` or `invalid_label` |

A dimension is `{"verdict": "ok" | "watch" | "action" | "unread", "code": "…", "params": {…}}`. A line of the queue is `instance_id`, `name`, `dimension`, `nature` (the phrase code), `verdict`, `params`, `since` (when the cause was opened, `null` until a poll has recorded it). `current` is, per update channel, `version`, `source` (`announced`: the highest `update.latest_version`; `running`: the highest `version`), and `instance_id` and `name` of the source, both `null` when it lies outside the caller's scope. `flagged` lists the values that are not UCM versions (`instance_id`, `name`, `field`, `value`), for the instances of the caller's scope only.

The setting `posture.legacy_warning` (boolean, off by default) flags UCM 3.1 to 3.4 in the console link.

## Aggregates

| Route | Role | Code | Answer |
|---|---|---|---|
| `GET /aggregates` | any | | `from`, `to` and `aggregates`, one row per instance and UTC day that had a poll, oldest first. `?from=` and `?to=` are `YYYY-MM-DD` (the last 30 days by default, at most 396 days apart; else 400 `invalid_day` or `invalid_range`); `?instance=<id>` keeps one instance (400 `invalid_instance` when not a number, 404 when unknown or out of scope); `?scope=<label>` only narrows it |

A row is `instance_id`, `day`, `polls` (instances asked; a poll whose key could not be unsealed is not one), `answers`, `version` (at the last poll of the day), `on_current_version`, `backup_age_hours` (the oldest seen that day), `backup_in_objective` (`false` once out of it that day), `objective_hours`, and `verdicts` (the worst of the day for each dimension). A figure that was not read is `null`. A day without a poll has no row.

### Phrase codes

| Dimension | Code | Verdict | Parameters |
|---|---|---|---|
| availability | `up`, `degraded`, `maintenance` | `ok`, `watch`, `watch` | `answering_nodes`, `nodes` for a cluster in order |
| availability | `nodes_not_answering` | `watch` | `answering_nodes`, `nodes` (a stopped node in neither) |
| availability | `safe_mode`, `down` | `action` | `since` |
| availability | `availability_not_read` | `unread` | `state` (no answer to read) |
| availability | `availability_stale` | `unread` | `state`, `age_seconds` (last answer too old) |
| availability | `nodes_not_read` | `unread` | `state` (a cluster whose nodes were not read) |
| link | `link_ok` | `ok` | |
| link | `link_auth_failed`, `link_tls_mismatch`, `link_identity_changed` | `action` | |
| link | `key_expires_soon` | `watch` | `days`, `expires_at` |
| link | `tls_expires_soon` | `watch` | `days`, `expires_at` |
| link | `key_no_expiry`, `key_no_network`, `legacy_instance` | `watch` | |
| link | `link_not_read` | `unread` | `state` |
| link | `key_not_read`, `tls_not_read` | `unread` | |
| expiry | `ca_ok` | `ok` | `days`, `next_expiry`, `expired` |
| expiry | `ca_expiring_warning`, `ca_expiring_critical` | `watch`, `action` | `cas_expiring`, `days`, `next_expiry`, `expired` |
| expiry | `no_ca` | `ok` | `expired` |
| expiry | `no_valid_ca` | `watch` | `cas_total`, `expired` |
| expiry | `cas_not_read` | `unread` | |
| backup | `backup_ok`, `backup_too_old` | `ok`, `watch` | `age_hours`, `objective_hours`, `last_archive_at` |
| backup | `backup_no_archive_yet` | `watch` | `objective_hours` |
| backup | `backup_not_scheduled` | `action` | |
| backup | `backup_failed` | `action` | `last_outcome_at` |
| backup | `backup_not_read` | `unread` | |
| version | `version_current`, `version_ahead` | `ok` | `version`, `current`, `behind` (0) |
| version | `version_behind` | `watch` (1), `action` (2 or more) | `version`, `current`, `behind` |
| version | `version_older_pre_release` | `watch` | `version`, `current`, `behind` (0) |
| version | `version_older_major` | `action` | `version`, `current` |
| version | `version_unsupported` | `action` | |
| version | `version_unreadable`, `version_no_reference` | `unread` | `version` for the second |
| compliance | `fips_active`, `fips_not_requested` | `ok` (the second shown as neutral) | |
| compliance | `fips_inactive` | `action` | |
| compliance | `fips_not_read` | `unread` | |
| expiry, backup, version, compliance | `not_read` | `unread` | `state` (no fresh answer) |
| revocation | `revocation_not_read` | `unread` | |

## Alerts

Opened from the causes of the queue "To handle", on the caller's scope (`?scope=<label>` narrows it). Lifecycle: [ALERTS.md](ALERTS.md).

| Route | Role | Answer |
|---|---|---|
| `GET /alerts` | any | `alerts`, newest first: `id`, `instance_id`, `name`, `dimension`, `nature`, `severity` (`action` or `watch`), `severity_changed_at`, `state` (`open`, `acknowledged`, `closed`), `opened_at`, `acknowledged_by`, `acknowledged_by_name` (the operator's display name, `null` once that operator is removed), `acknowledged_at`, `closed_at`, `concordant_reads`. `?state=open` (default) lists the live alerts; `all` adds those closed in the last `?days=` (1 to 400, default 30); else 400 `invalid_state` or `invalid_days` |
| `GET /alerts/count` | any | `total` and `by_severity` (`action`, `watch`): the alerts in state `open`, not yet acknowledged |
| `POST /alerts/<id>/acknowledge` | `fleet_operator` | the alert, `acknowledged`; audited as `alert_acknowledged`; an alert outside the scope or unknown answers 404 and is audited `out_of_scope` alike, a closed one 409 `alert_closed`; acknowledging twice changes nothing |

## Reports

PDF and CSV reports for people who do not sign in to the console; what each holds is in [REPORTS.md](REPORTS.md). All three routes take `scope` (a label of the caller's scope; a label outside it answers 404 `unknown_scope`, a label of the scope no instance carries an empty report), `period` (a calendar month `YYYY-MM`, the previous month by default, the future and a month before 2000-01 refused with 400 `invalid_period`) and `lang` (one of `en`, `fr`, `de`, `es`, `it`, `ja`, `pt`, `ru`, `uk`, `zh`, else the `Accept-Language` header, else English).

| Route | Role | Answer |
|---|---|---|
| `GET /reports` | any | `reports`: `nature`, `title`, `description` of the reports the caller may produce (`console_activity` only for `console_admin`), `formats`, `default_period`, `language` |
| `GET /reports/<nature>/preview` | any | the report as data, not audited: `title`, `description`, `header` (`label`, `value`, each value written as the file writes it: the six shared lines first, scope, period, instances, author, produced on, console version, then the report's own; `fleet_posture`: availability over the month, authorities, nearest authority expiry) and `sections` (`key`, `title`, `columns`, `rows` up to 200, `truncated`, `note`; a column is only ever added after the existing ones); 404 `not_found` for an unknown nature, 403 `forbidden` for `console_activity` without `console_admin` |
| `POST /reports/<nature>` | any | the file: body `format` (`pdf` or `csv`, else 400 `invalid_format`) and the parameters above; audited as `report_generated` |

## Audit log

All audit routes need `console_admin`. None edits or deletes an entry.

| Method and path | What it does |
|---|---|
| `GET /api/v1/audit` | Entries, newest first, with `total`, `page` and `per_page`. |
| `GET /api/v1/audit/<rank>` | One entry; `404 not_found` when there is none. |
| `POST /api/v1/audit/verify` | Verifies the whole chain; written to the log. |
| `GET /api/v1/audit/export.csv` | The entries the filters of `GET /audit` keep (all of them without a filter) as CSV, formula cells neutralised; written to the log with its `filter`. |
| `GET /api/v1/audit/export.json` | The whole log as JSON, verifiable on its own, whatever the filters; written to the log. |

Filters of `GET /api/v1/audit`, all optional and combined:

- `q`: text found in the operator, action, address, browser, instance or details (case-insensitive);
- `action`, `result` (`ok`, `failed`, `refused`), `operator`, `instance`: exact values;
- `from`, `to`: ISO 8601 dates or instants, UTC when no offset is given; a date alone in `to` includes that whole day;
- `page` (from 1) and `per_page` (1 to 200, 50 by default).

A filter out of range answers `400 invalid_filter`.

An entry:

```json
{
  "rank": 12, "at": "2026-12-03T10:15:02.418Z", "actor": "4", "role": "console_admin",
  "address": "192.0.2.5", "user_agent": "Mozilla/5.0 …", "action": "settings_changed", "result": "ok",
  "instance_id": null, "instance_name": null, "details": {"before": {}, "after": {}},
  "prev_hash": "…", "hash": "…"
}
```

### Audit actions

The `action` of an entry is one of these codes, the same everywhere (filters, exports, interface):

| Action | Results | When |
|---|---|---|
| `password_accepted` | `ok` | right password; `details.next` is `second_factor` or `enrollment` |
| `sign_in` | `ok` | second factor accepted; `details.next` is `active`, or `enrollment` when a temporary password must be replaced |
| `sign_in_failed` | `failed`, `refused` | wrong password or code (`failed`); locked, rate-limited, disabled or unreadable attempt (`refused`, with `reason`) |
| `unknown_account` | `failed` | password tried for a name that has no account |
| `sign_out` | `ok` | session closed by its operator |
| `step_up_failed` | `refused` | wrong fresh code, or one sent while sign-in is locked (a missing code is refused without an entry); `details.action` names the action refused |
| `password_changed` | `ok`, `refused` | at enrollment (`by: enrollment`) or by the operator (`by: self`) |
| `second_factor_enrolled` | `ok` | second factor confirmed |
| `backup_codes_renewed` | `ok` | new backup codes |
| `sessions_closed` | `ok` | sessions of an operator closed, by themselves or by a `console_admin` |
| `operator_created` | `ok`, `refused` | operator created (by `cli` for `create-admin`), with its `scope` when one was given |
| `operator_updated` | `ok`, `refused` | name, e-mail, role or state changed; `before` and `after` |
| `operator_password_reset` | `ok` | temporary password set by a `console_admin` |
| `operator_second_factor_reset` | `ok` | second factor removed by a `console_admin` |
| `operator_unlocked` | `ok` | lock of an account name lifted |
| `settings_changed` | `ok`, `refused` | console settings |
| `key_rotated` | `ok` | console key rotated (`cli`) |
| `audit_verified` | `ok` | chain verified |
| `audit_exported` | `ok` | log exported (`format`, and the `filter` of a CSV export) |
| `instance_added` | `ok`, `refused`, `failed` | instance enrolled (`url`, `trust_mode`, `key_prefix`, `scopes`, `labels`, `warnings`, and `instance_id_ignored: true` when the declared `instance_id` was set aside), or refused (`reason`: a refusal code, `scopes` in excess) or failed on a diagnostic of the instance |
| `instance_edited` | `ok` | name, labels, address or trust mode changed (`before` and `after`); `key_erased` and the erased `key_prefix` when the address or trust mode changed |
| `instance_removed` | `ok`, `refused` | instance removed; `revocation` is `revoked`, `not_found`, `unreachable` or `no_key`, with `key_prefix`; refused (`reason`: `changed` or `not_found`) when another change came first after the key was revoked, with the same `revocation` |
| `tls_trusted` | `ok` | certificate presented now confirmed (`fingerprint`, `public_key_before`, `public_key_after`) |
| `identity_accepted` | `ok` | new `instance_id` accepted (`before` and `after`) |
| `key_replaced` | `ok`, `refused`, `failed` | key of an instance pasted again (`key_prefix`, `previous_key_prefix`, `scopes`, `warnings`, and `instance_id_ignored: true` when the declared `instance_id` was set aside), or refused (`reason`) |
| `inventory_exported` | `ok` | inventory exported as CSV (`count`, `label`) |
| `label_created`, `label_renamed`, `label_deleted` | `ok`, `refused` | label created, renamed (`before`, `after`, and `widened`: the operators, `operator_id` and `username`, whose scope named the new name and not the old one, and now reaches the instances of the label) or deleted; a deletion refused while a scope or an objective uses it |
| `scope_changed` | `ok`, `refused` | scope of an operator changed (`before` and `after`) or refused (`reason`: `scope_empty`, `invalid_scope`) |
| `objectives_changed` | `ok`, `refused` | backup objectives replaced (`before` and `after`), or refused (`reason`: `invalid_objectives`, `invalid_label`) |
| `report_generated` | `ok` | report produced (`nature`, `scope`: the label asked for or null, `period`, `format`, `instances`); a preview writes nothing |
| `alert_acknowledged` | `ok` | alert acknowledged by an operator (`alert_id`, `dimension`, `nature`); the instance is the alert's |
| `poll_requested` | `ok`, `refused` | "poll now" asked for an instance, or refused (`reason`: `too_many_requests`, `suspended`, `key_missing`) |
| `out_of_scope` | `refused` | a request named an instance outside the operator's scope (`details.known: true`) or one that does not exist (`known: false`); `details.action` names the route |

An action of the console that is not in this list is refused before anything is written.

The answer of `POST /api/v1/audit/verify`: `{"valid": true, "count": 12, "first_bad_rank": null, "reason": null}`; when the chain is broken, `first_bad_rank` is the first rank at fault and `reason` one of `missing`, `broken_link`, `altered`, `beyond_head`.

The JSON export: `{"format": "ucm-console-audit/1", "genesis": "000…", "head": {"rank": …, "hash": "…"}, "entries": […]}`. How to check it is in [SECURITY.md](SECURITY.md#verifying-the-chain).
