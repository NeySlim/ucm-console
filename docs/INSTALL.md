# Installation

The console needs Python 3.13 and the packages of `backend/requirements.txt`. Build the interface with `npm ci && npm run build` in `frontend/`.

```sh
python -m ucm_console serve
```

`serve` applies the migrations, creates the HTTPS certificate when none is provided, and listens on `CONSOLE_BIND`.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `CONSOLE_DATA_DIR` | `/var/lib/ucm-console` | data directory: SQLite database, `master.key`, HTTPS certificate |
| `CONSOLE_DATABASE_URL` | `sqlite:///<data dir>/console.db` | database; `postgresql://user:password@host:5432/name` for PostgreSQL |
| `CONSOLE_KEY_ENCRYPTION_KEY` | not set | encryption key (Fernet: 32 bytes, URL-safe base64); when not set, `master.key` of the data directory is read |
| `CONSOLE_TLS_CERT`, `CONSOLE_TLS_KEY` | not set | HTTPS certificate and key (PEM), given together; otherwise `https_cert.pem` and `https_key.pem` of the data directory, created self-signed at the first start |
| `CONSOLE_TRUSTED_PROXIES` | none | addresses or networks of the reverse proxies whose `X-Forwarded-For` is read |
| `CONSOLE_ALLOWED_NETWORKS` | none (every address) | default of the network access list, until it is set from the API |
| `CONSOLE_BIND` | `0.0.0.0:9443` | listening address and port |
| `CONSOLE_WORKERS` | `2` | gunicorn worker processes |
| `CONSOLE_FRONTEND_DIST` | `frontend/dist` of the tree | built interface |
| `CONSOLE_COLLECTOR` | `on` | `off` stops `serve` from polling the instances; run `python -m ucm_console collector` instead |

Lists (`CONSOLE_TRUSTED_PROXIES`, `CONSOLE_ALLOWED_NETWORKS`) are separated by commas or spaces, for example `192.0.2.0/24, 2001:db8::10`.

To make a key for `CONSOLE_KEY_ENCRYPTION_KEY`:

```sh
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

The console starts without a key as long as it stores no secret; once it does, it refuses to start without the key that sealed them (see [SECURITY.md](SECURITY.md)).

## Collector

By default `serve` also polls the instances, from each of its workers; a lease in the database lets only one of them poll at a time. To run the collector apart, for example on another host or in another container, set `CONSOLE_COLLECTOR=off` for `serve` and start:

```sh
python -m ucm_console collector
```

with the same `CONSOLE_DATABASE_URL` and encryption key as the console (the collector unseals the keys of the instances). Several collectors may run: one polls, the others wait and take over within 30 seconds when it stops. On SQLite, collectors and console must run on the same host, as the database file is shared; across hosts, use PostgreSQL, whose clock the lease follows. `rotate-key` refuses to run while a collector holds the data directory.

## Docker

The image runs the console alone (interface and API) as the user `10001`, with no capability, from a read-only root file system; only the volume mounted on `/data` is written. It listens on port `9443` (HTTPS). Each release publishes it for amd64 and arm64 as `ghcr.io/neyslim/ucm-console:<version>`; `latest` moves with each release without a suffix, never to a beta or a release candidate.

```sh
export CONSOLE_IMAGE=ghcr.io/neyslim/ucm-console:0.1-beta
docker compose pull
docker compose up -d --no-build
docker compose exec console python -m ucm_console create-admin --username admin
```

To build the image from a checkout instead, run `docker build -t ucm-console:latest .` and leave `CONSOLE_IMAGE` unset.

`docker-compose.yml` runs the console on SQLite with a volume named `data`. At the first start the container applies the migrations, creates `master.key` (mode 0600) and a self-signed certificate in `/data`; it creates no account. `create-admin` prints a temporary password once; the first sign-in changes it and sets up a second factor.

| Variable | Meaning |
|---|---|
| `CONSOLE_IMAGE` | image to run (default `ucm-console:latest`) |
| `CONSOLE_PORT` | port published on the host (default `9443`) |
| `CONSOLE_KEY_ENCRYPTION_KEY` | key given by the environment instead of `master.key` |
| `CONSOLE_TRUSTED_PROXIES`, `CONSOLE_ALLOWED_NETWORKS` | as in the table above |
| `CONSOLE_TLS_CERT`, `CONSOLE_TLS_KEY` | paths, inside the container, of a certificate of your own |

**Certificate.** Mount a directory holding your certificate and key on `/certs` (the example has a commented line) and set `CONSOLE_TLS_CERT=/certs/tls.crt` and `CONSOLE_TLS_KEY=/certs/tls.key`; that certificate is served and no self-signed one is created. The container user must be able to read both files.

**Reverse proxy.** Put the proxy's address in `CONSOLE_TRUSTED_PROXIES`; the proxy talks HTTPS to port 9443.

**PostgreSQL.** `docker compose -f docker-compose.postgres.yml up -d` starts the console and PostgreSQL 16. `CONSOLE_DB_PASSWORD` (letters and digits, for example `openssl rand -hex 24`) has no default: without it the start is refused.

**Backup.** Save `master.key` on its own, apart from the backup of the volumes: the key alone opens nothing, and the database alone gives no secret, but its inventory, posture and audit are in clear. Then save the database: on SQLite it sits in the `data` volume beside the key, so a copy of the whole volume holds both and must be kept like the key (or, with the console stopped, copy `console.db` alone); on PostgreSQL, the `pgdata` volume or a dump. The certificate is in `data` too.

**Update.** Set `CONSOLE_IMAGE` to the new version and run `docker compose pull` (or build the new image), then `docker compose up -d --no-build`: the container applies the new migrations when it starts. `docker stop` ends the console on SIGTERM.
