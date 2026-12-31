# xprobe

<p align="center">
  <img src="https://myon-bioinformatics.github.io/xprobe/icon.png" alt="xprobe icon" width="160" />
</p>

[Icon](https://myon-bioinformatics.github.io/xprobe/icon.png) · [Favicon](https://myon-bioinformatics.github.io/xprobe/favicon.png)

For native pytest outcomes (including xfail/xpass and execution phases), see
[pytest observations and exploration](docs/pytest-observations.md). The opt-in
test adapter emits JSONL readable by the existing corpus and search helpers.

Single-file, standard-library Python toolkit for text search, boundary-case probing, and failure-oriented test support. Importable, CLI-ready, and easy to vendor.

📘 [利用ガイド / Usage guide](https://myon-bioinformatics.github.io/xprobe/) (GitHub Pages)

[Performance evidence](#integer-popcount-for-exact-factor-selection)

For bounded, browser-free comparison of explicit Python/Node command adapters,
see [portable I/O contracts](docs/portable-contracts.md). This optional
`contract_probe.py` CLI reuses `run_cases`; it does not change the single-file API.

The first [real native error corpus](tests/fixtures/native_error_sweep/README.md)
archives Dart/Kotlin/Swift observations and same-environment Python/Node results
with source/run identities, original diagnostics and explicit unobserved cases.


For native XML inventory, OOXML package inspection and editing, use [Ironmate](https://github.com/myon-bioinformatics/Ironmate). JUnit outcome evidence remains here.

## Design

The canonical artifact is `xprobe.py`: copy it to `vendor/xprobe.py` without pip for its standalone core. XML file and YAML commands use their respective locked providers. Like `markdown` and `ascii_artist`, the artifact provides functions, `__all__`, and `__version__`; import performs no I/O. A thin guarded main delegates to existing APIs.

Python runtime target: 3.12–3.15. Tests use the `dev` dependency group in `pyproject.toml`; runtime uses the standard library only.

## Public API

`identifier_collision_groups(names)` reports non-merging identifier collision candidates. It preserves distinct original spellings and reports the minimal normalization subset (NFC, outer slash, .git suffix, camel/snake, casefold). It does not equate hyphens with underscores or NFC with NFKC, select a survivor, or rename anything. Pass each namespace independently. The same dependency-free code is transferred from OnTautoLogy's graph evidence adapter.

| Function | Contract |
| --- | --- |
| `search_text(text, pattern, ...)` | Literal by default; optional regex/case folding; line/column coordinates start at 1, end column exclusive. Returns non-overlapping, line-local matches unless `multiline=True` explicitly selects the whole string. |
| `search_files(root, pattern, ...)` | Sorted file/directory traversal with matches, skipped files, errors and a truncation flag. UTF-8 by default. |
| `boundary_cases(kind="text")` | Fresh named text or number inputs, including empty/NUL/Unicode or negative/zero/type boundaries. |
| `run_cases(function, cases)` | Execute caller-supplied `function(value)` against explicit expected values or exception types. Aggregate pass/fail and raw observed results. |

```python
import xprobe

matches = xprobe.search_text("日本語 TODO\n", "TODO")
report = xprobe.search_files(".", "TODO", max_matches=100)
assert xprobe.run_cases(int, [
    {"name": "valid", "value": "42", "expected": 42},
    {"name": "invalid", "value": "x", "raises": ValueError},
])["passed"]

# Presets supply inputs; callers decide the expected behavior of their target.
inputs = xprobe.boundary_cases("text")
```

`search_text(..., multiline=True)` also matches literals across line separators,
for example a recorded path containing a newline. This mode adds `end_line` to
each result and returns the complete original input in `text`. Start and
exclusive end coordinates refer to the original text, including after
normalization; CRLF is one line boundary and other `str.splitlines()` boundaries
are recognized. With `normalize=("spaces",)`, whitespace including newlines is
removed from both the searched view and a literal pattern. Regex flags are not
implicitly enabled: use `(?m)` for line anchors or `(?s)` for a dot that includes
newlines. The default, `search_files`, and the CLI remain line-local.

## Paired timing samples

`planned_order(methods, turn)` returns the requested permutation in a repeating
cycle of distinct nonblank method names. Each method occupies each position
equally over a complete cycle, without retaining all permutations.

`measure_sample(sample_id, order, calls)` runs each declared callable once
through `timed_call`, in the supplied order, returning
`({"id": sample_id, "order": [...], "ns": {...}}, results)`.
The caller prepares inputs, checks all results, controls process isolation
and decides the number of samples. Exceptions propagate; raw observations
are not a speed verdict. Use SakAnalytics' `paired_sample_summary` for
paired statistics rather than duplicating them here. This protocol is
relocated from SSIS's benchmark evaluation adapter; no scientific dependency
is added to xprobe.

## Resource amplification probes

`resource_probe(call, *, check, input_bytes, max_peak_bytes, timing_repeats=0)`
executes one explicit workload under `tracemalloc`, then optionally repeats the
workload without tracing to collect raw wall-clock nanosecond samples. Every
result must pass the caller's Boolean semantic check; a correct result does
not excuse exceeding the peak budget. A false check or exceeded budget is
reported separately, with `passed` true only if both pass.

```python
import xprobe

payload = b"x" * 64
receipt = xprobe.resource_probe(
    lambda: len(payload) * 32768,
    check=lambda value: value == 2097152,
    input_bytes=len(payload),
    max_peak_bytes=128 * 1024,
    timing_repeats=3,
)
assert receipt["passed"], receipt
```

Prepare input, imports and cache state explicitly before calling. The callable
must finish the measured work (including lazy consumption where relevant) and
be repeatable if timing is requested. The callable and checker must not alter
tracing state. The checker runs outside measurement. Measurements require
exclusive use of process-global tracemalloc; an existing trace is rejected,
not reset. The workload runs in this process and exceptions propagate; the
peak is a post-call regression budget, not a hard allocation limit. It is
Python-tracked allocation, not process RSS or native/GPU memory. Timings are
untraced and descriptive, not pass/fail thresholds; cache warmth and
environment must be kept comparable by the caller.

The receipt carries raw integer `input_bytes`, `tracemalloc_peak_bytes`,
`max_peak_bytes` and `wall_ns_samples`, plus semantic/budget outcomes.
No output value or input contents are retained in the receipt. The supplied
input size is caller evidence, not inferred by xprobe. Compute byte
amplification using SakAnalytics'
[`observed_density(peak_bytes, input_bytes)`](https://github.com/myon-bioinformatics/SakAnalytics/blob/750f9f5cfa3fcc357b1f1cf5b169aaf6010b1f05/sakanalytics.py)
and keep zero-exposure undefined; do not add a second ratio implementation.
Attach workload, revision, runtime and cache conditions in the consuming
test's evidence. No new dependency on SakAnalytics is introduced here.

## Detect retired imports during package migrations

Declare the retired names from a reviewed rename/removal diff, then scan the actual
consumer checkouts before running integration tests. No repository-specific names
are built into xprobe.

```sh
python -S xprobe.py --root ../consumer --retired-import old_package --retired-import pkg.old_module --exclude-dir vendor --brief
python -S xprobe.py --root ../consumer --search 'old_package/' --include '*.toml' --include '*.yml' --include-hidden
```

`python_import_references(source, names=...)` and
`discover_import_references(root, names=...)` report explicit absolute imports,
from-member candidates, literal dynamic import calls and literal `sys.modules`
writes/setdefault, with file/line/kind/name. Match complete dotted components
or descendants, not substrings. Comments and ordinary strings are not import
references; from-members may be attributes. Computed names, relative imports,
aliases of import functions and general computed programs are not resolved.
For a known Python launcher, opt in with `--python-code-call run_cli` (or the exact
qualified callable, e.g. `self.run_python`). The scanner parses only literal
Python source following a literal first `-c` argument in those calls; reports
include the outer call line and the inner `code_line`. Nonliteral or invalid
selected code makes the scan incomplete. The equivalent API keyword is
`python_code_calls=("run_cli",)`. Variable propagation, shell commands and
nested program launchers are not resolved. The scanner never executes the consumer. Use the existing `search_files` for
literal paths in TOML, YAML, scripts and docs; keep historical evidence separate
from live callers. Use cli_args for real isolated CLI acceptance tests.

For `--retired-import`, 0 means at least one Python source was scanned and
no explicit references were found in the selected scope; 1 means findings;
2 means errors, skips, a limit, an empty scope or invalid input. Multiple roots
and names are supported. Limits are per root. A clean static scan is not proof
of a valid import graph or full migration.

## Find repeated calls and provider references

Definition fingerprints can miss differently structured callers of the same
provider. To inventory selected call spellings and argument string constants:

```sh
python -S xprobe.py --root . --call-reference run_path --call-reference runpy.run_path --argument-pattern '*.py' --exclude-dir vendor --brief
```

The `python_call_references(source, names=..., argument_patterns=...)` and
`discover_call_references(root, ...)` APIs report lexical callable names,
file/line/column and only matching string constants in argument expressions.
Omit the argument filter to inventory all selected calls. The caller supplies
spellings (including aliases); code is not executed, and computed paths,
binding, reachability and semantic equivalence are not inferred. Repeated
literals are review candidates, not proof that code is safe to delete.
For a suspected costly classifier, add `include_context=True` or
`--call-context` to the existing call-reference scan. It records whether the
result is discarded, whether the call is in a try body with a handler,
lexical loop regions, and same-spelling nested function names passed as
arguments inside an enclosing loop. This last clue does **not** resolve
bindings or prove callback invocation. It returns up to 32 lexical argument
sites per call and the total lexical count (not a runtime count). Unused
expression-statement results can be intentional validation or effects; a loop is not proof of repeated work. No private
argument values, cost, purity, runtime frequency or equivalence are inferred.
Use the existing runtime measurement probes to verify the selected candidate.
For example: `python -S xprobe.py --root . --call-reference render_fragment --call-context`.
The optional context does not change the set of references or exit codes.

Column is the AST's one-based UTF-8 byte offset. Existing bounded discovery
and exit codes (0 clean, 1 findings, 2 incomplete) are reused. After migration,
use the existing mutation probe to test that a reintroduced call is rejected.

Use `resolve_imports=True` or `--resolve-call-imports` with canonical names such
as `runpy.run_path` to include `import runpy as rp; rp.run_path(...)` and
`from runpy import run_path as load; load(...)`. Reports retain the canonical
`name` and add the observed `spelling`. The compiler's lexical bindings keep
parameters, assigned locals and comprehension targets from being mistaken for
an outer import; methods do not inherit class namespace imports. Local imports,
closures, defaults and decorators are included. The original exact-spelling
mode remains useful when the desired inventory is lexical rather than imported.

This mode resolves only unambiguous import bindings. Compiler-classified
assignments (including annotation-only declarations and global/nonlocal writes
or imports), conflicting or relative imports and wildcard
scopes are excluded; import timing and object mutation are not evaluated.
Calls in annotations are excluded, and unsupported
compiler scopes (including generic definitions and type aliases) make the scan
incomplete. Computed callable aliases and variable-built paths remain outside
this static contract. A clean scan certifies no selected references within that
contract, not general absence of dynamic loader use.

## Independent reference-mutation receipt verification

`verify_reference_mutation_receipt(receipt, context=context)` verifies the
receipt's internal consistency and its source/declared trial plan without
calculating a rate or evaluating an aggregate policy. It returns None for
consistent evidence, even when the detector missed a mutation or the run was
incomplete; it raises ValueError for invalid evidence or missing context.
Use the original receipt's observations for downstream evaluation. This
operation never re-executes the detector and does not alter input data.

The caller supplies context independently of the receipt being checked:

```python
context = {"source": workflow_text, "replacements": [("current", "retired")],
           "seed": 42, "count": 32}
receipt = probe_reference_mutations(**context, check=accepts_workflow)
verify_reference_mutation_receipt(receipt, context=context)
```

Context requires `source`, `replacements`, `seed` and `count`, with optional
`max_bytes` and `max_candidates`. The canonical planner reconstructs the
candidate inventory, selected order, source and mutant hashes, and site
coordinates. The receipt's plan SHA-256 also binds all ordered replacement
pairs, seed, requested count and effective limits, including unselected or
missing rules and trials blocked by baseline failure. Coordinated row omission,
forged identities and inconsistent
baseline/error/summary fields are rejected. A valid partial run, surviving
mutation or detector error remains a valid observation; verification does not
turn it into success.

Keep the responsibilities with their canonical providers:

- xprobe produces observations and verifies each mutation receipt against its
  independent source and plan. Missing context is invalid evidence.
- [NagoyAction](https://github.com/myon-bioinformatics/NagoyAction) supplies
  `reconcile_evidence_ids(expected_ids, observed_ids)` for an independently
  declared campaign inventory. Missing, unexpected and duplicated receipts
  remain explicit even when submitted row counts agree.
- [SakAnalytics](https://github.com/myon-bioinformatics/SakAnalytics) supplies
  `observed_proportion(numerator, denominator, total)` for numerical summaries;
  empty denominators have no measured rate and inconclusive trials stay visible.
- The consuming workflow owns its fault hypotheses, expected cases and verdict
  policy. Case kinds and historical replay mappings must come from its plan,
  not from the evidence under inspection.

No sibling dependency is imported by the standalone xprobe module. Consumers
must preserve frozen `xprobe.reference-mutations/1` receipts unchanged in their
existing evidence artifacts. New receipts use `xprobe.reference-mutations/2`;
verification of the new contract rejects the older, unbound plan format. Matching a source
and plan establishes consistency; execution provenance and the truth of the
recorded verdicts require the caller's own trusted execution boundary.

## Exhaustive Python AST fault catalog

`python_ast_mutation_catalog(source)` enumerates comparison flips, removal of
logical not, string-tail changes and integer-return increments in deterministic
postorder. Module docstrings and `__main__` guard comparisons/not are excluded.
It returns candidate kinds, indexed mutant source texts and a count of equivalent
reparsed ASTs. Empty string mutation is explicit. Source, candidate and aggregate
output bounds fail closed. The source and every candidate must compile without
execution. Invalid source raises SyntaxError; a compiler-invalid mutation rejects
the catalog with the site ID instead of counting it as a detected fault.
This is generation only: it does not run tests,
measure detection or claim semantic equivalence. Use the caller's existing
acceptance suite and preserve its baseline and execution evidence.

## Seeded reference mutation probes

`probe_reference_mutations` tests the strength of a caller-supplied acceptance
check: replace one observed reference at a time with an explicitly declared
old path, alias, configuration key or another fault. The baseline must pass.
The same seed and count replay the selected edits; an exception is incomplete
evidence, not a detection. The report records source and mutant hashes, rule
index, line/column, selected and total candidates, and surviving mutants.
An absent declared reference fails rather than silently achieving coverage.
Even when every selected mutant is detected, unselected candidates keep
`passed` false and the receipt `status` incomplete. A surviving mutant
remains visible as `survived` (unless an execution error makes the receipt
incomplete); the counts still distinguish all selected outcomes.

```python
from xprobe import probe_reference_mutations, python_import_references
report = probe_reference_mutations(
    "import current_api\nfrom current_api import run",
    replacements=[("current_api", "retired_api")],
    check=lambda text: not python_import_references(text, names="retired_api"),
    seed=42, count=32,
)
assert report["passed"] and report["all_candidates_selected"]
```

A surviving mutant is a candidate test or coupling gap, not proof of dead
code. Use existing static discovery for real stale references; use explicit
consumer checks for runtime contracts. No target files are modified and no
commands are run by the probe. Callers must supply a side-effect-safe check.

## Supported / unsupported

- File search excludes hidden entries by default, skips symlinks/special files, binary/NUL, oversized and undecodable files. Explicit root files are searched regardless of their name. Skips and read errors are distinct from an empty match set.
- Positive byte/match limits are required. File truncation is reported only if another match exists after the limit. `search_text` returns a capped list; it has no truncation metadata.
- Regex uses Python `re`, without a timeout. Patterns and directory trees should be trusted. Filesystem races are not isolated; this is not a hardened sandbox for hostile changing trees.
- File search remains line-local. No `.gitignore` interpretation, overlap search, AST/semantic analysis, automatic target discovery, unrestricted fuzzing engine or subprocess execution.
- `run_cases` validates all case specifications before calling the target. It runs in the current process: targets can have side effects or hang. There is no rollback, isolation or timeout. `KeyboardInterrupt` and `SystemExit` propagate. Empty case lists pass vacuously; they do not prove coverage.
- Expected-value comparisons use Python equality. Results may contain arbitrary Python values and are not necessarily JSON serializable.

## CLI

```sh
python xprobe.py --search TODO --root . --max-matches 100
python xprobe.py --search 'TODO|FIXME' --root . --regex
```

Search via `xprobe.py` never imports or executes discovered project code. The exit codes are 0 for a match, 1 for no matches, and 2 for usage errors, read errors, or an incomplete search. Use `--help` to see the standalone commands.

JUnit import prints ASCII-safe JSON. Exit 0 means a complete import even if the tests failed; exit 2 means invalid input or an unreadable/oversized file (no report); exit 3 means the case limit was reached (partial report on stdout and a `truncated` diagnostic on stderr). `--annotate-junit` is a separate mode for GitHub Actions annotations.

## Tests

[Formal coverage checks](docs/formal-verification.md) pair Lean proofs of
selected-pair coverage and marginal masks with observations of the real greedy
selector. This does not claim optimal coverage or detection of consumer defects.

```sh
uv run pytest --cov=xprobe --cov-branch --cov-report=term-missing --cov-fail-under=90
```

Tests cover literal/regex/Unicode/CRLF coordinates, byte/match boundaries, hidden/binary/encoding behavior, read errors, symlinks, explicit probe expectations, malformed cases, CLI exit codes and copy-one-file import from another directory. CI runs pytest on Python 3.15 on Linux, Windows and macOS. Linux always runs the full suite with the 90% branch coverage threshold. Windows and macOS run the affected tests when the pull request changes only recognized test files. Code changes, shared fixtures, unknown or missing files and unreliable diffs run the full suite on all three operating systems.

## Regression corpus (0.2)

The original xgrep/xfail goal goes beyond ad-hoc grep: retain explained failures for repeatable tests and AI troubleshooting. The single artifact now provides:


🚚 Redacted configuration and environment discovery (`inspect_text`, `scan_config`, `inspect_environment`, formerly `--scan-config` / `--env-report` and the default mode) moved to [nvd_nist_known_vulns](https://github.com/myon-bioinformatics/nvd_nist_known_vulns) (received there in 170451c); it takes `xprobe.search_files` as its search capability. xprobe keeps no copy or alias.
| API | Behavior |
| --- | --- |
| `known_bad_cases(category=None)` | Stable, explained regressions for Git SHA, NUL, Markdown, paths, URLs, SQL and JSON. |
| `generate_cases(seed=0, count=20, category=None)` | Seeded sampling of that corpus with unique IDs and origin IDs; does not alter global RNG state. |
| `case_factor_matrix()` | Built-in cases and boundaries described by schema-v1 integer bitsets, plus uncovered text/number factor pairs. |
| `generate_factor_cases(seed=0, count=20)` | New composite text/number inputs, without replacement, with reproducible selection and counts. No expected outcomes or execution. |
| `merge_cases(*corpora)` | Validate/deduplicate recorded inputs; reject conflicting IDs and non-finite/non-round-tripping JSON values. |
| `corpus_to_json` / `corpus_from_json` | Stable JSON or JSONL persistence; pure serialization, no automatic file writes or execution. |
| `cases_from_junit(root)` | Import pytest-compatible JUnit failure/error identities, omitting logs, messages and parameter labels. |

```python
import xprobe

fixtures = xprobe.merge_cases(xprobe.known_bad_cases(), [{
    "id": "my-regression-1", "category": "regression", "value": "original input",
    "reason": "Describe the observed failure and the regression being prevented",
}])
encoded = xprobe.corpus_to_json(fixtures, jsonl=True)
assert xprobe.corpus_from_json(encoded, jsonl=True) == fixtures
```

```sh
python xprobe.py --corpus --category git --seed 7 --count 20 --format jsonl
uv run pytest --junitxml=pytest-results.xml
python xprobe.py --junit pytest-results.xml
```

Discovery output deliberately omits **all values and surrounding lines**, including URLs, query strings and credentials. Classification is heuristic evidence, not a complete parser or a credential verdict. Source paths/key names themselves can identify projects; choose inputs before sharing. The legacy explicit `search_text` / `search_files` APIs return raw text and are unsuitable for sharing sensitive inputs without caller review.

Discovery defaults exclude .git, .venv, venv, node_modules, __pycache__, build and dist. Filters replace the defaults when supplied. A bounded candidate-line scan can stop before finding enough classified keys: `truncated` and `truncation_reason=candidate_limit` explicitly mark incomplete discovery; `finding_limit` marks a finding bound. Skipped/read-error files do not prove absence of configuration. This is line-based UTF-8 heuristic discovery, without a hostile-filesystem sandbox or multiline config parsing.

Corpus inputs are **not** universal rejection expectations. `run_cases` still requires the caller's explicit expected value or exception. JUnit identifies failed tests but normally cannot reconstruct their original inputs: record the input explicitly in a separate case. Corpus persistence can contain sensitive user-supplied input; unlike discovery, corpus serialization is faithful. Generated cases sample existing regression classes; they do not implement a fuzzing engine. Ironmate owns bounded XML parsing and DTD/entity rejection; xprobe owns the case budget and failure identity. Pass the bounded parsed tree to xprobe.

For cross-repository use, `cases_from_junit` accepts explicit `repository`,
`commit_sha` (full SHA from canonical metadata) and `report_id`. These scope case
IDs so matching test names from different repositories/jobs do not collide.
Missing SHA stays null. See [cross-repository collection](docs/cross-repository-tests.md).
Both new repositories' CI now preserve JUnit reports even when tests fail;
xprobe also emits the shared importer's compact failure JSON.

## Factor input prototype (Issue #8)

`generate_cases()` samples the whole explained corpus. The independent
`generate_factor_cases()` creates inputs from the built-in boundary product
(currently six text × six number presets). Candidate counts follow the enumerated
product. See [factor schema and scope](docs/factor-generation.md).

```python
report = xprobe.generate_factor_cases(seed=7, count=10)
inputs = report['cases']  # value contains {'text': ..., 'number': ...}
encoded = xprobe.corpus_to_json(inputs)
```

The caller maps these fields to its own API and supplies its own expectations.
The generator never executes inputs. Counts and the source coverage matrix are
returned even when `count=0`. Binary low-rank approximation is deferred.

## Direct standalone use (0.3)

```sh
python xprobe.py
python xprobe.py --search TODO --root .
python xprobe.py --corpus
```

Python alone is sufficient, including `python -S /path/to/xprobe.py`.
No pip, virtual environment, pytest or JUnit setup is required. The current
working directory is the default scope.

The main is only an entry/formatting layer: --search calls `search_files` and --corpus calls
`known_bad_cases` + `corpus_to_json`; a mode is required (there is no default). Discovery does not repair files, run tests,
or interpret reports. Explicit reading modes below can repair a text view.
Existing API scope, exclusions, limits and safety caveats apply.

Default discovery shows existing redacted key/location evidence and explicit
errors/skips/truncation. No findings is a normal result, not proof of safety.
--search deliberately prints raw matching lines; review before sharing.
Exit 0 means observation completed, 1 means explicit search found no matches,
and 2 means invalid or partial observation. Output goes to stdout only.
JUnit/native pytest remain existing optional helpers, not the main purpose.

## Explaining an outcome (0.4)

`explain_outcome(records, target)` ranks simple conditions on record fields that
separate a yes/no outcome: `field == value`, `field <= t` / `field > t` at midpoints
of observed numbers, and `[A] and [B]` / `[A] or [B]`, held as integer bitsets
(the same representation as `case_factor_matrix`). Results are ordered by MCC,
then fewer predicates; formulas selecting the same rows appear once, and each
lists up to `max_ids` counterexample ids (default 20; `fp_ids`: predicted yes
but no, `fn_ids`: missed). Each result also includes `fp_ids_total` /
`fn_ids_total`, `fp_ids_omitted` / `fn_ids_omitted`, and
`fp_ids_truncated` / `fn_ids_truncated`. Totals count records even when IDs
repeat. These are additive fields in `xprobe.explain.v1`; existing fields and
ranking are unchanged. The CLI appends `(+N more)` to incomplete ID lists.
Nested dicts flatten to dotted names; a missing field never matches.

```python
report = xprobe.explain_outcome(press_records, ('hit.self', False), id_field='label')
report['results'][0]  # {'expr': 'box.height > 81', 'mcc': 0.8, 'tp': 4, 'fp': 0, 'fn': 1, 'fn_ids': ['r8'], ...}
```

```sh
python xprobe.py --explain presses.jsonl --target hit.self=false --id label
python xprobe.py --explain cases.json --target-differs expected_tool_family,chosen_family --id id
```

One line per formula, so a long record list costs a few lines of context. This
describes the sample it is given (no validation on new records) and uses no
low-rank factors. Exit codes: 0 = at least one formula, 1 = none, 2 = input error.

## Normalized search and named patterns (0.4)

Ad-hoc regex tricks that sibling repositories each re-implemented are built in.
`normalize` searches a normalized view of every line but reports the **original**
line/column and text (`normalized` holds the view):

| step | effect | typical use |
| --- | --- | --- |
| `ansi` | drop terminal escape sequences | colored CI logs |
| `nfkc` | NFKC per base + combining marks (full/half width, `ｶﾞ`→`ガ`) | Japanese text, scraped HTML |
| `casefold` | full case folding (`ß`→`ss`) | case-insensitive across scripts |
| `spaces` | drop whitespace inside a line | sequences or tokens split by spaces |
| `vs16` | drop U+FE0E/U+FE0F/ZWJ | emoji identifiers |
| `mojibake` | repair recognized, byte-reversible Japanese mojibake spans | garbled text and legacy CSV exports |

Literal patterns are normalized with the same steps; regexes are written for the view.
`preset=` (or `--preset`) uses a named regex instead of a pattern; `pattern_presets()`
lists them: `git-sha`, `sha256`, `iso-timestamp`, `url`, `python-frame`,
`python-exception` (also after pytest's `E   `), `node-error`, `npm-error`,
`compiler-error`, `credential`, `ci-path`, `hex-address`, `ansi`.

```sh
python xprobe.py --root logs --preset python-exception --normalize ansi --brief
python xprobe.py --root data --search 'ACGT' --normalize spaces,casefold --brief
python xprobe.py --presets
```

`--brief` prints one `path:line:column: 'match'` line per match instead of JSON.

## Read legacy text without choosing an encoding

```sh
python -S xprobe.py --read-text excel-export.csv
python -S xprobe.py --read-text saved-page.html --text-report
python -S xprobe.py --read-text - < old-log.txt
python -S xprobe.py --search 'こんにちは' --normalize mojibake --root exports --brief
python -S xprobe.py --mojibake --root exports
```

The `--read-text FILE` mode automatically tries common encodings and repairs
recognized mojibake.
It prints a UTF-8 reading view without changing the input file. The default
read limit is 1,000,000 bytes, adjustable with `--max-bytes` and also enforced
for stdin. A partial reading still exits 0 so a viewer can show the useful
content; warnings go to stderr. `--text-report` returns the text and diagnostics
as JSON instead. Missing/oversized files and recognized binary/container input
exit 2. The separate `--mojibake` scanner retains exit 1 for detected findings.

```python
from pathlib import Path
import xprobe

report = xprobe.readable_text(Path("excel-export.csv").read_bytes())
print(report["text"])
report["encoding"]       # e.g. "cp932"
report["source"]         # "bom", "declared", "heuristic" or "fallback"
report["status"]         # "partial" if byte decoding or recognized repair is incomplete
report["decoding_status"] # "decoded" or "partial" at the byte-decoding stage
report["restoration_status"] # "unchanged", "candidates_applied" or "partial"
report["source_hex"]     # exact original bytes, including BOM and invalid bytes
report["decoded_text"]   # decoded view before any mojibake repair
report["findings"]       # original spans, candidate replacements and round-trip evidence
```

`decode_text(bytes)` provides just the decoding stage. Both APIs are pure,
standard-library functions: callers can pass downloaded HTML bytes or CSV
bytes directly, without selecting a codec or installing a detector.

| Evidence | Reading strategy |
| --- | --- |
| UTF-8 / UTF-16 / UTF-32 BOM | Use the indicated encoding and remove the signature |
| HTML meta / XML declaration in the first 4 KiB | Try the supported hint; try finite alternatives when it conflicts with a more readable decoding |
| ISO-2022-JP escape signature | Try ISO-2022-JP, with a UTF-8 fallback for a conflicting hint |
| Valid UTF-8 | Preserve the decoded Unicode text, including other languages and emoji |
| Otherwise | Compare UTF-8, CP932 and EUC-JP using explicit Japanese-character heuristics |
| Invalid bytes in the selected reading | Show literal `\xHH` escapes and mark the result `partial` |

Candidate scores are disclosed in `candidates`; they are not probabilities.
Short or mixed-encoding inputs can remain ambiguous. The declaration sniff is
a bounded hint reader, not a complete browser encoding algorithm. BOM-less
UTF-16/32 is not guessed. ZIP/OLE containers, including `.xlsx`/`.xls`, require
their format parser; this feature covers text and CSV exports, not workbook
layout, formulas, browser rendering or URL fetching.

`mojibake_text(str)` and `restore_mojibake(str)` operate on already decoded
strings. They recognize common UTF-8-as-CP932/CP1252 and CP932-as-CP1252 patterns.
An incremental decoder accepts only whole source-character / target-byte
boundaries and checks the reverse byte conversion. A failed unit is retained
while other units can still be repaired. For example, a garbled greeting
followed by normal Japanese or French keeps that normal suffix. U+FFFD stays
U+FFFD with `status="unrecoverable"`; missing original information is not invented.
The same non-overlapping candidate selection feeds restoration and search.

Reversibility does not prove the author's intended language. `status="repaired"`
on a finding denotes a reversible candidate. `decoding_status` describes byte
decoding; `restoration_status` reports incomplete recognized runs separately.
Residual markers in a partly repaired run are retained as `unresolved_candidate`
findings. Unknown mojibake can remain; `unchanged` does not prove clean input.
`source_hex` retains the exact original bytes for reconstruction: the display's literal
`\xHH` escapes can also occur naturally in the source. `decoded_text` and each
finding's original `text` retain the pre-repair view and source coordinates.
Decoding candidates expose `roundtrip`; noncanonical codec byte mappings are
reported explicitly and the original bytes remain in `source_hex`.

`mojibake_scan()` includes per-file `decodings` diagnostics. `search_files()`
automatically enables decoding when `normalize="mojibake"` and no encoding
is supplied; `encoding="auto"` also enables it explicitly. An explicit codec
keeps strict decoding, and searches without the mojibake step keep their UTF-8
default. Search coordinates refer to the original decoded text, not byte offsets.

The implementation uses a fixed candidate set and incremental state instead
of unbounded brute-force transforms or model calls. The regression cases check
known transformations, neighboring clean text, partial byte input and search
coordinates; all runtime code remains in the vendorable `xprobe.py`.

## Loading TOML and YAML without pip (0.4)

`load_toml(text)` uses Python's standard-library `tomllib` only.
Dates, times and integers retain their native Python types, including nested
signed 64-bit integers. No Node process or JavaScript parser is needed.
`load_yaml(text)` uses Node with `js-yaml`: `schema="failsafe"` (default) returns
only strings, lists and dicts like PyYAML's `BaseLoader` (so `on:` stays `"on"`),
`schema="core"` types scalars by YAML 1.2 (`yes` stays a string). The YAML package
resolves through `NODE_PATH` or the current directory (`npm i --no-save js-yaml`);
without them a `RuntimeError` says what is missing (also on a timeout); a missing or older
Node raises cli_args' `NodeNotFoundError`. Text goes through stdin to a fixed
script; nothing in the input is evaluated.

`xprobe.py` remains one file. Only YAML loading needs Node 26+.
YAML requires the locked `vendor/cli_args.py` (its `run_node`) relative to the script.
If copying `xprobe.py`, include that provider and its license for YAML use; no second launcher is embedded.
Search, TOML and other non-XML/non-Node commands still work from the single file. JUnit file commands use Ironmate's locked `vendor/xml_structure.py`, or an explicit trusted `--xml-source` path when copying/installing xprobe separately. The identity and annotation APIs take an already bounded ElementTree root.
`python xprobe.py --load yaml` exits 2 with a diagnostic when the launcher, Node or reader package is missing.

```sh
python xprobe.py --load yaml .github/workflows/ci.yml    # JSON on stdout
python xprobe.py --load toml pyproject.toml
```

`tests/test_load_config.py` verifies native TOML values, YAML parity with PyYAML,
and the canonical launcher dependency boundary.

## CI helpers: annotations, portability, several roots (0.4)

`junit_annotations(root)` turns failed JUnit testcases into GitHub workflow
commands (`::error file=…,line=…,title=…::first message line`). Check-run
annotations are readable through the API even when job logs and artifacts are
not, so printing them from a step puts failing test names where an agent or a
reviewer looks first. The file comes from the `file` attribute or the
`classname`; at most 50 lines, then a count of the rest.

```yaml
- if: failure()
  run: python xprobe.py --annotate-junit reports/junit.xml
```

`portability_findings(root)` reads Python sources with `ast` (nothing is
imported) and reports imports of stdlib modules newer than the minimum
interpreter (`tomllib` on 3.10), imports of modules removed by 3.12/3.13
(`distutils`, `cgi`, …) and files that do not parse. Imports under
`try/except ImportError` or `if sys.version_info …` count as guarded. The
minimum comes from `requires-python` in `pyproject.toml`, else 3.10.
`--windows-locale` adds hints that matter on Windows runners, where the locale
encoding is cp1252: `read_text()`/`write_text()`/text `open()`/`subprocess`
`text=True` without `encoding=`, and bytes cp1252 cannot decode. The hints do
not change the exit code (1 only for import or parse findings).

```sh
python xprobe.py --portability                      # this checkout
python xprobe.py --portability --min-python 3.10 --root ../a --root ../b
python xprobe.py --search tomllib --root ../a --root ../b --brief
```

`--root` repeats for `--search` and `--preset` too; with more than one root,
paths are prefixed with their root.

## Emoji: sequences, reverse lookup and inventory (0.4)

```sh
python xprobe.py --emoji-find house            # name -> emoji (stdlib unicodedata)
python xprobe.py --emoji-find "flag jp"
python xprobe.py --emoji-explain "TEXT"        # split into sequences: code points and names
python xprobe.py --emoji --root ../a --root ../b --brief   # which emoji are used where
```

`emoji_sequences(text)` finds whole emoji sequences (ZWJ, skin-tone modifiers,
flags, keycaps, subdivision tag flags) using the Extended_Pictographic table and the
UTS #51 sequence shape, with offsets, `kind`, and an `identity` without U+FE0F (the
same rule as BrowserTestKit's `route_trail.py`, so `❤️` and `❤` are one emoji).
Text-default symbols such as the copyright sign only count with U+FE0F.
`emoji_name()` and `emoji_find()` use this interpreter's `unicodedata`, which names
single code points only: a ZWJ sequence reads as its parts (`WOMAN + PERSONAL
COMPUTER`), and very new emoji are unnamed on older Pythons (`unicodedata.unidata_version`
is reported). `--emoji-names FILE` (or `names=load_emoji_names(FILE)`) takes CLDR names from QueRyu's accumulated 📜 `emoji_names.toon` first (a `.toon` file is read by Ironmate's `parse_toon` from `vendor/json_structure.py`, or `json_structure.py` beside a vendored xprobe, with its pinned `toon_format`; other files are stdlib JSON), naming skin-tone/hair variants from their base (`woman technologist: medium skin tone`), so names work offline without unicode.org. `emoji_inventory(roots)` counts identities across roots with the
spellings used (`forms`, to catch a heading written both with and without U+FE0F),
file counts and first locations.

`tests/test_emoji.py` mirrors the table against Node's
`\p{Extended_Pictographic}` for every code point and the sequences against
`\p{RGI_Emoji}` (RegExp `v` flag; this repository's Node floor is 26+) on `tests/fixtures/emoji_corpus.txt`;
both skip without Node. Extended_Pictographic is not stable across Unicode versions (Unicode 17 narrowed it); the table is Unicode 16.0's, so it must equal Node's on 16.0 and be a superset on newer versions.

## Hidden text: invisible and deceptive characters (0.4)

```sh
python xprobe.py --hidden-rules                         # rule, severity, what it matches
python xprobe.py --hidden-text --root ../a --brief      # 1 if anything at/above --min-severity (default medium)
python xprobe.py --hidden-text --min-severity high --kinds tag_text,bidi_control --root .
python xprobe.py --strip-hidden untrusted.txt > clean.txt   # '-' reads stdin
```

`hidden_text(text)` matches rules for characters that change what a reader,
reviewer or model receives without showing on screen: prompt-injection text
hidden in Unicode tag characters (`tag_text`, with the hidden ASCII in
`decoded`), bytes smuggled as a run of variation selectors (`variation_payload`,
decoded one byte per selector), Trojan Source bidi controls (`bidi_control`, with
"not closed before end of line" when an override or isolate is left open),
IDN punycode homoglyphs, mixed-script domain labels and confusable URL delimiters
(`homograph_url`, with `decoded` host labels), zero-width characters, stray variation
selectors, other invisible format characters and Hangul fillers, Latin/Cyrillic/Greek
homoglyph words (`mixed_script`, with the minority code points in `odd`), and low-severity
direction marks, soft hyphens and private-use code points. Valid emoji ZWJ
sequences, VS15/VS16 after a base, subdivision flags, ideographic variation
sequences, a leading BOM and ZWJ/ZWNJ inside joining scripts (Persian, Indic)
are left alone, using the same emoji grammar as `emoji_sequences`.

`homograph_url` inspects the URL authority, not Unicode in paths, queries or
fragments. `decoded` is the host with ACE labels decoded and IDNA dot aliases
normalized; `start`/`end` cover the matched URL (excluding trailing prose
punctuation). Latin/Cyrillic and other homoglyph-script mixtures **within a
label** are high-severity candidates. Merely using different scripts in separate
labels, Japanese script mixtures, or Punycode is not evidence of spoofing.
Whole-script candidates require every letter in a label to belong to a small
ASCII-confusable Cyrillic/Greek subset; this is a conservative heuristic, not a
complete UTS #39 skeleton, ownership check, or maliciousness verdict. Valid IDNA
dot aliases (`。`, `．`, `｡`) retain a **medium** spelling advisory and are omitted
at `min_severity="high"`; delimiter lookalikes in the authority remain high.
The rule metadata reports its maximum severity. Standard-library IDNA decoding
uses IDNA 2003; malformed or unsupported ACE labels are left undecoded. The
scanner is not a browser URL validator and does not percent-decode hosts.
`strip_hidden()` keeps reported URLs intact while still removing independently
reported hidden characters.

References: [Unicode UTS #39](https://www.unicode.org/reports/tr39/),
[Python IDNA codec](https://docs.python.org/3/library/codecs.html#encodings-idna).

A finding is a rule match, not a verdict on intent: real pages use U+200B as a
line-break hint, and RTL text needs direction marks, which is why those rules sit
at medium/low. `strip_hidden(text)` removes what the selected rules match (homoglyph
words are reported, not rewritten); keep the `hidden_text` report alongside, since
stripping alone hides that anything was there. `hidden_text_scan(roots)` adds
`path`/`line`/`column`; output is ASCII-escaped, so a scan never replays the
characters it reports.

### From Node (`vendor/py_launch.cjs`, Node 26+)

```sh
node vendor/py_launch.cjs --env-var XPROBE_PYTHON -- xprobe.py --hidden-text --root untrusted.txt   # same JSON and exit codes as xprobe.py
node vendor/py_launch.cjs --env-var XPROBE_PYTHON -- xprobe.py --strip-hidden - < untrusted.txt
```

`xprobe.py` runs through the vendored shared launcher `vendor/py_launch.cjs` (pinned in
`vendor.lock.json`); there is no per-tool `.cjs` wrapper. Arguments, stdin/stdout/stderr and
the exit code are passed through unchanged; Python runs with `-S`. `XPROBE_PYTHON` picks
the interpreter. Launcher failures (a Node older than 26, no compatible Python, spawn error, signal) exit 2.
Supported use needs Python 3.12+ and has no in-process JavaScript API.
The result parity workflow compares seeded corpus generation and JUnit import on Python 3.12–3.14 with the Python 3.15 outputs by SHA-256.

The former native JavaScript twin of the hidden-text rules (`hiddenText`, `stripHidden`,
`hiddenTextRules`, and the old `xprobe.cjs` wrapper) was retired so that every
repository uses the same Python-backed launcher. `tests/test_fleet.py` checks
parity with `xprobe.py`, and `node --test tests/xprobe.test.cjs` is the Node-side smoke test.


## Convention-driven file and Python discovery

`discover_files(root, include=("*.yml", "*.json"))` lists files by injected naming
rules. `discover_python(root, patterns=("load_*", "validate_*"))` finds Python
definitions across a directory. `python_symbols(source, pattern="*")` handles
in-memory source. These use stdlib `fnmatchcase` and `ast`; no test naming rule
is built in and targets are not imported. Multiple patterns are ORed.

```sh
python xprobe.py --symbols xprobe.py --symbol-pattern '*search*' --brief
python xprobe.py --symbols . --exclude-dir tests --exclude-dir vendor --symbol-pattern 'load_*' --symbol-pattern 'validate_*' --brief
python xprobe.py --discover --root . --include '*.yml' --include '*.toml' --include-hidden --brief
```

Definition results include paths, lexical dotted names and line numbers. Use
`--symbol-kind class` (or `function`/`async_function`) to narrow by kind.
Use `duplicate_python_symbols(roots, ...)` or `--duplicate-symbols` to locate
exact AST copies within and across explicit checkouts. It reports review
candidates, not semantic equivalence or authorization to delete.

```sh
python -S xprobe.py --duplicate-symbols --root ../Ironmate --root ../OnTautoLogy --exclude-dir vendor --exclude-dir fixtures --symbol-pattern load_vendored --max-matches 10000 --brief
```

Exit 0: complete scan without groups; 1: candidates; 2: incomplete/error.
See [cross-repository recipes, trial results and limits](docs/stdlib-discovery.md).

## Runtime and development Python policy

The standard-library runtime and development/test environments support Python
3.12+, declared by `project.requires-python` in `pyproject.toml`. The separate
`runtime-compatibility` CI lane executes
behavior tests with `python -S` on Python 3.15, without installing pytest or any third-party
package. Development/test dependencies use a committed uv lock:

```sh
uv sync --locked --python 3.12
uv run --locked pytest
python -S -m unittest discover -s tests -p test_xprobe.py -v
```

`pyproject.toml` is the canonical Python floor and development dependency
definition. The shared
vendored launcher supports the optional YAML path. Portability analysis can still
target Python 3.10 or other versions independently of the interpreter running
xprobe. CI pins checkout v7.0.1,
setup-node v7.2.0, setup-uv v10.4.1, and upload-artifact v7
by full commit SHA (or major tag for upload-artifact), and uses the latest uv.
Python for CI comes from setup-uv (`actions/setup-python` is not used).
``load_yaml`` requires Node 26+ and the locked ``vendor/cli_args.py``.
The standalone non-Node commands do not require that file. Setup actions using
Node 24 require runner 2.327.1 or newer (GitHub-hosted runners are used).

## Focused test discovery

Standard library only (`-S`, Python 3.12+), from the repository root; `-k` narrows to a test or class name:

```sh
python -S -m unittest discover -s tests -p test_portable_output.py -v
python -S -m unittest discover -s tests -p test_portable_output.py -v -k test_default_pattern
```

Flag meanings, "zero tests is not a pass" and the boundary with the full pytest suite: the parent's [standard-library discovery commands](https://github.com/myon-bioinformatics/myon-bioinformatics/blob/main/docs/unittest-discovery.md).


## uv: install the single-file command

Runtime dependencies remain empty. From this repository root:

```sh
uv tool install .
xprobe --help
```

Or use it once without registering a persistent command:

```sh
uvx --from 'git+https://github.com/myon-bioinformatics/xprobe.git@main' xprobe --help
```

For Python imports in another project, use `uv add /absolute/path/to/xprobe` and
`uv run python -c 'import xprobe'`. `uv tool install` uses a separate environment.
Use a reviewed full commit SHA instead of `main` when reproducibility is required.
Only `xprobe.py` is installed; development dependency groups are not runtime requirements.

## Shared CPython branch-trace helper

`scripts/branch_trace.py` owns the standard-library-only opcode branch tracer formerly maintained independently in TaxOntOy and OnTautoLogy. Consumers lock the exact source and license, and keep their own selection of target modules, trace receipt aggregation and coverage policies. The provider tests the large-jump and subprocess contracts. This helper is separate from the installed single-file xprobe CLI; it does not add a runtime dependency. CPython bytecode-version regressions must be diagnosed here rather than patched independently in consumers.

### Relocation probe

`relocation_probe(root, files, observe=...)` checks whether a declared set of
files remains usable after placement changes. It snapshots the declared bytes,
stages the original layout in a temporary directory, cleans it up, and stages
the relocated layout in a different temporary directory with spaces and Unicode
in its name. It never moves the source checkout or copies undeclared files.

```python
from xprobe import relocation_probe

report = relocation_probe(
    checkout,
    {"scripts/tool.py": "talklib/tool.py"},
    observe=lambda workspace, paths: paths["scripts/tool.py"].read_bytes(),
)
```

For real integration checks, supply an observer that runs the declared entry
with cli_args in a fresh process, sets cwd/environment explicitly, raises on
nonzero exit/timeout, and returns comparable domain output bytes (not timings
or temporary absolute paths). A pass covers only that manifest and observer.
`baseline_failed` is inconclusive; `relocated_failed` and `output_changed`
are relocation regression candidates. The result contains output digests and
exception type, not raw output or exception messages. The separate
`baseline_snapshot_sha256` and `candidate_snapshot_sha256` bind prepared
relative paths, permission modes and file bytes (sorted by relative path,
SHA-256 of the compact ASCII JSON array of `[path, mode, byte_sha256]` rows).
They exclude temporary root names, timestamps, and observer side effects.
A candidate snapshot digest is preparation evidence, not execution evidence;
check `candidate_attempted` and the output digests separately. Matching input
and output digests across trials do not establish observer determinism or
external environment equivalence. Keep detailed sanitized
command evidence in the caller. No shell, dependency discovery, network access,
or OS sandbox is provided by this API; use trusted callbacks and source trees.
A source-checkout acceptance test is still needed to detect missing manifest
files. Source paths must be relative regular files without symlinks; bytes are
bounded by max_bytes. No old-directory alias is generated.

#### Reusing an identical baseline within a batch

`relocation_probe_batch(root, trials, observe=...)` reuses a successful
baseline only within the call, for identical prepared inputs and declaration
order. Every candidate is staged and observed independently, and each receipt
reports `baseline_reused`. A trial may include an explicit
`observe_candidate` callable when the candidate needs a different declared
cwd or environment; the shared baseline observer must remain deterministic
and both observers must return comparable bytes. With no candidate callable,
the shared observer is used for both stages. Never infer the stage from call
counts or temporary-directory names. Use separate probes if the baseline
itself is being checked for drift.

#### Naming mutations within a relocation probe

Supply `python_renames` to the same relocation API; no second staging engine
is needed. For example, with a provider and a known consumer:

```python
report = relocation_probe(
    checkout,
    {"provider.py": "probe_module.py", "caller.py": "probe_entry.py"},
    python_renames={
        "provider.py": {"calculate": "probe_fn", "Worker": "ProbeClass", "instance": "probe_obj"},
        "caller.py": {"provider": "probe_module", "calculate": "probe_fn",
                      "Worker": "ProbeClass", "instance": "probe_obj"},
    },
    observe=run_acceptance,
)
```

`rename_python_names(source_bytes, names)` implements explicit lexical NAME
replacement, preserving strings, comments, encoding and unaffected text.
Rename and definition deletion reject non-byte-round-trippable source encodings
before observation (for example, noncanonical CP932 byte sequences).
Only the relocated snapshot is modified. Missing names, collisions, ambiguous
normalized spellings and invalid syntax reject the plan. Python's f-string
tokenization differs by interpreter version. The caller must select unambiguous
ASCII names and all intended lexical references; this is not semantic binding
analysis or an automatic refactor. Intentional external names (serialization,
plugin registrations, public contracts, dynamic strings) require an explicit
observer and interpretation; not every failure implies an unwanted coupling.

Unlike `probe_reference_mutations` (single-site faults that a check should
reject), this coordinated mutation should preserve declared behavior. Stale
string-based references remain detectable. Vary one factor at a time (file
name, identifiers, then combinations) to attribute failures; record the
manifest and provider revisions with the test evidence.

`relocation_factor_cases(["module", "function", "asset"], seed=42,
max_order=3, combination_count=4)` plans all single-factor cases first,
then a bounded, reproducible selection of declared combinations. Group
coordinated edits (e.g. module move and its static import rename) under one
factor ID. The caller composes the declared edits and runs `relocation_probe`
for each case. `all_candidates_selected` describes plan selection only;
actual execution, mutation coverage and observed results remain separate.


#### Deletion mutation (removal of a redundant provider)

Use the same `relocation_probe` with an identity layout to compare a known
working baseline against a candidate with deliberately removed files,
unique top-level Python function/async function/class definitions, or
single-binding ordinary top-level imports. For example:

```python
report = relocation_probe(
    root,
    {"canonical.py": "canonical.py", "legacy.py": "legacy.py",
     "consumer.py": "consumer.py"},
    observe=observe,
    delete_files=["legacy.py"],
)
```

For a symbol trial instead, supply
`python_deletions={"legacy.py": ["old_function", "OldClass"]}` and omit
`delete_files`. Only declared original names may be removed; there are no
implicit aliases, recursive discovery or source-tree writes. The remaining
AST is checked before running the observer. For an import trial, supply
`python_import_deletions={"consumer.py": ["calculate"]}` to remove a unique
single-binding top-level import by its local name (including an explicit
alias). Grouped, star, future, nested or ambiguous import sites are rejected;
no remaining statement may change. Imports and definitions can be selected
together, but a batch result is not individual causality.
Do not mix removal with
relocation/renaming in one trial. Multiple removals in one trial establish
only a batch result, not individual causality.

The report is `xprobe-deletion/1` with explicit removed paths/definitions
(and `deleted_imports` for an import trial),
`baseline_sha256`, `candidate_sha256`, and status. `baseline_failed` is
inconclusive; `deletion_failed` is an observed execution regression;
`output_changed` indicates semantic/output drift. A `pass` means the
declared observer produced identical bytes, not that all consumers or
all executions are independent. Include consumer tests, build and packaging
checks in the observer or separate trials; a fixed-path test failure can
be a stale test contract rather than a runtime dependency. This remains
an explicit experiment on trusted inputs, not a sandbox or automatic
source deletion authorization.

#### Compiler scope inventory and conservative local-name mutation

`python_scope_bindings(source)` exposes the running Python compiler's symbol
table: each scope, parent and symbol classification (local, global, nonlocal,
free, parameter, imported, assigned, referenced, etc.). IDs are child-index
paths for the supplied source/interpreter, not persistent identities or
cross-module resolution. The inventory does not import or execute source.

For an ordinary assigned local in a unique top-level function, use:

```python
rename_python_names(source_bytes, {"value": "probe_local"}, scope="calculate")
```

The same existing staging engine supports:

```python
relocation_probe(
    checkout, {"tool.py": "probe_entry.py"}, observe=run_acceptance,
    python_renames={"tool.py": {"value": "probe_local"}},
    python_rename_scopes={"tool.py": "calculate"},
)
```

Only the selected function body's AST Name sites are rewritten. The standard
library symbol table verifies the binding; the existing token editor preserves
encoding, line endings, unrelated functions, attributes, and literal strings.
Known unsupported cases fail closed: parameters, imports, global/nonlocal
bindings, nested/generic scopes (including comprehensions and lambdas), special
exception/pattern binders for the selected names, and selected names in local
annotations. Target collisions anywhere in the file are rejected conservatively.
Every selected AST site must match a token; unsupported tokenizer behavior is
not silently accepted. Reflection (e.g. locals()["value"]) can still fail in
the candidate by design. Use an observer to validate behavior. This limited
step does not yet resolve individual closure references, methods, imports or
scope-normalized duplicate fingerprints for unsupported scopes. See
[stdlib discovery](docs/stdlib-discovery.md#scope-aware-renamed-fingerprints)
for the supported normalization and explicit incomplete cases.

## Integer popcount for exact factor selection

The opt-in greedy selector now counts marginal pair coverage with `int.bit_count`
rather than allocating a binary string for every candidate at every selection step.
The Python 3.9 runtime fallback is retired; the historical comparison remains reproducible
through the benchmark hook.
No feature, pair, candidate, or coverage bit is removed. The public output schema,
ID tie ordering and fill-to-budget behavior remain unchanged. No dependencies added.

```sh
python -S -m unittest discover -s tests -p test_factor_popcount.py -v
python -S scripts/benchmark_factor_popcount.py
```

Tests compare complete selected records with an independent set-based greedy oracle
on fixed-seed inputs (0/1/8/64/256 pairs, 40 candidates, five budgets), the real
built-in corpus, empty candidates, and equal-gain ties.

### Measurement

2026-11-04, Linux x86_64, CPython 3.12.14. Built-in corpus: 36 candidates,
42 pairs, selection budget 20. One warmup and 21 timed samples per implementation,
with alternating execution order. The benchmark switches only the popcount helper
and verifies identical selected IDs in every run. Raw samples, input SHA-256 and
selected IDs are in the TOON below. New runs report one
`environment` snapshot from vendored `yourself.collect()` instead of independent
Python/platform strings. The original measurement is unchanged.

Median full greedy selection: binary string 246,542 ns → integer 164,708 ns
(about 33.2% lower in this local measurement). This includes mask construction and
selection, but excludes generation of the input corpus. It is not evidence of CI
or build-time acceleration, lower distribution size, or a general application-wide
speedup. Bitmask width and the stored corpus remain unchanged.

~~~toon performance-evidence
python: "3.12.14 (main, Aug 25 2026, 14:00:49) [Clang 22.1.3 ]"
platform: Linux-6.18.57-x86_64-with-glibc2.39
candidate_count: 36
pair_count: 42
budget: 20
input_sha256: c39d8b4fbfe01c2f453de196c69a7e472ca654fa9a1bc11aee569bdcfb8bd34e
selected_ids[20]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative
samples_ns:
  binary_string[21]: 232921,246542,227012,225219,225670,241524,369156,338279,229095,255324,312711,351119,230628,245290,246631,245930,288084,261014,227392,265309,263688
  integer[21]: 198038,166671,161033,172029,159300,158999,186381,163066,224949,168333,299982,164708,378530,192009,160722,158879,160602,158139,229325,158929,159801
median_ns:
  binary_string: 246542
  integer: 164708
dependencies_added: 0
build_time_improvement: null
~~~
