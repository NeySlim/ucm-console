"""The documentation says what the code does: routes, settings, commands, scopes and thresholds are read from the code."""
import argparse
import hashlib
import importlib
import ipaddress
import re
import unicodedata
from pathlib import Path

from sqlalchemy import inspect, text

from ucm_console import SUBPACKAGES, cli, db, history, settings
from ucm_console.config import load_config
from ucm_console.instance_client import KeyReading
from ucm_console.instance_client.client import RECENT
from ucm_console.inventory import width
from ucm_console.posture import rules

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
# every text of the repository a user reads, besides the interface
PUBLIC = [ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "CONTRIBUTING.md", *sorted(DOCS.glob("*.md")),
          *sorted(DOCS.glob("releases/*.md"))]
# written for those who work on the console: their test and build variables are not the console's
FOR_DEVELOPERS = {ROOT / "CONTRIBUTING.md", DOCS / "DEVELOPMENT.md"}


def _read(path):
    return path.read_text(encoding="utf-8")


def _rel(path):
    return path.relative_to(ROOT).as_posix()


def _section(path, heading):
    """The text under a heading (any level) down to the next heading of the same or a higher level."""
    lines = _read(path).splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"(#+) (.*)", line)
        if m and m.group(2).strip() == heading:
            level = len(m.group(1))
            out = []
            for following in lines[i + 1:]:
                n = re.match(r"(#+) ", following)
                if n and len(n.group(1)) <= level:
                    break
                out.append(following)
            return "\n".join(out)
    raise AssertionError(f"{_rel(path)} has no heading {heading!r}")


def _table_rows(text_):
    """The cells of each body row of the markdown tables of a text."""
    rows = []
    for line in text_.splitlines():
        line = line.strip()
        if not line.startswith("|") or re.match(r"\|[\s:|-]+\|$", line):
            continue
        rows.append([c.strip() for c in line.strip("|").split("|")])
    # the first row of each table is its heading: kept out by the callers that name their columns
    return rows


# --- 1. routes, settings, commands -----------------------------------------------------------------

_ROUTE = re.compile(r"`(GET|POST|PUT|PATCH|DELETE) (/[^`\s?]*)")
_PREFIX = "/api/v1"


def _normal(path):
    if path.startswith(_PREFIX + "/"):
        path = path[len(_PREFIX):]
    return re.sub(r"<[^>]+>", "<>", path.rstrip("/") or "/")


def _app_routes(app):
    routes = set()
    for rule in app.url_map.iter_rules():
        # the interface's own paths (`/` and its fallback) are pages, not routes of the API
        if rule.endpoint == "core.spa":
            continue
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            routes.add((method, _normal(rule.rule)))
    return routes


def _documented_routes(paths):
    found = {}
    for path in paths:
        for method, route in _ROUTE.findall(_read(path)):
            # UCM's own routes (`/api/v2/...`) are the instance's, not the console's
            if route.startswith("/api/v2"):
                continue
            found.setdefault((method, _normal(route)), _rel(path))
    return found


def test_every_documented_route_exists(app):
    routes = _app_routes(app)
    cited = _documented_routes(PUBLIC)
    assert sorted(f"{m} {r} ({where})" for (m, r), where in cited.items() if (m, r) not in routes) == []
    in_api = _documented_routes([DOCS / "API.md"])
    assert sorted(f"{m} {r}" for m, r in routes if (m, r) not in in_api) == []


class _Recorder(dict):
    """An environment that remembers every name the configuration asked for."""

    def __init__(self, values):
        super().__init__(values)
        self.asked = set()

    def get(self, key, default=None):
        self.asked.add(key)
        return super().get(key, default)

    def __getitem__(self, key):
        self.asked.add(key)
        return super().__getitem__(key)

    def __contains__(self, key):
        self.asked.add(key)
        return super().__contains__(key)


_VARIABLE = re.compile(r"\bCONSOLE_[A-Z0-9_]+")
_FILE_SUFFIX = {"css", "js", "jsx", "py", "md", "json", "csv", "txt", "pem", "key", "db", "yml", "sh", "lock",
                "png", "svg", "toml", "html", "new", "spec"}


def _compose_variables():
    found = set()
    for compose in ROOT.glob("docker-compose*.yml"):
        found |= set(re.findall(r"\$\{(CONSOLE_[A-Z0-9_]+)", _read(compose)))
    return found


