# UCM Console

A central web console to register and monitor several [Ultimate CA Manager](https://github.com/NeySlim/ultimate-ca-manager) instances (Docker, Kubernetes and native DEB/RPM installs) from one place, while each instance keeps its own keys and database. It reads the state of each instance; apart from revoking its own key when an instance is removed, it changes nothing on them in this version.

Pre-release, tracked in [ultimate-ca-manager#403](https://github.com/NeySlim/ultimate-ca-manager/issues/403). It relies on the instance API that UCM 3.1 and later provide ([Managing several instances](https://github.com/NeySlim/ultimate-ca-manager/blob/main/docs/MANAGING_INSTANCES.md)).

## Install

The image is published for amd64 and arm64 at `ghcr.io/neyslim/ucm-console`, one tag per release (see the [releases](https://github.com/NeySlim/ucm-console/releases)); the compose files of this repository run it:

```sh
export CONSOLE_IMAGE=ghcr.io/neyslim/ucm-console:0.1-beta
docker compose pull
docker compose up -d --no-build
docker compose exec console python -m ucm_console create-admin --username admin
# then open https://localhost:9443 (self-signed certificate until you provide one)
```

See [docs/INSTALL.md](docs/INSTALL.md) for PostgreSQL, your own certificate, a reverse proxy, backups and a build from the sources.

## Features

- **Enrolment**: an instance is added with a narrow API key, sent only once the administrator has confirmed the certificate the instance presents; a key wider than the console needs is refused, and removal revokes the key on the instance.
- **State**: each instance polled every minute (up, degraded, maintenance, safe mode, unreachable, access refused, certificate or identity changed, unsupported), with the history of every change; a changed certificate or identity stops every request until an administrator confirms it.
- **Posture**: a verdict in seven dimensions (availability, CA expiries, revocation, backup, version, compliance, console link) for each instance, each justified by a phrase and never "in order" on data not read (revocation is always shown as not read in this version); an overview of the scope with tiles, the queue of causes to handle and a matrix of every instance.
- **Expiries**: CAs, console keys and instance TLS certificates that end within 30, 90 or 365 days, soonest first.
- **Backups**: each instance's newest archive against the backup objective of its labels (7 days by default, 24 hours preset for `env:production`).
- **Versions**: the release each instance runs against the current one of its update channel.
- **Alerts**: one per cause to handle, opened once the cause lasts, acknowledged by an operator and closed when the instance says the cause is gone.
- **Reports** in PDF and CSV for people who do not sign in (fleet posture, expiry forecast, backup evidence, release currency, console activity), for a scope and a month, in the languages of the interface.
- **Roles by scope**: named operators with a password and a mandatory second factor, as `fleet_viewer`, `fleet_operator` or `console_admin`, the first two limited to the instances of their labels or list; every sensitive change asks for a fresh code.
- **Audit**: every change made through the console in a chained log that finds an edited, missing or reordered entry, with CSV and JSON exports.
- **Languages**: the interface and the reports in the ten languages of UCM: English, French, German, Spanish, Italian, Japanese, Portuguese, Russian, Ukrainian and Chinese.

## Supported UCM versions

UCM 3.1 to 3.4 and UCM 3.5 and later. UCM 3.5 is recommended: on earlier versions an API key reaches more than its scopes, which the console says when the instance is added. UCM 3.0 and earlier are refused. See [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Documentation

[docs/README.md](docs/README.md) lists every guide: installation, upgrade, administration, user guide, security, posture, alerts, reports, API.

## License

UCM Console is free software under the [GNU AGPL v3.0 only](LICENSE), like UCM. The [UCM commercial licence](https://github.com/NeySlim/ultimate-ca-manager/blob/main/COMMERCIAL-LICENSE.md) covers it for those who modify it and cannot publish their changes. Contributions are accepted under the [UCM Contributor License Agreement](https://github.com/NeySlim/ultimate-ca-manager/blob/main/CLA.md).
