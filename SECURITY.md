# Security policy

## Supported versions

The project is pre-1.0; fixes land on the latest minor release.

| Version | Supported |
| --- | --- |
| 0.1.x | yes |

## Reporting a vulnerability

Open a private security advisory through **Security → Report a vulnerability** on this
repository, or contact the maintainer, Donggon Kim, through GitHub
([@kdg28447520](https://github.com/kdg28447520)). Please do not open a public issue for a
security problem.

## Secrets

This project needs one credential: a data.go.kr service key.

* The key is read from the `DATA_GO_KR_API_KEY` environment variable. There is no
  command line flag for it, so it does not end up in shell history or in a process list.
* `.env` is git-ignored; only `.env.example` (empty) is tracked.
* The key is never logged: request logs record the operation and HTTP status, and the
  client's `repr()` always shows `api_key=***`.
* CI runs without a key. If a workflow ever needs one, it belongs in repository secrets
  and must not be echoed.

If you believe a key has been exposed, revoke and reissue it on data.go.kr — the portal
keeps a single key per account, so reissuing replaces it everywhere.

## Data handling

The clients only read public procurement data. Queries can nonetheless reveal what a
user is researching (an agency, a region, a price band), so applications built on top of
this library should treat query parameters as they would any other user activity.

## Dependency surface

`httpx` is the only runtime dependency. Everything else (pytest, ruff, coverage) is
development-only and is not installed with `pip install .`.
