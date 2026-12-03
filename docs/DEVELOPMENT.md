# Development

## Dependency locks

The CI installs Python dependencies with `pip install --require-hashes` from `backend/requirements.lock` (runtime) and `backend/requirements-dev.lock` (runtime and tools). Both hold exact versions and hashes, and both are generated, never edited by hand.

To change a dependency:

1. Edit `backend/requirements.txt` or `backend/requirements-dev.txt`. A lot that works in parallel declares its packages in `backend/requirements.d/<LOT>.txt` instead, and they are folded into `requirements.txt` at integration.
2. Install [uv](https://docs.astral.sh/uv/) and run `bash scripts/ci/lock.sh`. It keeps the versions already locked and only moves what you changed.
3. Commit the sources and the two locks together.

`scripts/ci/check-locks.sh` fails the `hygiene` job when a lock no longer matches its source files (each lock records a digest of them) and when a `requirements.d/*.txt` fragment is still there.
