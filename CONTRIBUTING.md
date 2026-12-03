# Contributing to UCM Console

Bug reports and pull requests are welcome. For anything beyond a small fix, open an issue first.

Your first pull request has to carry your signature of the
[UCM Contributor License Agreement](https://github.com/NeySlim/ultimate-ca-manager/blob/main/CLA.md),
as described in the
[UCM contributing guide](https://github.com/NeySlim/ultimate-ca-manager/blob/main/CONTRIBUTING.md).

Before sending a change, run the backend tests (`pytest` in `backend/`) and, in `frontend/`,
`npm run lint`, `npm run check:i18n`, `npm test` and `npm run build`; see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Commit messages

A commit message is a single subject line of 72 characters at most, `type(scope): summary`, with no body.
A change tied to an issue ends its subject with the reference: `(#N)` for an issue of this repository,
`(NeySlim/ultimate-ca-manager#N)` for an issue of UCM.
