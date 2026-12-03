# Contributing to UCM Console

Bug reports and pull requests are welcome. For anything beyond a small fix, open an issue first.

Your first pull request has to carry your signature of the
[UCM Contributor License Agreement](https://github.com/NeySlim/ultimate-ca-manager/blob/main/CLA.md),
as described in the
[UCM contributing guide](https://github.com/NeySlim/ultimate-ca-manager/blob/main/CONTRIBUTING.md).

## Running the checks locally

The CI jobs are thin wrappers around scripts you can run yourself, from the repository root:

- `bash scripts/ci/backend.sh`: pyflakes gate and the whole backend suite on SQLite.
- `CONSOLE_TEST_PG_URL=postgresql://... bash scripts/ci/pg.sh`: the files of `scripts/ci/pg-tests.txt` on PostgreSQL. It refuses to run without the variable. Add a test file to the list when it uses the database fixtures.
- `bash scripts/ci/frontend.sh`: lint, unit tests, build and `check:i18n` (run `npm ci` in `frontend/` first).
- `bash scripts/ci/e2e.sh`: the end-to-end tests and captures of the interface; see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

The `hygiene` job also runs `check-action-pins.sh`, `check-locks.sh`, `check-pg-list.sh` and `check-public-text.sh`, which you can run the same way. `check-action-pins.sh` wants every action pinned by its commit SHA and every container image by its sha256 digest, each with its version in a comment.

## Commit messages

A commit message is a single subject line of 72 characters at most, `type(scope): summary`, with no body.
A change tied to an issue ends its subject with the reference: `(#N)` for an issue of this repository,
`(NeySlim/ultimate-ca-manager#N)` for an issue of UCM.
