import ipaddress

import pytest

from ucm_console import crypto
from ucm_console.config import DEFAULT_BIND, ConfigError, load_config


def test_environment_variables(tmp_path):
    data = tmp_path / "data"
    cfg = load_config({"CONSOLE_DATA_DIR": str(data)})
    assert cfg.database_url == f"sqlite:///{data / 'console.db'}"
    assert cfg.key is None and cfg.key_source is None
    assert cfg.bind == DEFAULT_BIND == "0.0.0.0:9443" and cfg.workers == 2
    assert cfg.allowed_networks == () and cfg.trusted_proxies == ()

    key = crypto.generate_key()
    data.mkdir()
    (data / "master.key").write_bytes(key + b"\n")
    cfg = load_config({
        "CONSOLE_DATA_DIR": str(data),
        "CONSOLE_DATABASE_URL": "postgresql://console:pw@db:5432/console",
        "CONSOLE_ALLOWED_NETWORKS": "10.0.0.0/8, 192.168.1.10",
        "CONSOLE_TRUSTED_PROXIES": "10.9.9.9",
        "CONSOLE_BIND": "127.0.0.1:8000",
        "CONSOLE_WORKERS": "4",
        "CONSOLE_TLS_CERT": "/c.pem",
        "CONSOLE_TLS_KEY": "/k.pem",
    })
    assert cfg.key == key and cfg.key_source == "file"
    assert cfg.allowed_networks == (ipaddress.ip_network("10.0.0.0/8"), ipaddress.ip_network("192.168.1.10/32"))
    assert cfg.trusted_proxies == (ipaddress.ip_network("10.9.9.9/32"),)
    assert (cfg.bind, cfg.workers, str(cfg.tls_cert), str(cfg.tls_key)) == ("127.0.0.1:8000", 4, "/c.pem", "/k.pem")
    assert cfg.safe_database_url == "postgresql://console:***@db:5432/console"
    assert "pw" not in repr(cfg) and key.decode() not in repr(cfg)


def test_invalid_values_are_refused_without_echoing_a_key(tmp_path):
    with pytest.raises(ConfigError) as bad_key:
        load_config({"CONSOLE_DATA_DIR": str(tmp_path), "CONSOLE_KEY_ENCRYPTION_KEY": "not-a-key-but-secret"})
    assert "not-a-key-but-secret" not in str(bad_key.value)
    with pytest.raises(ConfigError):
        load_config({"CONSOLE_DATA_DIR": str(tmp_path), "CONSOLE_ALLOWED_NETWORKS": "10.0.0.0/33"})
