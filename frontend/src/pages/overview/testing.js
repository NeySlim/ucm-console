// Answers of GET /posture/overview and /posture/expiry recorded on the simulated fleet of E1 (whole fleet and
// scope client:a), for the overview's tests; NOW is the moment they were read.
export const NOW = Date.parse('2026-12-03T18:45:00Z')

export const OVERVIEW = {
  "dimensions": ["availability", "expiry", "backup", "version", "compliance", "link"],
  "horizon": [
    {"days": 30, "entries": 2},
    {"days": 90, "entries": 9},
    {"days": 365, "entries": 26},
  ],
  "matrix": [
    {"dimensions": {"availability": {"code": "up", "params": {}, "verdict": "ok"}, "backup": {"code": "backup_too_old", "params": {"age_hours": 46, "last_archive_at": "2026-12-01T20:44:53+00:00", "objective_hours": 24}, "verdict": "watch"}, "compliance": {"code": "fips_not_requested", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 20, "expired": 0, "next_expiry": "2026-12-24T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_no_network", "params": {}, "verdict": "watch"}, "version": {"code": "version_behind", "params": {"behind": 1, "current": "3.5", "version": "3.4"}, "verdict": "watch"}}, "instance_id": 4, "labels": ["env:production", "site:lyon"], "name": "Branch office", "worst": "watch"},
    {"dimensions": {"availability": {"code": "availability_not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}, "backup": {"code": "not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}, "compliance": {"code": "not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}, "expiry": {"code": "not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}, "link": {"code": "link_tls_mismatch", "params": {}, "verdict": "action"}, "version": {"code": "not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}}, "instance_id": 5, "labels": ["client:a", "env:production"], "name": "Client A", "worst": "action"},
    {"dimensions": {"availability": {"code": "up", "params": {}, "verdict": "ok"}, "backup": {"code": "backup_failed", "params": {"last_outcome_at": "2026-11-24T18:44:53Z"}, "verdict": "action"}, "compliance": {"code": "fips_not_requested", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 209, "expired": 0, "next_expiry": "2027-07-01T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_no_network", "params": {}, "verdict": "watch"}, "version": {"code": "version_current", "params": {"behind": 0, "current": "3.5", "version": "3.5"}, "verdict": "ok"}}, "instance_id": 6, "labels": ["client:a", "env:production", "role:dr"], "name": "Client A, recovery site", "worst": "action"},
    {"dimensions": {"availability": {"code": "up", "params": {}, "verdict": "ok"}, "backup": {"code": "backup_ok", "params": {"age_hours": 3, "last_archive_at": "2026-12-03T15:44:53+00:00", "objective_hours": 24}, "verdict": "ok"}, "compliance": {"code": "fips_active", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 819, "expired": 0, "next_expiry": "2029-03-02T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_expires_soon", "params": {"days": 8, "expires_at": "2026-12-12T18:44:19+00:00"}, "verdict": "watch"}, "version": {"code": "version_current", "params": {"behind": 0, "current": "3.5", "version": "3.5"}, "verdict": "ok"}}, "instance_id": 7, "labels": ["client:b", "env:production", "fips"], "name": "Client B", "worst": "watch"},
    {"dimensions": {"availability": {"code": "down", "params": {"since": "2026-12-03T18:44:54+00:00"}, "verdict": "action"}, "backup": {"code": "not_read", "params": {"state": "down"}, "verdict": "unread"}, "compliance": {"code": "not_read", "params": {"state": "down"}, "verdict": "unread"}, "expiry": {"code": "not_read", "params": {"state": "down"}, "verdict": "unread"}, "link": {"code": "link_not_read", "params": {"state": "down"}, "verdict": "unread"}, "version": {"code": "not_read", "params": {"state": "down"}, "verdict": "unread"}}, "instance_id": 10, "labels": ["env:edge", "site:remote"], "name": "Edge container", "worst": "action"},
    {"dimensions": {"availability": {"code": "up", "params": {"answering_nodes": 2, "nodes": 2}, "verdict": "ok"}, "backup": {"code": "backup_ok", "params": {"age_hours": 7, "last_archive_at": "2026-12-03T11:44:53+00:00", "objective_hours": 24}, "verdict": "ok"}, "compliance": {"code": "fips_active", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 539, "expired": 0, "next_expiry": "2028-05-26T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_no_network", "params": {}, "verdict": "watch"}, "version": {"code": "version_behind", "params": {"behind": 1, "current": "3.5", "version": "3.4"}, "verdict": "watch"}}, "instance_id": 2, "labels": ["env:production", "fips", "site:frankfurt"], "name": "Issuing EU", "worst": "watch"},
    {"dimensions": {"availability": {"code": "nodes_not_answering", "params": {"answering_nodes": 2, "nodes": 3}, "verdict": "watch"}, "backup": {"code": "backup_ok", "params": {"age_hours": 30, "last_archive_at": "2026-12-02T12:44:53+00:00", "objective_hours": 168}, "verdict": "ok"}, "compliance": {"code": "fips_not_requested", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 289, "expired": 0, "next_expiry": "2027-09-19T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_no_network", "params": {}, "verdict": "watch"}, "version": {"code": "version_current", "params": {"behind": 0, "current": "3.5", "version": "3.5"}, "verdict": "ok"}}, "instance_id": 9, "labels": ["env:lab"], "name": "Lab cluster", "worst": "watch"},
    {"dimensions": {"availability": {"code": "availability_not_read", "params": {"state": "unsupported"}, "verdict": "unread"}, "backup": {"code": "not_read", "params": {"state": "unsupported"}, "verdict": "unread"}, "compliance": {"code": "not_read", "params": {"state": "unsupported"}, "verdict": "unread"}, "expiry": {"code": "not_read", "params": {"state": "unsupported"}, "verdict": "unread"}, "link": {"code": "link_not_read", "params": {"state": "unsupported"}, "verdict": "unread"}, "version": {"code": "version_unsupported", "params": {}, "verdict": "action"}}, "instance_id": 12, "labels": ["env:production", "to-retire"], "name": "Legacy", "worst": "action"},
    {"dimensions": {"availability": {"code": "availability_not_read", "params": {"state": "auth_failed"}, "verdict": "unread"}, "backup": {"code": "not_read", "params": {"state": "auth_failed"}, "verdict": "unread"}, "compliance": {"code": "not_read", "params": {"state": "auth_failed"}, "verdict": "unread"}, "expiry": {"code": "not_read", "params": {"state": "auth_failed"}, "verdict": "unread"}, "link": {"code": "link_auth_failed", "params": {}, "verdict": "action"}, "version": {"code": "not_read", "params": {"state": "auth_failed"}, "verdict": "unread"}}, "instance_id": 11, "labels": ["env:lab", "partner"], "name": "Partner sandbox", "worst": "action"},
    {"dimensions": {"availability": {"code": "up", "params": {"answering_nodes": 3, "nodes": 3}, "verdict": "ok"}, "backup": {"code": "backup_ok", "params": {"age_hours": 5, "last_archive_at": "2026-12-03T13:44:53+00:00", "objective_hours": 24}, "verdict": "ok"}, "compliance": {"code": "fips_not_requested", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 74, "expired": 0, "next_expiry": "2027-02-16T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_no_network", "params": {}, "verdict": "watch"}, "version": {"code": "version_behind", "params": {"behind": 1, "current": "3.5", "version": "3.4"}, "verdict": "watch"}}, "instance_id": 1, "labels": ["env:production", "site:paris"], "name": "Production PKI", "worst": "watch"},
    {"dimensions": {"availability": {"code": "up", "params": {}, "verdict": "ok"}, "backup": {"code": "backup_ok", "params": {"age_hours": 20, "last_archive_at": "2026-12-02T22:44:53+00:00", "objective_hours": 24}, "verdict": "ok"}, "compliance": {"code": "fips_not_requested", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 1809, "expired": 0, "next_expiry": "2031-11-17T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_no_network", "params": {}, "verdict": "watch"}, "version": {"code": "version_behind", "params": {"behind": 1, "current": "3.5", "version": "3.4"}, "verdict": "watch"}}, "instance_id": 3, "labels": ["env:production", "tier:root"], "name": "Root authority", "worst": "watch"},
    {"dimensions": {"availability": {"code": "maintenance", "params": {"answering_nodes": 2, "nodes": 2}, "verdict": "watch"}, "backup": {"code": "backup_ok", "params": {"age_hours": 11, "last_archive_at": "2026-12-03T07:44:53+00:00", "objective_hours": 168}, "verdict": "ok"}, "compliance": {"code": "fips_not_requested", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 399, "expired": 0, "next_expiry": "2028-01-07T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_no_network", "params": {}, "verdict": "watch"}, "version": {"code": "version_behind", "params": {"behind": 1, "current": "3.5", "version": "3.4"}, "verdict": "watch"}}, "instance_id": 8, "labels": ["env:staging"], "name": "Staging", "worst": "watch"},
  ],
  "queue": [
    {"dimension": "backup", "instance_id": 6, "name": "Client A, recovery site", "nature": "backup_failed", "params": {"last_outcome_at": "2026-11-24T18:44:53Z"}, "since": "2026-12-03T18:44:21+00:00", "verdict": "action"},
    {"dimension": "version", "instance_id": 12, "name": "Legacy", "nature": "version_unsupported", "params": {}, "since": "2026-12-03T18:44:22+00:00", "verdict": "action"},
    {"dimension": "link", "instance_id": 11, "name": "Partner sandbox", "nature": "link_auth_failed", "params": {}, "since": "2026-12-03T18:44:22+00:00", "verdict": "action"},
    {"dimension": "link", "instance_id": 5, "name": "Client A", "nature": "link_tls_mismatch", "params": {}, "since": "2026-12-03T18:44:32+00:00", "verdict": "action"},
    {"dimension": "availability", "instance_id": 10, "name": "Edge container", "nature": "down", "params": {"since": "2026-12-03T18:44:54+00:00"}, "since": "2026-12-03T18:44:54+00:00", "verdict": "action"},
    {"dimension": "backup", "instance_id": 4, "name": "Branch office", "nature": "backup_too_old", "params": {"age_hours": 46, "last_archive_at": "2026-12-01T20:44:53+00:00", "objective_hours": 24}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 4, "name": "Branch office", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 6, "name": "Client A, recovery site", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 7, "name": "Client B", "nature": "key_expires_soon", "params": {"days": 8, "expires_at": "2026-12-12T18:44:19+00:00"}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 7, "name": "Client B", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 2, "name": "Issuing EU", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 1, "name": "Production PKI", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 3, "name": "Root authority", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "availability", "instance_id": 8, "name": "Staging", "nature": "maintenance", "params": {"answering_nodes": 2, "nodes": 2}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 8, "name": "Staging", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 8, "name": "Staging", "nature": "tls_expires_soon", "params": {"days": 33, "expires_at": "2027-01-06T18:44:19+00:00"}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
    {"dimension": "availability", "instance_id": 9, "name": "Lab cluster", "nature": "nodes_not_answering", "params": {"answering_nodes": 2, "nodes": 3}, "since": "2026-12-03T18:44:22+00:00", "verdict": "watch"},
    {"dimension": "link", "instance_id": 9, "name": "Lab cluster", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:22+00:00", "verdict": "watch"},
  ],
  "tiles": {"by_dimension": {"availability": {"action": 1, "ok": 6, "unread": 3, "watch": 2}, "backup": {"action": 1, "ok": 6, "unread": 4, "watch": 1}, "compliance": {"action": 0, "ok": 8, "unread": 4, "watch": 0}, "expiry": {"action": 0, "ok": 8, "unread": 4, "watch": 0}, "link": {"action": 2, "ok": 0, "unread": 2, "watch": 8}, "version": {"action": 1, "ok": 3, "unread": 3, "watch": 5}}, "by_worst": {"action": 5, "ok": 0, "unread": 0, "watch": 7}, "instances": 12, "queue_actions": 5, "queue_watches": 13},
  "versions": {"current": {"stable": {"instance_id": 1, "name": "Production PKI", "source": "announced", "version": "3.5"}}, "distribution": [{"instances": 1, "version": "3.3"}, {"instances": 5, "version": "3.4"}, {"instances": 4, "version": "3.5"}, {"instances": 2, "version": null}]},
}

export const SCOPED = {
  "dimensions": ["availability", "expiry", "backup", "version", "compliance", "link"],
  "horizon": [
    {"days": 30, "entries": 0},
    {"days": 90, "entries": 1},
    {"days": 365, "entries": 6},
  ],
  "matrix": [
    {"dimensions": {"availability": {"code": "availability_not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}, "backup": {"code": "not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}, "compliance": {"code": "not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}, "expiry": {"code": "not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}, "link": {"code": "link_tls_mismatch", "params": {}, "verdict": "action"}, "version": {"code": "not_read", "params": {"state": "tls_mismatch"}, "verdict": "unread"}}, "instance_id": 5, "labels": ["client:a", "env:production"], "name": "Client A", "worst": "action"},
    {"dimensions": {"availability": {"code": "up", "params": {}, "verdict": "ok"}, "backup": {"code": "backup_failed", "params": {"last_outcome_at": "2026-11-24T18:44:53Z"}, "verdict": "action"}, "compliance": {"code": "fips_not_requested", "params": {}, "verdict": "ok"}, "expiry": {"code": "ca_ok", "params": {"days": 209, "expired": 0, "next_expiry": "2027-07-01T18:44:53+00:00"}, "verdict": "ok"}, "link": {"code": "key_no_network", "params": {}, "verdict": "watch"}, "version": {"code": "version_current", "params": {"behind": 0, "current": "3.5", "version": "3.5"}, "verdict": "ok"}}, "instance_id": 6, "labels": ["client:a", "env:production", "role:dr"], "name": "Client A, recovery site", "worst": "action"},
  ],
  "queue": [
    {"dimension": "backup", "instance_id": 6, "name": "Client A, recovery site", "nature": "backup_failed", "params": {"last_outcome_at": "2026-11-24T18:44:53Z"}, "since": "2026-12-03T18:44:21+00:00", "verdict": "action"},
    {"dimension": "link", "instance_id": 5, "name": "Client A", "nature": "link_tls_mismatch", "params": {}, "since": "2026-12-03T18:44:32+00:00", "verdict": "action"},
    {"dimension": "link", "instance_id": 6, "name": "Client A, recovery site", "nature": "key_no_network", "params": {}, "since": "2026-12-03T18:44:21+00:00", "verdict": "watch"},
  ],
  "tiles": {"by_dimension": {"availability": {"action": 0, "ok": 1, "unread": 1, "watch": 0}, "backup": {"action": 1, "ok": 0, "unread": 1, "watch": 0}, "compliance": {"action": 0, "ok": 1, "unread": 1, "watch": 0}, "expiry": {"action": 0, "ok": 1, "unread": 1, "watch": 0}, "link": {"action": 1, "ok": 0, "unread": 0, "watch": 1}, "version": {"action": 0, "ok": 1, "unread": 1, "watch": 0}}, "by_worst": {"action": 2, "ok": 0, "unread": 0, "watch": 0}, "instances": 2, "queue_actions": 2, "queue_watches": 1},
  "versions": {"current": {"stable": {"instance_id": 1, "name": "Production PKI", "source": "announced", "version": "3.5"}}, "distribution": [{"instances": 2, "version": "3.5"}]},
}

export const EXPIRIES = [
  {"days": 8, "expires_at": "2026-12-12T18:44:19+00:00", "instance_id": 7, "kind": "console_key", "name": "Client B", "renewal": "by_hand_on_the_instance"},
  {"days": 20, "expires_at": "2026-12-24T18:44:53+00:00", "expiring_365_days": 0, "expiring_90_days": 0, "fresh": true, "instance_id": 4, "kind": "ca", "name": "Branch office", "renewal": "on_the_instance"},
  {"days": 33, "expires_at": "2027-01-06T18:44:19+00:00", "instance_id": 8, "kind": "tls_certificate", "name": "Staging", "renewal": "on_the_instance"},
  {"days": 43, "expires_at": "2027-01-16T18:44:19+00:00", "instance_id": 10, "kind": "console_key", "name": "Edge container", "renewal": "by_hand_on_the_instance"},
  {"days": 64, "expires_at": "2027-02-06T18:44:19+00:00", "instance_id": 4, "kind": "tls_certificate", "name": "Branch office", "renewal": "on_the_instance"},
  {"days": 74, "expires_at": "2027-02-16T18:44:53+00:00", "expiring_365_days": 0, "expiring_90_days": 0, "fresh": true, "instance_id": 1, "kind": "ca", "name": "Production PKI", "renewal": "on_the_instance"},
  {"days": 79, "expires_at": "2027-02-21T18:44:19+00:00", "instance_id": 10, "kind": "tls_certificate", "name": "Edge container", "renewal": "on_the_instance"},
  {"days": 87, "expires_at": "2027-03-01T18:44:19+00:00", "instance_id": 1, "kind": "console_key", "name": "Production PKI", "renewal": "by_hand_on_the_instance"},
  {"days": 89, "expires_at": "2027-03-03T18:44:23+00:00", "instance_id": 5, "kind": "tls_certificate", "name": "Client A", "renewal": "on_the_instance"},
  {"days": 119, "expires_at": "2027-04-02T18:44:19+00:00", "instance_id": 4, "kind": "console_key", "name": "Branch office", "renewal": "by_hand_on_the_instance"},
  {"days": 119, "expires_at": "2027-04-02T18:44:19+00:00", "instance_id": 3, "kind": "tls_certificate", "name": "Root authority", "renewal": "on_the_instance"},
  {"days": 149, "expires_at": "2027-05-02T18:44:19+00:00", "instance_id": 7, "kind": "tls_certificate", "name": "Client B", "renewal": "on_the_instance"},
  {"days": 162, "expires_at": "2027-05-15T18:44:19+00:00", "instance_id": 2, "kind": "console_key", "name": "Issuing EU", "renewal": "by_hand_on_the_instance"},
  {"days": 189, "expires_at": "2027-06-11T18:44:19+00:00", "instance_id": 6, "kind": "tls_certificate", "name": "Client A, recovery site", "renewal": "on_the_instance"},
  {"days": 199, "expires_at": "2027-06-21T18:44:19+00:00", "instance_id": 5, "kind": "console_key", "name": "Client A", "renewal": "by_hand_on_the_instance"},
  {"days": 199, "expires_at": "2027-06-21T18:44:19+00:00", "instance_id": 6, "kind": "console_key", "name": "Client A, recovery site", "renewal": "by_hand_on_the_instance"},
  {"days": 209, "expires_at": "2027-07-01T18:44:19+00:00", "instance_id": 1, "kind": "tls_certificate", "name": "Production PKI", "renewal": "on_the_instance"},
  {"days": 209, "expires_at": "2027-07-01T18:44:21+00:00", "expiring_365_days": 0, "expiring_90_days": 0, "fresh": false, "instance_id": 5, "kind": "ca", "name": "Client A", "renewal": "on_the_instance"},
  {"days": 209, "expires_at": "2027-07-01T18:44:53+00:00", "expiring_365_days": 0, "expiring_90_days": 0, "fresh": true, "instance_id": 6, "kind": "ca", "name": "Client A, recovery site", "renewal": "on_the_instance"},
  {"days": 239, "expires_at": "2027-07-31T18:44:19+00:00", "instance_id": 3, "kind": "console_key", "name": "Root authority", "renewal": "by_hand_on_the_instance"},
  {"days": 259, "expires_at": "2027-08-20T18:44:19+00:00", "instance_id": 9, "kind": "tls_certificate", "name": "Lab cluster", "renewal": "on_the_instance"},
  {"days": 289, "expires_at": "2027-09-19T18:44:53+00:00", "expiring_365_days": 0, "expiring_90_days": 0, "fresh": true, "instance_id": 9, "kind": "ca", "name": "Lab cluster", "renewal": "on_the_instance"},
  {"days": 299, "expires_at": "2027-09-29T18:44:19+00:00", "instance_id": 8, "kind": "console_key", "name": "Staging", "renewal": "by_hand_on_the_instance"},
  {"days": 300, "expires_at": "2027-09-30T18:44:19+00:00", "instance_id": 2, "kind": "tls_certificate", "name": "Issuing EU", "renewal": "on_the_instance"},
  {"days": 309, "expires_at": "2027-10-09T18:44:19+00:00", "instance_id": 9, "kind": "console_key", "name": "Lab cluster", "renewal": "by_hand_on_the_instance"},
  {"days": 339, "expires_at": "2027-11-08T18:44:19+00:00", "instance_id": 11, "kind": "tls_certificate", "name": "Partner sandbox", "renewal": "on_the_instance"},
]

export const EMPTY = {
  dimensions: OVERVIEW.dimensions,
  tiles: { instances: 0, by_worst: { ok: 0, watch: 0, action: 0, unread: 0 }, by_dimension: {}, queue_actions: 0, queue_watches: 0 },
  queue: [],
  matrix: [],
  horizon: [{ days: 30, entries: 0 }, { days: 90, entries: 0 }, { days: 365, entries: 0 }],
  versions: { current: {}, distribution: [] },
}
