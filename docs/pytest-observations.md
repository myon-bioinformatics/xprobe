# Native pytest observations and exploration

## Same-run controlled failure example

`tests/test_pytest_adapter.py::test_native_outcomes_and_explore` runs the same
child fixture with and without JUnit. Both return 1; the JUnit-enabled execution
emits native JSONL and raw XML together. Existing `pytest_receipt()` validates
the native evidence and retains exitstatus 1. Existing `cases_from_junit()`
imports exactly five failure/error records without parameter labels, exception
messages, traceback or captured stdout/stderr. Sentinels present in the raw XML
must be absent from both compact schemas. No input is reconstructed or learned.

The correspondence is fixture-local: native call failure/strict XPASS maps to
JUnit failure; setup/teardown failure maps to error. Native skip and xfail both
become skipped, while non-strict XPASS looks passed in JUnit. A teardown error
can coexist with a passed call. Parameter variants retain separate native node
hashes but compact JUnit labels collapse to the same display name; do not treat
that display as a universal join key or deduplicate the two failures.

Green, collection-error and abrupt-exit subprocess regressions preserve statuses
0, 2 and 17 with/without JUnit. Abrupt exit leaves partial native evidence and no
XML; a passing XML cannot certify a truncated native receipt. CLI regressions
reject missing/malformed XML with exit 2 and return exit 3 on case-limit truncation.
Collector exit 0 means import completed, including imports of failed tests:
it does not replace the child or outer pytest exit status.

CI sets `FAILURE_EVIDENCE_DIR=reports/controlled-failure` to retain the
controlled child's raw XML, native JSONL, compact failure JSONL and validated
receipt in a separate Actions artifact. The shared collector reads only the ordinary test-report artifacts.
The child's expected nonzero result is asserted by the outer regression, so
outer CI remains green when that regression passes. An unexpected outer failure
still fails the test step; the always-run importer cannot green it. Missing
ordinary JUnit now fails import instead of silently skipping it.
Raw outputs are copied immediately after the child exits, before JSON parsing
or assertions; compact and receipt outputs are saved as soon as computed.
An injected identity mismatch regression verifies that all four files survive
an assertion failure. Both JUnit modes assert the same complete phase counts.
The collector publishes `failures.json` only after successful import, using a
temporary file and rename. Failed imports may leave a `.tmp` diagnostic file;
it is not a completed report. Missing/malformed input produces one JSON object
on stderr and no report JSON (exit 2, the same status as argparse usage).
Case-limit truncation produces report JSON with `truncated: true` and exit 3,
so callers do not treat a partial import as a usage error. Exit 3 is not
published as `failures.json`.

These reports are Actions-only (14 days), never Pages. Public-repository
Actions artifacts can be downloaded by signed-in users; controlled raw evidence
contains dummy sentinels, while ordinary JUnit can include real test messages.
Commit SHA stays null
without canonical metadata. Downstream repos reuse this upstream classification,
privacy and receipt coverage and retain their own producer integration checks.

Use pytest's native reports as the Python observation source. JUnit remains a
cross-runner CI interchange format; it is not the reproduction model.

The opt-in test adapter requires pytest, already provided by
the `dev` dependency group. `xprobe.py` itself remains independently vendorable,
stdlib-only, and imports without pytest.

```sh
uv run pytest -p scripts.xprobe_pytest \
  --xprobe-jsonl=reports/pytest-events.jsonl \
  --xprobe-repository=owner/repository
```

Use a new output path for every run: existing evidence is never overwritten.
The parent directory is created. A fresh run ID is generated unless supplied by
`--xprobe-run-id`. Only pass `--xprobe-commit-sha` when measured by the canonical
metadata producer; the adapter never reads GitHub SHA environment variables.

Every line satisfies the existing `id/category/value/reason/context` corpus
contract. `value.event` is `start`, `report`, or `finish`. Start declares
`xprobe.pytest.v1`. Report records carry:

- setup/call/teardown or collection phase;
- native pytest outcome and normalized passed/failed/skipped/error/xfail/xpass/
  xpass_strict outcome;
- a parameter-label-free node display plus SHA-256 of the original node ID, so
  parameter variants remain distinct;
- expected-failure and strict-XPASS flags.

These are **phase observations**, not one final result per test. A passed setup
does not mean the test passed; teardown may still fail. The strict-XPASS signal
uses pytest's `[XPASS(strict)]` report string because strict XPASS has no
`wasxfail` attribute; subprocess regressions verify that convention.

The finish record carries pytest's exit status, phase counts and dropped record
count. `complete` means the adapter reached finish without dropping observations,
not that tests passed or every intended test ran. Missing finish means interrupted
or otherwise incomplete evidence. Exit 5 remains "no tests collected". A run with
test failure still exits nonzero. The adapter does not change pytest's result.

`--xprobe-max-records` bounds observation rows (default 10000, maximum 100000).
Start/finish are additional rows; hitting the limit marks incomplete evidence.
Each row is flushed so a terminated process can leave readable partial JSONL.
Serial pytest is supported; xdist execution is rejected until controller/worker
report ownership is implemented.

## Explore with the existing xprobe surface

```sh
python xprobe.py --search '"outcome": "xfail"' --root reports --include '*.jsonl'
python xprobe.py --search '"phase": "teardown"' --root reports --include '*.jsonl'
```

```python
from pathlib import Path
import xprobe

rows = xprobe.corpus_from_json(Path('reports/pytest-events.jsonl').read_text(), jsonl=True)
failures = [row for row in rows
            if row['value'].get('outcome') in {'failed', 'error', 'xpass_strict'}]
receipt = xprobe.pytest_receipt(Path('reports/pytest-events.jsonl').read_text(),
                              expected_context={'repository': 'owner/repository'})
# receipt['exitstatus'] is the producer's status, NOT a receipt-validation status.
```

`pytest_receipt` is a stdlib-only shared validator for one complete adapter run.
It checks start/schema/finish, contiguous unique IDs, consistent identity,
phase/outcome normalization and finish counts; interrupted, dropped, mixed or
malformed evidence raises `ValueError`. Optional `expected_context` pins any of
repository/commit_sha/report_id, including explicit null for unmeasured identity.
Pass raw JSONL text (or raw records) before `corpus_from_json`/`merge_cases`, which
intentionally deduplicate IDs. Raw JSONL validation also rejects duplicate keys.
A valid receipt can describe failed tests, collection errors or no tests: exit
statuses 0–5 are retained. It is not an authenticity or coverage guarantee.

Shared normal/error receipt tests live upstream. Consumers keep real-producer
integration and domain-specific expectations, not copies of the validator suite.
The initial consumer is [SearchSeq PR #24](https://github.com/myon-bioinformatics/search_seq_including_spaces/pull/24):
the pinned vendor update and removal of local envelope/count/identity checks
must ship in that same downstream PR after this upstream change passes tests.

The rows omit captured output, tracebacks, marker reasons and parameter values.
Hashed identifiers are pseudonymous, not encryption. Test/module names are still
visible. Arbitrary fixture values are never serialized automatically.

To preserve a reproducer, create an explicit corpus case with a new ID and an
`origin_id` referencing an observation. Put the reviewed input in its `value` and
the explanation in `reason`; `merge_cases` validates it. A provided transcript
reference can be added as JSON-compatible context. Neither original inputs nor
causes can be reconstructed reliably from a failed test name. Automatic chat
history ingestion, causal inference and fixture replay are not implemented here.
