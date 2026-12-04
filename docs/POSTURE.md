# Posture

For each instance, the console turns the last state it read into a verdict per dimension, a phrase that justifies it, and causes to handle. Everything here is computed by the console from the state the collector keeps: no request goes to an instance to answer a page.

## Verdicts

| Verdict | Means |
|---|---|
| `ok` | in order |
| `watch` | to watch |
| `action` | action required |
| `unread` | Not read: the console has no fresh data for this dimension |

Every verdict carries a phrase code and its parameters, never a text (the codes are listed in [API.md](API.md#phrase-codes)). The worst verdict of an instance is `action`, then `watch`, then `unread`, then `ok`.

## Dimensions

Seven dimensions: `availability`, `expiry` (CA expiries), `revocation`, `backup`, `version`, `compliance`, `link` (the console's link to the instance). `revocation` waits for its data: it is always `unread`, and it counts in no worst verdict, tile, matrix or queue.

## Not read

A dimension is never called in order on data the console did not read. Data counts as read only when the instance answered at the last poll, within two collector periods (`fresh` in the state of the collector). Otherwise:

- `pending`, `auth_failed`, `tls_mismatch`, `identity_changed`, `unsupported`, and an answering state whose last answer is too old: `availability` is `unread` and names the state;
- `down` and `safe_mode`: `availability` is `action`;
- `auth_failed`, `tls_mismatch`, `identity_changed`: `link` is `action`; any other state without a fresh answer: `link` is `unread` and names the state;
- every dimension read from the answer (`expiry`, `backup`, `version`, `compliance`) is `unread`, except `version` on `unsupported`, which is `action`.

A block the instance returns as `null` (its database does not answer) or a field that is missing gives `unread` for the dimension that reads it. A cluster (`mode.ha` true) whose nodes were not read is `unread`, never `ok`.

## Rules and thresholds

The thresholds are named constants of `backend/ucm_console/posture/rules.py`; a test holds this table equal to them.

### Thresholds

| Threshold | Value |
|---|---|
| Console key expiring soon | 14 days |
| Instance TLS certificate expiring soon | 45 days |
| CA expiring, action | 90 days |
| CA expiring, watch | 365 days |
| Default backup objective | 168 hours (7 days) |
| Preset objective of `env:production` | 24 hours |
| Longest backup objective | 87600 hours (10 years) |
| Builds behind for a watch | 1 |
| Builds behind for an action | 2 or more |
| Expiry horizons | 30, 90 and 365 days |
| Default expiry horizon | 90 days |

### Verdicts by dimension

| Dimension | `ok` | `watch` | `action` |
|---|---|---|---|
| Availability | `up` | `degraded`, `maintenance`; a cluster node silent without having stopped (`stale`) | `safe_mode`, `down` |
| Console link | none of the others | console key expiring in less than 14 days; the instance's TLS certificate expiring in less than 45 days; key without expiry; key without network restriction; UCM 3.1 to 3.4 once the setting `posture.legacy_warning` is on | `auth_failed`, `tls_mismatch`, `identity_changed` |
| CA expiries | both counts zero; no CA at all (`no_ca`) | `cas.expiring_365_days` > 0; CAs but none active any more (`no_valid_ca`) | `cas.expiring_90_days` > 0 |
| Backup | last archive within the objective | scheduled without any archive yet; last archive older than the objective | not scheduled; last scheduled run `failed` |
| Version | current or ahead | one build behind; an earlier pre-release of the current build | two builds or more behind; an older Major; `unsupported` |
| Compliance | FIPS requested and active; not requested (shown as neutral) | | FIPS requested and inactive |

**CA expiries** use UCM's own thresholds, 90 and 365 days, through the counts the instance computes on its active CAs (`cas.expiring_90_days`, `cas.expiring_365_days`); the console does not recompute them from dates. The phrase carries the count and the days until `cas.next_expiry`, the nearest end of an active CA. `cas.expired` counts every expired CA forever: it is shown as information and never judged, so a CA that expired long ago does not keep an instance red.

**Cluster nodes** are counted as UCM's `/health` counts them: a node stopped cleanly (`stopped`, its row released) is in neither the total nor the silent nodes, and changes no verdict; three nodes of which one stopped read "2 of 2". UCM drops from its registry a node silent for 15 passes: from then on it is out of the verdict too, and the change stays in the instance's state history.

**Backup**: a run `skipped` is not a failure. The age of the last archive is compared with the instance's objective; an age of exactly the objective is still in order.

**Versions behind**: UCM versions are `Major.Build` (`v3.5` is read as `3.5`); a pre-release, `-rcN` or `-dev`, counts as the build before it. Versions behind is the build of the current version of the instance's channel minus the instance's, in the same Major. A version that is not of this form is `unread`.

## Backup objectives

An instance's objective is the strictest of the objectives of its labels; without one, the default objective, 7 days. `env:production` is preset to 24 hours. A `console_admin` changes them with a fresh code (`PUT /api/v1/objectives`); each change is written in the audit log with the objectives before and after. A renamed label carries its objective along, and a label an objective names cannot be deleted. A lowered objective changes the verdict at the next read of the page.

## Current version

Per update channel (`update_channel` of the instances), the current version is the highest `update.latest_version` an instance of that channel announces, and failing any, the highest `version` running on that channel. A value that is not a UCM version is ignored and flagged. The source instance is returned with the value; the version is computed on the whole fleet, but its source, and the flagged values, are named only to an operator who sees that instance. Nothing is triggered by it.

## The queue "To handle"

One line per cause (instance, nature): every `action` and `watch` of the dimensions above, `version` only on `action`. Actions come first, then watches, then the oldest. After each poll the collector writes, the causes of that instance are recorded: a cause keeps its opening date as long as it lasts, and closes when the dimension is read again without it. A dimension with any finding unread closes nothing; the reference version the collector uses for causes is computed once per period.

## Expiries

The expiries page lists, per instance, the nearest end of an active CA (the counts and date of the state, no CA name), the console's key and the instance's TLS certificate, each with how it is renewed (`on_the_instance`, or `by_hand_on_the_instance` for the console's key), soonest first, within 30, 90 or 365 days.
