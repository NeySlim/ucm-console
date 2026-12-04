# Compatibility with UCM

## Supported versions

| UCM | Supported | How the console reads its key |
|---|---|---|
| 3.0 and earlier | no | |
| 3.1 to 3.4 | yes | `GET /api/v2/auth/verify`, then the key found by its prefix in the account's key list |
| 3.5 and later | yes | `GET /api/v2/auth/verify`, whose `api_key` block names the key, then the key's own row |

The console needs the instance state route, `GET /api/v2/system/instance`, and the `read:instance` permission, both added in UCM 3.1. A UCM 3.0 has neither: adding it is refused with the "no state route" diagnostic (`noRoute`), after one request, to that route.

The console tells the two supported generations apart by the answer of `verify` (with or without its `api_key` block), never by the version number an instance announces.

## What changes with UCM 3.5

- The account's key list answers `403` to a key without `read:apikeys`, so the console reads its key through `verify` and its own row (`/api/v2/account/apikeys/<id>`). On 3.1 to 3.4 it still reads the list.
- `verify` reports the key's identifier, name and expiry, and the permissions it holds on some CAs only (`ca_scopes`), which the console judges like the others.
- When an instance is removed, the console's key is revoked and its row stays on the instance, marked inactive, for the instance's own audit. On 3.1 to 3.4 the key stops working as well.

## Behaviour of UCM the console relies on

These points are checked against real instances by the bench (see [DEVELOPMENT.md](DEVELOPMENT.md#testing-against-real-ucm-instances)):

- When an instance is added, the state route answers `401` for an expired key, `403` saying the key is not allowed from this address for a key used from elsewhere, and `403` for a key without `read:instance`; the console shows the first two as such and, for the third, reads the key and names the scope it lacks.
- Without a `base_url`, UCM sends a request made to its IP address over to its own name (`302`), as 3.1, 3.4 and 3.5 do on the bench. The console follows no redirect and shows the "redirect" diagnostic: add the instance by the name in its certificate.
- A cluster reports one `instance_id` on every node and through its load balancer, so the console keeps one instance whatever address it was added by. A node stopped cleanly is listed as `stopped` and the instance stays up; a node killed is listed as `stale` after about three minutes, and the instance is shown as degraded, never unreachable, while another node answers.

These points are read in UCM's code and not played by the bench:

- `verify` answers every key it refuses (unknown, revoked, expired, used outside its networks) with `200` and `authenticated: false`. The console therefore reads the state route first when an instance is added or its key replaced, since that route names the cause.
- With a `base_url`, UCM also sends a request made to its IP address or to any other name over to the host of that `base_url` when the instance resolves that host, and serves the request where it arrived when it does not. The console shows the same "redirect" diagnostic.

## Versions verified

The bench plays UCM 3.1, UCM 3.4 on SQLite, on PostgreSQL and as a two-node cluster behind a load balancer, UCM 3.5 (the published release, or a build of UCM's development branch when one is given), and UCM 3.0 for its refusal. Which version holds which behaviour is in [SECURITY.md](SECURITY.md#what-the-key-can-do).

The CI plays the same plan with the published images of UCM 3.0, 3.1, 3.4 and 3.5, each pulled by the digest of `scripts/bench/images.lock`: the newest tag of the lock (3.5) runs as the plan's `dev` instance, so the recent generation is covered there. The oldest version outside the refusal case is checked against the minimum of the table above. Every night the bench is played again with the latest published UCM image in place of the digest of the newest tag of the lock, and the job summary of each run lists the versions it played.
