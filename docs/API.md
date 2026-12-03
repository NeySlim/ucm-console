# API

Routes are under `/api/v1/` and speak JSON. A success answers `{"data": …}`, a refusal `{"error": {"code": "…", "message": "…"}}`; the `code` is stable, the message is for people.

## Conventions

- **Session**: the cookie `__Host-ucm_console_session`, set by the console.
- **CSRF**: with a session, every `POST`, `PUT`, `PATCH` and `DELETE` sends `X-CSRF-Token`. The console returns its value in the response header `X-CSRF-Token` whenever the session id changes, and in `GET /auth/session`. Missing or wrong: 403 `csrf_refused`.
- **Fresh code**: routes marked "code" below need `X-Fresh-Code` with a TOTP code or a backup code; it is spent by the check. Missing or wrong: 403 `fresh_code_required`, and nothing changes.
- **Common refusals**: 401 `unauthenticated` (no signed-in session), 401 `session_expired` (closed after inactivity), 403 `forbidden` (role too low).

## Sign-in

| Route | Body | Answer |
|---|---|---|
| `POST /auth/login` | `username`, `password` | `state`: `second_factor` or `enrollment`; `csrf_token`; `username` |
| `POST /auth/second-factor` | `code` (TOTP or backup code) | `state: active`, `operator`, `csrf_token`, `backup_codes_left` |
| `POST /auth/logout` | | `state: anonymous` |
| `GET /auth/session` | | `state`: `anonymous`, `expired`, `second_factor`, `enrollment` or `active`; `csrf_token`; `idle_minutes`; `operator` when active |

Refusals of `login`: 401 `refused` (the same for an unknown name and a wrong password), 403 `disabled` (right password, disabled account), 429 `locked` or `rate_limited` with `retry_after` in seconds and the `Retry-After` header. `second-factor`: 401 `refused`, 401 `no_pending_sign_in`, 429 as above.

## Enrollment

Open only to a session in the `enrollment` state; any other session gets 401 `not_enrolling`.

| Route | Body | Answer |
|---|---|---|
| `POST /auth/enroll/password` | `new_password` (12 to 1024 characters) | the session state: still `enrollment`, or `second_factor` if a second factor is already set up |
| `POST /auth/enroll/totp` | | `secret`, `otpauth_uri` (the only answer that carries the secret) |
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

## Operators (`console_admin`)

| Route | Code | Body | Answer |
|---|---|---|---|
| `GET /operators` | | | list of operators |
| `GET /operators/<id>` | | | one operator |
| `POST /operators` | yes | `username`, `display_name`, `email`, `role` | 201, `operator`, `temporary_password` (shown only here) |
| `PATCH /operators/<id>` | yes | any of `display_name`, `email`, `role`, `state` (`active`, `disabled`) | the operator |
| `POST /operators/<id>/reset-password` | yes | | `operator`, `temporary_password` (shown only here) |
| `POST /operators/<id>/reset-second-factor` | yes | | the operator |
| `POST /operators/<id>/unlock` | | | the operator |
| `DELETE /operators/<id>/sessions` | yes | | `operator`, `closed` |

An operator is shown as `id`, `username`, `display_name`, `email`, `role`, `state`, `second_factor_enrolled`, `second_factor_since`, `must_change_password`, `last_sign_in_at`, `locked`, `open_sessions`, `created_at`, `updated_at` (times in seconds since the epoch). Refusals: 400 `invalid_operator`, 409 `username_taken`, `last_admin`, `cannot_disable_self`, 404 `not_found`.

## Settings (`console_admin`)

| Route | Code | Body | Answer |
|---|---|---|---|
| `GET /settings` | | | every setting and its value |
| `PUT /settings` | yes | an object of settings | every setting; 400 `unknown_setting`, `invalid_setting`, `would_lock_out` |

The settings of sign-in and sessions are listed in [ADMIN_GUIDE.md](ADMIN_GUIDE.md).