def test_every_documented_setting_exists(app, tmp_path):
    env = _Recorder({"CONSOLE_DATA_DIR": str(tmp_path / "data")})
    load_config(env)
    read = {name for name in env.asked if name.startswith("CONSOLE_")}
    known = read | _compose_variables()
    for path in PUBLIC:
        if path in FOR_DEVELOPERS:
            continue
        unknown = sorted(set(_VARIABLE.findall(_read(path))) - known)
        assert unknown == [], f"{_rel(path)} names variables the console does not read: {unknown}"
    install = set(_VARIABLE.findall(_read(DOCS / "INSTALL.md")))
    assert sorted(read - install) == [], "variables read by the console and missing from INSTALL.md"

    registry = set(settings.REGISTRY)
    namespaces = {key.split(".")[0] for key in registry}
    for path in PUBLIC:
        for token in re.findall(r"`([a-z_]+)\.([a-z_]+)`", _read(path)):
            key = ".".join(token)
            if token[0] in namespaces and token[1] not in _FILE_SUFFIX:
                assert key in registry, f"{_rel(path)} names a setting that does not exist: {key}"
    table = {c[0].strip("`") for c in _table_rows(_section(DOCS / "ADMIN_GUIDE.md", "Console settings"))}
    assert sorted(registry - table) == [], "settings missing from the table of ADMIN_GUIDE.md"
    assert sorted(table - registry - {"Setting"}) == []


def _commands():
    for name in SUBPACKAGES:
        importlib.import_module(f"ucm_console.{name}")
    options = {}
    for name, cmd in cli.COMMANDS.items():
        parser = argparse.ArgumentParser()
        if cmd.configure:
            cmd.configure(parser)
        options[name] = set(parser._option_string_actions)
    return options


def test_every_documented_cli_command_exists():
    commands = _commands()
    assert commands
    documented = set()
    for path in PUBLIC:
        for name, rest in re.findall(r"python -m ucm_console ([a-z][a-z-]*)([^`\n]*)", _read(path)):
            assert name in commands, f"{_rel(path)} names a command that does not exist: {name}"
            documented.add(name)
            for option in re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", rest):
                assert option in commands[name], f"{_rel(path)}: {name} has no option {option}"
    assert sorted(set(commands) - documented) == [], "commands nowhere documented"


# --- 2. links, forbidden text, example addresses -----------------------------------------------------

def _slug(heading):
    # GitHub's anchors: lower case, punctuation dropped, spaces turned to hyphens
    heading = re.sub(r"`", "", heading.strip().lower())
    kept = "".join(c for c in heading if c in " -_" or unicodedata.category(c)[0] in "LN")
    return kept.replace(" ", "-")


def _anchors(path):
    anchors, seen = set(), {}
    in_code = False
    for line in _read(path).splitlines():
        if line.startswith("```"):
            in_code = not in_code
        m = None if in_code else re.match(r"#+ (.*)", line)
        if m:
            slug = _slug(m.group(1))
            count = seen.get(slug, 0)
            anchors.add(slug if count == 0 else f"{slug}-{count}")
            seen[slug] = count + 1
    return anchors


def test_internal_links_resolve():
    assert (DOCS / "README.md").is_file() and (DOCS / "UPGRADE.md").is_file()
    broken = []
    for path in PUBLIC:
        for target in re.findall(r"\]\(([^)\s]+)\)", _read(path)):
            if re.match(r"[a-z]+:", target):
                continue
            file_part, _, anchor = target.partition("#")
            dest = (path.parent / file_part).resolve() if file_part else path
            if not dest.exists():
                broken.append(f"{_rel(path)}: {target}")
            elif anchor and dest.suffix == ".md" and anchor not in _anchors(dest):
                broken.append(f"{_rel(path)}: {target} (no such heading)")
    # every page of docs/ is reachable from its table of contents
    listed = set(re.findall(r"\]\(([A-Z_]+\.md)\)", _read(DOCS / "README.md")))
    assert broken == []
    assert sorted(p.name for p in DOCS.glob("*.md") if p.name != "README.md" and p.name not in listed) == []


