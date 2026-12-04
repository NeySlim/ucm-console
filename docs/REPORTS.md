# Reports

Five reports for people who do not sign in to the console, each as PDF or CSV, always for a scope and a period. The interface lists them on the Reports page; the routes are in [API.md](API.md#reports).

## Scope, period, language

- **Scope**: the instances the caller sees, or one label of that scope (`scope`). A label outside the scope is refused with 404 `unknown_scope`; a label of the scope that no instance carries gives a report with no instance. The head of each report names the labels it covers (for someone limited to part of the fleet, never "Whole fleet").
- **Period**: a calendar month (`period=YYYY-MM`), the previous month by default, from 2000-01 (an earlier month answers 400 `invalid_period`); the month under way stops today. The console keeps 13 months (396 days) of daily rows, so older months are mostly "No measure".
- **Language**: one of the ten languages of the interface, as far as its file is complete (`lang`, else `Accept-Language` by its weights, a language at `q=0` never chosen, else English). The words are in `backend/ucm_console/reports/locales/`.
- **Head**: scope, period, number of instances, author, date and time of production, console version, in this order. Fleet posture adds the availability over the month with the measured time it rests on, the active authorities, the nearest authority expiry, the days with a backup within objective and the days on the current release; backup evidence adds the objective applied; console activity adds the result of the chain check and the number of entries verified. A scope that is a list of instances is written "1 selected instance", "2 selected instances".

## The five reports

| Report | Who | Holds | Does not hold |
|---|---|---|---|
| Fleet posture | any role | in the head, the availability of the scope over the month ("90 % over 29.5 of 60 instance-days"), the active CAs summed over the instances read at their last poll ("4 active, on 2 of 3 instances read") and the nearest end of an active CA with its instance (the date Expiry forecast gives for a CA read at the last poll, without its 365-day horizon: a later date is still given); then the instance-days of the period with a backup within objective and those on the current release, counted as Backup evidence and Release currency count them ("13 of 155 instance-days (8 %); 1 not read, 131 without a measure": days not read and days without a measure are said apart, never counted good); for each instance, its address, labels, the verdict of each dimension on the last measured day of the period and its availability over the month; the dimensions whose verdict differs from the last measure of the previous month | an instance with no measure in a period is not compared; no cause text of an instance; no CA name |
| Expiry forecast | any role | what expires within 365 days of the day of production (CA, console API key, instance TLS certificate), by month and one line each, with how it renews and whether a CA date was read at the last poll | no CA name, no certificate content |
| Backup evidence | any role | the objective applied, then per instance the days within the objective, outside it, not read and without measure, and the age of the newest archive day by day (the PDF lists the days not within the objective, consecutive days of one status on one line, the CSV every day) | no archive name, no path, no content |
| Release currency | any role | per instance the version, the days on the current version, behind it, not read and without measure, and since when it is behind | no count of builds behind |
| Console activity | `console_admin` | the audit chain verified at production, then the entries of the period counted by operator and by action and result | no entry, address, user agent or detail is copied; with a label, only the entries naming an instance of it |

### Availability over the month

Each written poll gives the time since the instance's previous poll (at most twice the longest wait between two polls, 30 minutes by default; the rest is not measured) to one class: available (an answer in `up`, `degraded` or `maintenance`), unavailable (no usable answer, or `safe_mode`), or not read (a refused key, `tls_mismatch`, `identity_changed`, `unsupported`). A suspended instance, or one whose key cannot be unsealed, is not polled and gives nothing; once its key is unsealed again, the next poll takes the time since the last poll counted, within the same bound. Availability is available time over available and unavailable time, rounded down: "100 %" only when the instance was never found unavailable, "Not measured" under a tenth of an instance-day, as in the head. The time not read and the time the console did not ask count neither way; the head says how much time was measured, in instance-days, against the instances times the days of the period, and "Not measured" under a tenth of an instance-day. The interval before a poll counts on the UTC day of that poll. The authorities and their nearest expiry are those read at the last poll before production, not at the end of the period.

A day with no row is "No measure" and a day whose last poll was not read is "Not read": neither is ever counted as in order. In release currency, a day whose last poll was not read counts as not read, never as current (the daily row then holds no version), and "behind since" restarts after such a day.

Contents are what the console computed: verdicts, numbers, dates, names and addresses of the instances in scope. Never a log line, a key, or a raw answer of an instance.

## Safety of the files

- **PDF**: text and tables drawn with embedded fonts. No HTML, no markdown, no link and no image is given to the library, and no font is read outside the package. A name such as `<img src=...>` or `**x**` is printed as it is; every string is bounded (80 characters in a cell). A character none of the embedded fonts has is printed as its code point (`\ud55c`, `\U00010400` outside the basic plane), never dropped, and a line under the report says so. A table prints at most 2,000 rows; a line above it counts the others, which the CSV holds. The backup evidence PDF groups consecutive days of one status and objective into one line (from, to, days, worst age).
- **CSV**: UTF-8, a cell a spreadsheet would run as a formula (starting with `=`, `+`, `-`, `@`, a tab or a line break) is prefixed with `'`. The report holds its head as field and value rows, then each table under its title.
- Producing a file is audited (`report_generated`: nature, label, period, format, number of instances); the preview is not.

## Library and fonts

- PDF library: [fpdf2](https://github.com/py-pdf/fpdf2) 2.9.0, licence LGPL-3.0, the version UCM installs; it is linked as a library, which the AGPL-3.0 of this repository allows. Its dependencies (fontTools, Pillow, defusedxml) are at UCM's versions, pinned in `backend/requirements.txt`.
- Fonts, in `backend/ucm_console/reports/fonts/` with their origin, version, SHA-256 and licence text (`SOURCES.txt`): DejaVu Sans, regular and bold, 2.37 (Bitstream Vera licence with public domain changes), for Latin, Greek and Cyrillic (English, French, German, Spanish, Italian, Portuguese, Russian, Ukrainian); and a subset of Noto Sans SC (SIL Open Font License 1.1), cut to the GB 2312 and JIS X 0208 characters, kana and punctuation by `scripts/fonts/subset-cjk.py`, used when DejaVu lacks a glyph (Japanese, Simplified Chinese).
- Size added to the image: about 4.8 MB of fonts and about 53 MB of Python packages (fpdf2, fontTools, Pillow and its libraries, defusedxml).
