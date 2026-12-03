"""Configuration of the console, read from CONSOLE_* environment variables."""
import base64
import binascii
import ipaddress
import os
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.engine import make_url

DEFAULT_DATA_DIR = "/var/lib/ucm-console"
DEFAULT_BIND = "0.0.0.0:9443"
KEY_FILE_NAME = "master.key"
DEFAULT_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Config:
    data_dir: Path
    # repr=False: a URL may carry a password, and the key is the key
    database_url: str = field(repr=False)
    key: bytes | None = field(default=None, repr=False)
    key_source: str | None = None
    trusted_proxies: tuple = ()
    allowed_networks: tuple = ()
    tls_cert: Path | None = None
    tls_key: Path | None = None
    bind: str = DEFAULT_BIND
    workers: int = 2
    frontend_dist: Path = DEFAULT_FRONTEND_DIST
    # `serve` runs the collector in each web worker unless CONSOLE_COLLECTOR=off (one polls, under the lease)
    collector: bool = True

    def __post_init__(self):
        # networks given as text (CIDR) become network objects, whichever way the Config was built
        for name in ("trusted_proxies", "allowed_networks"):
            nets = tuple(ipaddress.ip_network(n, strict=False) for n in getattr(self, name))
            object.__setattr__(self, name, nets)

    @property
    def key_file(self):
        return self.data_dir / KEY_FILE_NAME

    @property
    def safe_database_url(self):
        return safe_url(self.database_url)


_SECRET_QUERY = ("password", "sslpassword")


def safe_url(url):
    """The URL without its secrets: the password and the libpq query parameters that carry one."""
    try:
        u = make_url(url)
        hidden = {k: "***" for k in u.query if k.lower() in _SECRET_QUERY}
        return u.update_query_dict(hidden).render_as_string(hide_password=True)
    except Exception:
        return "<unparsable database URL>"


def parse_key(raw, origin):
    """A Fernet key: 32 bytes in URL-safe base64. The message never repeats the value."""
    value = raw.strip().encode() if isinstance(raw, str) else raw.strip()
    try:
        decoded = base64.urlsafe_b64decode(value)
    except (binascii.Error, ValueError):
        decoded = b""
    if len(decoded) != 32:
        raise ConfigError(f"{origin} is not a valid key (32 bytes in URL-safe base64)")
    return value


def parse_networks(raw, origin):
    networks = []
    for item in raw.replace(",", " ").split():
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            raise ConfigError(f"{origin}: {item!r} is not a network (address or CIDR)") from None
    return tuple(networks)


_SWITCH = {"on": True, "1": True, "true": True, "yes": True, "off": False, "0": False, "false": False, "no": False}


def parse_switch(raw, origin):
    value = _SWITCH.get(raw.strip().lower()) if raw.strip() else True
    if value is None:
        raise ConfigError(f"{origin} is on or off")
    return value


def load_config(environ=None):
    env = os.environ if environ is None else environ
    data_dir = Path(env.get("CONSOLE_DATA_DIR") or DEFAULT_DATA_DIR).absolute()
    database_url = env.get("CONSOLE_DATABASE_URL") or f"sqlite:///{data_dir / 'console.db'}"

    key, source = None, None
    if env.get("CONSOLE_KEY_ENCRYPTION_KEY"):
        key, source = parse_key(env["CONSOLE_KEY_ENCRYPTION_KEY"], "CONSOLE_KEY_ENCRYPTION_KEY"), "env"
    elif (data_dir / KEY_FILE_NAME).is_file():
        key, source = parse_key((data_dir / KEY_FILE_NAME).read_bytes(), KEY_FILE_NAME), "file"

    cert, key_path = env.get("CONSOLE_TLS_CERT"), env.get("CONSOLE_TLS_KEY")
    try:
        workers = int(env.get("CONSOLE_WORKERS") or 2)
    except ValueError:
        raise ConfigError("CONSOLE_WORKERS is not a number") from None
    return Config(
        data_dir=data_dir,
        database_url=database_url,
        key=key,
        key_source=source,
        trusted_proxies=parse_networks(env.get("CONSOLE_TRUSTED_PROXIES", ""), "CONSOLE_TRUSTED_PROXIES"),
        allowed_networks=parse_networks(env.get("CONSOLE_ALLOWED_NETWORKS", ""), "CONSOLE_ALLOWED_NETWORKS"),
        tls_cert=Path(cert) if cert else None,
        tls_key=Path(key_path) if key_path else None,
        bind=env.get("CONSOLE_BIND") or DEFAULT_BIND,
        workers=max(1, workers),
        frontend_dist=Path(env["CONSOLE_FRONTEND_DIST"]) if env.get("CONSOLE_FRONTEND_DIST") else DEFAULT_FRONTEND_DIST,
        collector=parse_switch(env.get("CONSOLE_COLLECTOR", ""), "CONSOLE_COLLECTOR"),
    )
