# Alerts

An alert is raised for a cause of the queue "To handle" (see [POSTURE.md](POSTURE.md)) that lasts, and closes itself when the instance says the cause is gone. Nothing leaves the console at present: alerts are read in the interface and through [the API](API.md#alerts).

## Natures and severities

One alert per cause: the nature is the cause's phrase code (`backup_failed`, `ca_expiring_critical`, `key_expires_soon`, ...) and the dimension it belongs to. Its severity is the verdict of the cause:

- `action`: action required.
- `watch`: to watch.

The alerts follow the queue exactly. In particular a version one build behind is a watch of the Version dimension, which the queue does not list, so it raises no alert; two builds behind or more is an action and does.

## Life of an alert

- **Opened** when the cause has been seen by three polls in a row. Two reads open nothing, and a cause that appears and disappears faster does not open or close anything.
- **Suspended instance.** A poll that finds the instance in `tls_mismatch` or `identity_changed` opens the alert of its link cause at once (`concordant_reads` = 1): the state decides, not the nature. A changed TLS certificate or identity opens its alert at the first poll: the console then stops polling the instance until an administrator confirms. During the suspension no other cause moves either way. Closing is unchanged: three clean polls after the confirmation; the confirmation alone closes nothing, and an acknowledged alert stays acknowledged if the mismatch comes back after the confirmation.
- **Closed** when the cause has been absent from three polls in a row, for both severities. No operator gesture closes an alert. A poll that could not read a dimension wholly (data not fresh or not understood) counts neither way for its causes, even once the queue closed them.
- **One live alert per cause.** A cause that comes back after the alert closed opens a new alert, again after three reads (at the first poll for the link cause of a suspended instance).
- **Severity follows the cause.** A cause that moves from `watch` to `action` (or back) keeps its alert: the severity changes, `severity_changed_at` records when, and an acknowledgement stays.
- **Acknowledged** by a `fleet_operator` or a `console_admin` within their scope. The alert stays in the list, no longer counts as `open`, and is closed only by the cause going. The acknowledgement is in the audit log (`alert_acknowledged`: operator, alert, instance).
- A node that UCM stops reporting after 15 passes leaves the cluster state: the cause disappears and the alert closes by the rule above; the transition stays in the instance's history.

## What an alert holds

The instance, the dimension and nature, the severity, its state, the instants (opened, severity changed, acknowledged, closed), who acknowledged it, and the number of concordant reads. Never a line of a log, a certificate subject or any text an instance sent.

## Retention

Closed alerts are kept 13 months, then purged by the collector's hourly purge. Alerts are deleted with their instance.

## Not in this version

Sending alerts by e-mail or webhook: alerts are read in the interface and through the API, and nothing leaves the console.
