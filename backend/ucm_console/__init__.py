"""UCM Console: a central console for several UCM instances."""
import importlib
import logging

from flask import Flask

from . import crypto, db, http, policy, settings
from .config import load_config

# the console's version; frontend/package.json carries the same, which the interface prints (a test holds them equal)
__version__ = "0.1.0-beta"

# each lot fills its own package and its `bp`; the factory never changes for them
SUBPACKAGES = (
    "auth", "rbac", "instance_client", "inventory", "collector",
    "audit", "posture", "alerts", "aggregates", "reports",
)
CONFIG_KEY = "ucm_console.config"
MAX_BODY = 1024 * 1024

log = logging.getLogger(__name__)


def create_app(config=None):
    """The console app; refuses to start when sealed values exist and the key is missing or wrong."""
    cfg = config if config is not None else load_config()
    cfg.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    engine = db.make_engine(cfg.database_url)
    log.info(
        "UCM Console: data directory %s, database %s, encryption key %s",
        cfg.data_dir, cfg.safe_database_url,
        {"env": "from CONSOLE_KEY_ENCRYPTION_KEY", "file": "from master.key"}.get(cfg.key_source, "not set"),
    )
    try:
        crypto.check_start(engine, cfg.key, cfg.data_dir / crypto.PENDING_KEY_FILE_NAME)
    except BaseException:
        engine.dispose()
        raise

    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY
    app.extensions[CONFIG_KEY] = cfg
    app.extensions[db.ENGINE_KEY] = engine
    app.extensions[crypto.KEY_EXTENSION] = cfg.key
    app.url_map.converters["spa"] = http.SpaPath

    # client address, access list, then the policy: a blueprint hook only runs on an allowed request
    http.install(app)
    app.before_request(policy.enforce)

    app.register_blueprint(http.bp)
    app.register_blueprint(settings.bp)
    for name in SUBPACKAGES:
        app.register_blueprint(importlib.import_module(f"{__name__}.{name}").bp)
    app.teardown_appcontext(db.close_session)
    return app
