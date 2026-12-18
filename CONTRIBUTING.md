# Contributing

Thanks for taking a look. This is a small project; a clear issue or a focused pull
request is the fastest way to get something merged.

## Getting started

```console
git clone https://github.com/kdg28447520/kr-procurement-cli.git
cd kr-procurement-cli
python -m pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest --doctest-modules src tests --cov=kr_procurement
```

The test suite must pass **without a network connection and without an API key**. Every
HTTP call goes through `httpx.MockTransport`; see `tests/helpers.py` for the response
fixtures and `tests/conftest.py` for the shared client.

## Ground rules

* **Never commit a service key, token, or personal data.** Use
  `DATA_GO_KR_API_KEY` from the environment, and keep secrets out of fixtures and issue
  reports. Test data in this repository is synthetic.
* Keep the runtime dependency list short: `httpx` is the only required dependency, and
  new ones need a reason in the pull request.
* Public API stays typed and documented. New record fields go on the dataclasses in
  `src/kr_procurement/models.py` and must keep `.raw` untouched.
* One behaviour per pull request, with a test that fails before the change.

## Adding a new API operation

1. Find the service on [data.go.kr](https://www.data.go.kr/) and note the exact
   operation name, required parameters, and the date-range limit from its reference
   document.
2. Add a client method that takes required parameters explicitly and passes optional
   ones through as keyword arguments.
3. Map the response into a dataclass in `models.py`, exposing parsed values and keeping
   the original row in `raw`.
4. Add a fixture row to `tests/helpers.py` and a test that asserts both the request
   parameters and the parsed fields.

## Style

* `ruff check` and `ruff format` must be clean (both run in CI).
* Line length 100, Python 3.10 compatible syntax.
* Docstrings explain *why* an API quirk is handled a certain way; user-facing CLI help
  explains *what* the option does.
* Korean text is welcome in docstrings and README sections where it clarifies domain
  terms, and Hangul must render correctly in table output — `export.display_width` is
  there for that reason.

## Commits and pull requests

* Commit messages: `area: what changed` (for example `g2b: split long date ranges`).
* Describe the user-visible behaviour change and how you verified it (tests, and if
  possible a manual run against the real API).
* Reference the issue if there is one.

## Reporting bugs

Include the command or code path, the response `resultCode` and message if you have it,
and the Python version. Redact the service key and any personal or business data from
logs before pasting.