# SHA-256 prefixes of the names that never leave the project: hosts, code names, assistants, instruction files
_FORBIDDEN = {
    "9e8f7f75621a11db", "168a3276263242e0", "74460bb4cfb427c0", "30318e793178c2e1", "2e2806a071e72020",
    "e2fe152ee8ff8095", "8c9d7fc49d84463c", "367a2e980325770c", "951eafd24750bed9", "bccc86317c281a19",
    "b951327c37d8a1ed", "c857d09db23e6822", "e12ce8285efc67c6", "09cf980b5ff304ac", "c9ad8f2cc1294afa",
    "5a5110ebe1544b31", "693b286515bd1dd0", "671ebb7c3640ee3c", "c3995c448af7b04d", "b66278bafe54deb0",
}
_FORBIDDEN_TEXT = ("\u2014", "/root/", "/home/")


def _digest(word):
    return hashlib.sha256(word.encode()).hexdigest()[:16]


def _words(text_):
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9_.-]*", text_):
        token = token.lower().strip(".-")
        # every run of consecutive segments between dots and dashes, separators kept: `a.b.example.com` holds
        # `example.com`, `host.lan` holds `host`, `ucm-my-host-2` holds `my-host`
        pieces = re.split(r"([.-])", token)
        for i in range(0, len(pieces), 2):
            for j in range(i, len(pieces), 2):
                yield "".join(pieces[i:j + 1])


def _holds_internal_name(body, forbidden=_FORBIDDEN):
    return any(_digest(word) in forbidden for word in set(_words(body)))


def test_no_em_dash_and_no_internal_host():
    found = []
    for path in PUBLIC:
        body = _read(path)
        found += [f"{_rel(path)}: {text_!r}" for text_ in _FORBIDDEN_TEXT if text_ in body]
        if _holds_internal_name(body):
            found.append(f"{_rel(path)}: a name kept inside the project")
    assert found == []


def test_internal_name_is_found_inside_a_longer_name():
    # a made-up name stands for the real ones, which never appear in the repository
    forbidden = {_digest("hiddenhost")}
    for body in ("on hiddenhost.lan", "run ucm-hiddenhost-2", "see a.hiddenhost-b.example.com", "Hiddenhost."):
        assert _holds_internal_name(body, forbidden), body
    for body in ("hiddenhosts", "the hidden host", "hidden-host.lan"):
        assert not _holds_internal_name(body, forbidden), body


def test_internal_name_with_a_dash_is_found_inside_a_longer_name():
    forbidden = {_digest("hidden-host")}
    for body in ("run ucm-hidden-host-2", "on hidden-host.lan", "see a.hidden-host.example.com", "x-hidden-host"):
        assert _holds_internal_name(body, forbidden), body
    for body in ("hidden-hosts", "hidden host", "hiddenhost", "hidden.host"):
        assert not _holds_internal_name(body, forbidden), body


_DOC_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32"))
_IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?:/\d{1,2})?(?![\w.])")
_IPV6 = re.compile(r"(?<![\w:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?:/\d{1,3})?(?![\w:])")
_EXAMPLE_HOST = re.compile(r"(^|\.)(example\.(com|net|org)|[a-z0-9-]+\.(example|test))$|^localhost$")
_LINKED_SITES = {"github.com", "docs.astral.sh"}


def _addresses(text_):
    for token in _IPV4.findall(text_) + _IPV6.findall(text_):
        try:
            yield token, ipaddress.ip_network(token, strict=False)
        except ValueError:
            continue


def test_examples_use_documentation_ranges():
    wrong = []
    for path in PUBLIC:
        body = _read(path)
        for token, net in _addresses(body):
            # the unspecified and loopback addresses are fixed values (a default bind, a local server), not examples
            fixed = net.network_address.is_unspecified or net.network_address.is_loopback
            if not fixed and not any(net.subnet_of(d) for d in _DOC_NETWORKS if d.version == net.version):
                wrong.append(f"{_rel(path)}: {token}")
        for host in re.findall(r"https?://(?:[^@/\s`]*@)?([^/\s`:)>\]]+)", body):
            host = host.lower()
            if "." not in host or host in _LINKED_SITES or _EXAMPLE_HOST.search(host):
                continue
            try:
                ipaddress.ip_address(host)
                continue
            except ValueError:
                wrong.append(f"{_rel(path)}: {host}")
    assert wrong == []


# --- 3. scopes -----------------------------------------------------------------------------------------

