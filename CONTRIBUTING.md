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
- `bash scripts/ci/e2e.sh`: the end-to-end tests and captures of the interface; see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). The CI plays it with `CONSOLE_E2E_MODE=fleet` (the real console in front of the simulated fleet); the traces and captures of a failure are kept as an artifact for seven days.
- `bash scripts/ci/bench.sh`: the bench of real UCM instances started with `docker compose` (contract tests and the full journey). It needs Docker on the host, publishes no port and removes everything it created. A skipped bench test fails the run (`BENCH_REQUIRED=1`, the default). The published UCM images are pulled by the digests of `scripts/bench/images.lock`; `CONSOLE_UCM_DEV_IMAGE` replaces the image of the plan's `dev` instance.
- `bash scripts/ci/image-smoke.sh [postgres]`: builds the image and checks its invariants with the compose examples. Set `CONSOLE_IMAGE_EXPORT=<file>` to keep the exported image, then `bash scripts/ci/scan-image.sh <file>` fails on a critical vulnerability that has a fix. Accepted exceptions are listed, each with an expiry date that may not be more than 90 days away, in `scripts/ci/vuln-exceptions.txt`.

The `e2e`, `fleet-bench` and `image` jobs of `tests.yml` run the three scripts above, need no secret, push no image and stop after a time limit; none is retried. The `Nightly bench` workflow plays the bench again every night with the latest published UCM image on the `dev` instance, to show a break of the contract early; its failure blocks nothing.

The `Release` workflow runs only for a pushed `v*` tag: it checks the tree carries that version and its notes in `docs/releases/`, builds the image for amd64 and arm64, smokes each pushed digest on SQLite and PostgreSQL, then tags the image (`latest` only for a version without suffix) and creates the GitHub release, a pre-release for a suffix.

The `hygiene` job also runs `check-action-pins.sh`, `check-locks.sh`, `check-pg-list.sh`, `check-bench-images.sh` and `check-public-text.sh`, which you can run the same way. `check-action-pins.sh` wants every action pinned by its commit SHA and every container image by its sha256 digest, each with its version in a comment.

## Commit messages

A commit message is a single subject line of 72 characters at most, `type(scope): summary`, with no body.
A change tied to an issue ends its subject with the reference: `(#N)` for an issue of this repository,
`(NeySlim/ultimate-ca-manager#N)` for an issue of UCM.
