# UCM Console

A central web console to register, monitor and administer several [Ultimate CA Manager](https://github.com/NeySlim/ultimate-ca-manager) instances (Docker, Kubernetes and native DEB/RPM installs) from one place, while each instance keeps its own keys and database.

Work in progress, tracked in [ultimate-ca-manager#403](https://github.com/NeySlim/ultimate-ca-manager/issues/403). It relies on the instance API that UCM 3.1 and later provide ([Managing several instances](https://github.com/NeySlim/ultimate-ca-manager/blob/main/docs/MANAGING_INSTANCES.md)).

## Quick start

```sh
docker build -t ucm-console:latest .
docker compose up -d
docker compose exec console python -m ucm_console create-admin --username admin
# then open https://localhost:9443 (self-signed certificate until you provide one)
```

See [docs/INSTALL.md](docs/INSTALL.md) for PostgreSQL, your own certificate, a reverse proxy and backups.

## Features

- Named operators who sign in with a password and a mandatory second factor (an authenticator app, with backup codes), set up at their first sign-in; every sensitive change asks for a fresh code.
- Instances enrolled with a narrow API key, sent only once the operator has confirmed the certificate of the instance; labels that define each operator's scope, and removal that revokes the key on the instance.
- Each instance polled every minute for its state (up, degraded, maintenance, safe mode, unreachable, access refused, certificate or identity changed, unsupported), with a history of every change; a changed certificate or identity stops all requests until an administrator confirms it.
- Posture of each instance in seven dimensions (availability, CA expiries, revocation, backup, version, compliance, console link), each verdict justified by a phrase and never "in order" on data not read; a queue of causes to handle, expiries within 30, 90 or 365 days, versions behind the current one of each update channel.
- Alerts for each cause of the queue, opened once the cause lasts, acknowledged by an operator and closed when the instance says the cause is gone.
- Overview of the fleet in the chosen scope: four tiles, the causes to handle with the action that deals with each, the expiry horizon of the next twelve months, versions in use, and a matrix of every instance by dimension.
- Backup objectives per label (the strictest applies, 7 days by default, 24 hours preset for `env:production`), changed by an administrator with a fresh code.
- Audit log of every change made through the console, chained so that an edited, missing or reordered entry is found, with CSV and JSON exports.
- Interface and reports in the ten languages of UCM: English, French, German, Spanish, Italian, Japanese, Portuguese, Russian, Ukrainian and Chinese.
- Reports in PDF and CSV for people who do not sign in (fleet posture, expiry forecast, backup evidence, release currency, console activity), always for a scope and a month, in the console's languages.

## License

UCM Console is free software under the [GNU AGPL v3.0 only](LICENSE), like UCM. The [UCM commercial licence](https://github.com/NeySlim/ultimate-ca-manager/blob/main/COMMERCIAL-LICENSE.md) covers it for those who modify it and cannot publish their changes. Contributions are accepted under the [UCM Contributor License Agreement](https://github.com/NeySlim/ultimate-ca-manager/blob/main/CLA.md).
