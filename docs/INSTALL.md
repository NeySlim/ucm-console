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

Lists (`CONSOLE_TRUSTED_PROXIES`, `CONSOLE_ALLOWED_NETWORKS`) are separated by commas or spaces, for example `10.0.0.0/8, 192.168.1.10`.

To make a key for `CONSOLE_KEY_ENCRYPTION_KEY`:

```sh
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

The console starts without a key as long as it stores no secret; once it does, it refuses to start without the key that sealed them (see [SECURITY.md](SECURITY.md)).
