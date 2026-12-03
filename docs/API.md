# API

The console API lives under `/api/v1/`. Requests and responses are JSON; a success answers `{"data": …}`, an error `{"error": {"code": "…", "message": "…"}}`. Every route needs a signed-in operator of at least the role given here, unless it says otherwise.

## Audit log

All audit routes need `console_admin`. None edits or deletes an entry.

| Method and path | What it does |
|---|---|
| `GET /api/v1/audit` | Entries, newest first, with `total`, `page` and `per_page`. |
| `GET /api/v1/audit/<rank>` | One entry; `404 not_found` when there is none. |
| `POST /api/v1/audit/verify` | Verifies the whole chain; written to the log. |
| `GET /api/v1/audit/export.csv` | The whole log as CSV, formula cells neutralised; written to the log. |
| `GET /api/v1/audit/export.json` | The whole log as JSON, verifiable on its own; written to the log. |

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
  "address": "10.0.0.5", "user_agent": "Mozilla/5.0 …", "action": "settings_changed", "result": "ok",
  "instance_id": null, "instance_name": null, "details": {"before": {}, "after": {}},
  "prev_hash": "…", "hash": "…"
}
```

The answer of `POST /api/v1/audit/verify`: `{"valid": true, "count": 12, "first_bad_rank": null, "reason": null}`; when the chain is broken, `first_bad_rank` is the first rank at fault and `reason` one of `missing`, `broken_link`, `altered`, `beyond_head`.

The JSON export: `{"format": "ucm-console-audit/1", "genesis": "000…", "head": {"rank": …, "hash": "…"}, "entries": […]}`. How to check it is in [SECURITY.md](SECURITY.md#verifying-the-chain).
