"""The thresholds and tables of the posture verdicts, named once; a later lot changes them here."""
from ..collector import states

OK = "ok"
WATCH = "watch"
ACTION = "action"
UNREAD = "unread"
VERDICTS = (OK, WATCH, ACTION, UNREAD)
# the worst verdict of an instance: an action first, then a watch, then what was not read
SEVERITY = {ACTION: 3, WATCH: 2, UNREAD: 1, OK: 0}

AVAILABILITY = "availability"
EXPIRY = "expiry"
REVOCATION = "revocation"
BACKUP = "backup"
VERSION = "version"
COMPLIANCE = "compliance"
LINK = "link"
DIMENSIONS = (AVAILABILITY, EXPIRY, REVOCATION, BACKUP, VERSION, COMPLIANCE, LINK)
# revocation waits for its data (I10): always unread, never in a worst verdict nor in a fleet answer
FLEET_DIMENSIONS = tuple(d for d in DIMENSIONS if d != REVOCATION)

# availability of an instance that answered
AVAILABILITY_BY_STATE = {
    states.UP: OK,
    states.DEGRADED: WATCH, states.MAINTENANCE: WATCH,
    states.SAFE_MODE: ACTION, states.DOWN: ACTION,
}
# the console's link to the instance is broken: an operator must act
LINK_ACTION_STATES = (states.AUTH_FAILED, states.TLS_MISMATCH, states.IDENTITY_CHANGED)

KEY_WATCH_DAYS = 14          # console key expiring in less than this
TLS_WATCH_DAYS = 45          # the instance's TLS certificate expiring in less than this

# UCM's own thresholds (dashboard_aggregates.py): the instance counts its active CAs under them
CA_EXPIRY_CRITICAL_DAYS = 90
CA_EXPIRY_WARNING_DAYS = 365
CA_CRITICAL_COUNT = "expiring_90_days"
CA_WARNING_COUNT = "expiring_365_days"

DEFAULT_BACKUP_HOURS = 7 * 24
PRESET_OBJECTIVES = {"env:production": 24}
MAX_BACKUP_HOURS = 24 * 3650
BACKUP_FAILED = "failed"

VERSION_WATCH_BEHIND = 1     # builds behind the current version, same Major
VERSION_ACTION_BEHIND = 2

EXPIRY_HORIZONS = (30, 90, 365)
DEFAULT_HORIZON = 90
# how each kind of expiry is renewed
RENEWAL = {"ca": "on_the_instance", "console_key": "by_hand_on_the_instance", "tls_certificate": "on_the_instance"}

LEGACY_WARNING = "posture.legacy_warning"