def _scope_rows():
    rows = {}
    for cells in _table_rows(_section(DOCS / "SECURITY.md", "What the key can do")):
        scopes = re.findall(r"`([^`]+)`", cells[0])
        if scopes and len(cells) > 1:
            for scope in scopes:
                rows[scope] = cells[1].lower()
    return rows


def _reading(*scopes):
    return KeyReading(generation=RECENT, scopes=scopes, key_id=1, found=True, expires_at=None, key_prefix=None,
                      allowed_networks=("192.0.2.1/32",), list_forbidden=False, certificate=None)


def test_scopes_listed_in_security_match_the_width_list():
    rows = _scope_rows()
    required = {s for s, status in rows.items() if status.startswith("required")}
    admitted = {s for s, status in rows.items() if status.startswith(("required", "admitted"))}
    warned = {s for s, status in rows.items() if "warning" in status}
    refused = {s for s, status in rows.items() if status.startswith("refused")}
    assert required == {width.REQUIRED}
    assert admitted == set(width.ADMITTED)
    assert warned == set(width.WARNED)
    assert refused and not refused & admitted
    for scope in sorted(refused):
        assert width.judge(_reading(width.REQUIRED, scope), ha=False, now=0).refused == (scope,), scope
    for scope in sorted(admitted):
        assert width.judge(_reading(width.REQUIRED, scope), ha=False, now=0).accepted, scope


# --- 4. thresholds -----------------------------------------------------------------------------------

# each row of the thresholds table of POSTURE.md and the value of posture/rules.py it states
_THRESHOLDS = {
    "Console key expiring soon": [rules.KEY_WATCH_DAYS],
    "Instance TLS certificate expiring soon": [rules.TLS_WATCH_DAYS],
    "CA expiring, action": [rules.CA_EXPIRY_CRITICAL_DAYS],
    "CA expiring, watch": [rules.CA_EXPIRY_WARNING_DAYS],
    "Default backup objective": [rules.DEFAULT_BACKUP_HOURS],
    "Preset objective of `env:production`": [rules.PRESET_OBJECTIVES["env:production"]],
    "Longest backup objective": [rules.MAX_BACKUP_HOURS],
    "Builds behind for a watch": [rules.VERSION_WATCH_BEHIND],
    "Builds behind for an action": [rules.VERSION_ACTION_BEHIND],
    "Expiry horizons": list(rules.EXPIRY_HORIZONS),
    "Default expiry horizon": [rules.DEFAULT_HORIZON],
}


def test_posture_thresholds_in_docs_match_rules():
    rows = _table_rows(_section(DOCS / "POSTURE.md", "Thresholds"))
    table = {cells[0]: [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", cells[1])][:len(
        _THRESHOLDS.get(cells[0], []))] for cells in rows if cells[0] != "Threshold"}
    assert table == _THRESHOLDS
    assert sorted(set(rules.PRESET_OBJECTIVES)) == ["env:production"]


def test_history_retention_in_docs_matches_the_purge():
    for name in ("SECURITY.md", "REPORTS.md", "API.md"):
        assert f"{history.KEEP_DAYS} days" in _read(DOCS / name), name


# --- what the console holds ----------------------------------------------------------------------------

_CREDENTIAL = re.compile(r"password|secret|private|api_key|passphrase|archive")
# a flag whose name says password, holding none
_FLAGS = {"operators.must_change_password"}


def test_secrets_held_are_those_security_lists(app):
    section = _section(DOCS / "SECURITY.md", "What the console holds")
    rows = {cells[0].strip("`"): cells[1].lower() for cells in _table_rows(section)
            if re.fullmatch(r"`[a-z_]+\.[a-z_]+`", cells[0])}
    sealed_doc = {column for column, how in rows.items() if how.startswith("sealed")}
    engine = db.engine_of(app)
    with engine.connect() as conn:
        sealed = {f"{t}.{c}" for t, c in conn.execute(text("SELECT table_name, column_name FROM sealed_columns"))}
    assert sealed_doc == sealed
    columns = {f"{table}.{column['name']}" for table in inspect(engine).get_table_names()
               for column in inspect(engine).get_columns(table)}
    assert sorted(set(rows) - columns) == []
    # a column whose name says it holds a credential is one the table lists, with how it is kept
    assert sorted(c for c in columns if _CREDENTIAL.search(c.split(".")[1]) and c not in set(rows) | _FLAGS) == []
