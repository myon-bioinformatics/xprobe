# Convention-driven discovery beyond tests

Inject the conventions used by the project: filenames, Python names, kinds,
and directories to leave out. Nothing requires a `tests/` directory, a
`TestCase` subclass or a `test_*` prefix.

```sh
# Arbitrary files: config, workflows, data manifests, docs, images, etc.
python -S xprobe.py --discover --root ../project --include '*.yml' --include '*.json' --include-hidden --brief
# Production Python, with multiple naming rules (OR).
python -S xprobe.py --symbols ../project --exclude-dir tests --exclude-dir vendor --symbol-pattern 'load_*' --symbol-pattern 'validate_*' --brief
# Class families rather than methods; repeat --symbol-kind for OR.
python -S xprobe.py --symbols ../project --symbol-pattern '*Adapter' --symbol-pattern '*Reader' --symbol-kind class --brief
```

Public APIs:

- `discover_files(root, include=('*',), exclude_dirs=..., include_hidden=False, max_files=5000)` returns relative `files`, `errors`, `skipped`, and `truncated` without reading file contents.
- `discover_python(root, include=('*.py',), patterns=('*',), kinds=(), exclude_dirs=..., include_hidden=False, max_files=5000, max_bytes=1000000, max_symbols=1000)` adds `symbols` and `scanned` (successfully parsed files).
- `python_symbols(source, pattern='*', kinds=())` also accepts a sequence of patterns; a name matching several patterns is emitted once per definition.

Filename rules match basenames OR root-relative POSIX paths. Symbol rules match
short OR lexical dotted names. Matching is case-sensitive on every OS; `*`
spans separators/dots (fnmatch, not gitignore). Name alternatives are ORed and
kind filters intersect that result. An empty pattern sequence selects nothing.
Default directory exclusions: `.git`, `.venv`, `venv`, `node_modules`,
`__pycache__`, `build`, `dist`; API callers may replace them, while repeated CLI
`--exclude-dir` adds to them. Hidden entries require `--include-hidden`.

Directory discovery has one root per invocation. The file limit applies to
matched regular files, not every visited directory entry; byte limits apply per
source file, and the symbol limit covers the whole root. Sorted traversal is
deterministic for an unchanged tree. Exact limits are complete until one more
match is observed. Source parse/read failures do not erase successful results.
JSON and brief diagnostics retain errors, skips and truncation; exit 2 marks
incomplete/error results, 1 marks no matches and 0 marks complete matches.
Symlinks are not deliberately followed; filesystem races are not isolated.

## Cross-repository one-liners

From an xprobe checkout next to these project checkouts:

```sh
python -S xprobe.py --symbols ../search_seq_including_spaces --include sequence_readers.py --include structured_readers.py --include 'protein/*.py' --symbol-pattern 'read_*' --symbol-pattern '*validate*' --brief
python -S xprobe.py --symbols ../Ironmate --exclude-dir tests --exclude-dir vendor --symbol-pattern '*transform*' --symbol-pattern '*export*' --symbol-pattern '*render*' --brief
python -S xprobe.py --symbols ../browser-test-kit --include 'scripts/*.py' --symbol-pattern '*probe*' --symbol-pattern '*capture*' --symbol-pattern '*validate*' --brief
python -S xprobe.py --symbols ../myon-bioinformatics --include vendor_sync.py --include 'tools/*.py' --symbol-pattern 'validate*' --symbol-pattern 'verify*' --symbol-pattern 'collect*' --brief
```

These are developer inspection commands against explicit checkouts, not vendor
lock changes. Existing consumer copies do not acquire a new API until separately
updated through their normal vendor process. No workflow, deployment or product
runtime dependency is added by using these recipes.

The production recipes above were run on 2026-10-21 with these immutable source
revisions. All completed with no errors, skips or truncation:

| Repository | Revision | Parsed files | Definitions |
| --- | --- | ---: | ---: |
| search_seq_including_spaces | `725a3602327b083e60263a1eabc83a82436b84c3` | 9 | 6 |
| Ironmate | `68898410f540ee25187f278e4a81e0b8fc0ef191` | 55 | 11 |
| browser-test-kit | `75d736d26f6752ff7bc1436ae414f6578e321f43` | 31 | 7 |
| myon-bioinformatics | `2192ff22acafdd09e80ac722df91ee937aaedd5e` | 4 | 12 |

An additional browser-test-kit file-discovery trial selected 6 YAML files,
including hidden workflow files. [Machine-readable historical native evidence](#historical-native-measurement-receipt)
records every source path/hash, query option and discovered definition. Counts
describe these snapshots, not expectations about future project versions.

Final extension validation on Python 3.12.14 / Node 24.19.0: **505 pytest cases
passed**, **99.06%** combined statement/branch coverage (90% required), using
the CI event adapter. The 30 focused discovery cases cover production naming,
file rules, errors, exclusions, hidden paths, exact limits and nonexecution.
All four production recipes were also run through the standalone `python -S`
CLI and matched the API counts. Compilation, diff checks and Python 3.9 grammar
parsing passed; grammar parsing is not a Python 3.9 runtime run.

## Where the idea came from

`unittest discover` combines filesystem traversal, name matching, imports and
test loading. Its reusable name-matching pieces are ordinary stdlib APIs:

| Piece | Public API | Use in xprobe |
| --- | --- | --- |
| Match filename wildcards | `fnmatch.fnmatch` | Existing `search_files` uses `fnmatchcase` for consistent case sensitivity across operating systems |
| Filter qualified test names | `fnmatch.fnmatchcase` | New `python_symbols` filters short or lexical dotted definition names |
| List live members | `dir`, `getattr`, `callable` | Useful for already loaded trusted objects; not used to inspect source files |
| Parse definitions without imports | `ast.parse`, `ast.iter_child_nodes` | New static definition inventory; a separate choice from unittest's runtime loading |

This uses public standard-library functions, with no copied unittest internals
or new dependency. `TestLoader.discover` itself imports target modules, can call
`load_tests` hooks and constructs test instances; it is not a general-purpose
read-only source scanner. The new API inventories definitions, not runnable tests.
Inherited tests, fixtures, parametrized expansions, aliases and dynamic members
are outside its scope. Conditional definitions are included even when their
branch would not execute. Grammar support follows the running Python version.

## One-liners

```sh
# File contents -> names; no target import or test execution.
python xprobe.py --symbols tests/test_xprobe.py --symbol-pattern '*Tests.test_*' --brief
python xprobe.py --symbols xprobe.py --symbol-pattern '*search*' --brief
python -c "from pathlib import Path; from xprobe import python_symbols; print(python_symbols(Path('xprobe.py').read_bytes(), pattern='*search*'))"
```

`python_symbols(source, pattern='*')` takes a string or source bytes (including
Python encoding cookies and UTF-8 BOMs). It returns `name`, `qualname`, `kind`
(`class`, `function`, `async_function`) and 1-based `line`, sorted by qualified
name then line. A pattern matches either the short name or lexical dotted name;
`*` also spans dots. Nested function names use lexical scopes (`outer.inner`),
without Python runtime `<locals>` segments. Repeated definitions remain separate.
It does not return source snippets, signatures or literal values.

The single-file CLI reads at most `--max-bytes + 1` bytes (default 1,000,001),
rejects nonregular inputs/symlinks, and caps output at `--max-matches` (default
1000). Exit statuses: 0 = found, 1 = no definitions matching, 2 = input error or
truncated output. JSON retains `truncated`; `--brief` prints a truncation notice.
Diagnostics print the exception type, not source text. Parsing is not a resource
sandbox; the byte bound limits input size, not all parser memory/CPU usage.

## Initial single-file validation

The controlled trial compares `test_*` names from a source class with public
`unittest.TestLoader.getTestCaseNames` on an equivalent trusted in-memory class.
No test methods run. Separate fixtures contain top-level writes, exceptions,
missing imports and decorators: all remain unevaluated. Regressions cover nested
classes/functions, async definitions, conditional definitions, comments/string
false positives, case sensitivity, duplicate definitions, encodings, CLI limits,
invalid inputs and standalone `python -S` use. Run the suite once with pytest;
the unittest API above is an oracle inside a pytest test, not a second test run.

On 2026-10-21, the trial on xprobe main `d586668535ce68572dfaaa91a96ded533945a2dc`
plus this change found 5 definitions for `*search*` in `xprobe.py`. The
`*Tests.test_*` pattern found 16 definitions in `tests/test_xprobe.py`, including
3 nested helpers because `*` spans dots. This illustrates why a source inventory
must not be presented as a runnable-test count. Added regressions: 13 passing
pytest cases on Python 3.12.14; standalone execution uses `python -S`.
The full pytest suite, using the CI event adapter and branch-coverage gate,
passed all 488 cases with 99.30% combined statement/branch coverage (90% required).
`git diff --check`, compilation and a Python 3.9 grammar check also passed;
the grammar check is not an actual Python 3.9 runtime test.

References:

- [CPython 3.13 unittest loader](https://github.com/python/cpython/blob/3.13/Lib/unittest/loader.py): `_match_path`, `getTestCaseNames`, `loadTestsFromModule`.
- [unittest discovery](https://docs.python.org/3/library/unittest.html#test-discovery).
- [fnmatchcase](https://docs.python.org/3/library/fnmatch.html#fnmatch.fnmatchcase).
- [ast](https://docs.python.org/3/library/ast.html).

## Duplicate definitions across repositories

```sh
python -S xprobe.py --duplicate-symbols --root ../Ironmate --root ../OnTautoLogy --root ../DRAgoWing --exclude-dir vendor --exclude-dir fixtures --symbol-pattern load_vendored --max-matches 10000 --brief
```

`duplicate_python_symbols(roots, ...)` uses `discover_python` and the opt-in
`fingerprint=True` flag of `python_symbols` / `discover_python`. It groups
SHA-256 fingerprints of exact definition ASTs: name, signature, decorators,
docstrings and body retained, comments/formatting/source coordinates ignored.
Default selection is synchronous and asynchronous functions; request classes
with `--symbol-kind class`. Use the same running interpreter for comparisons.
Scopes, referenced globals and caller semantics are not resolved. A matching
group therefore requires human/consumer review before removal; absence of a
group does not prove the absence of semantically equivalent implementations.

Roots must be explicit and disjoint, with at most 64 roots. Existing file,
byte and symbol limits apply per root. Exclude known vendor/generated/evidence
directories when looking for owned implementations; intentional fixed-SHA
copies are not deletion candidates. The report retains each scan's errors,
skips, counts and truncation; empty or incomplete scans exit 2, complete
findings exit 1, and complete scans without findings exit 0. Only identities,
locations and fingerprints are returned, not source contents. No code is
executed and no repository files are changed by the scanner.


### Rename-normalized candidates

Use the same bounded scanner with `fingerprint_mode="renamed"` or:

```sh
python -S xprobe.py --duplicate-symbols --duplicate-fingerprint renamed --root ../consumer --root ../provider --exclude-dir vendor --exclude-dir tests --exclude-dir docs --max-matches 10000
```

This mode uses the [scope-aware normalization described below](#scope-aware-renamed-fingerprints).
Both modes report the fingerprint mode and interpreter version. Literal values,
operators, keyword labels, attributes and external references remain in the
fingerprint; unsupported binding structures are explicitly exact-only. Renamed matches are candidates for ownership review,
not proof of equivalent behavior, a required dependency, or permission to
delete. Different algorithms with the same outputs can remain undetected.
Confirm the responsible provider and real consumer behavior before adding
a reviewed ownership rule; exclude intentional locked copies and evidence.

The composed negative-control regression
`test_deliberate_duplicate_injection_and_retirement` starts with separate
provider and consumer roots, injects a clone using the real
`rename_python_names()` mutator, and expects exact detection to miss it
while the renamed CLI exits 1. It excludes an intentional vendor copy and
rejects a distinct external operation. The same fixture then observes an
actual Python consumer with `relocation_probe(delete_files=...)`: deletion
fails with the stale import and succeeds after switching to the canonical
provider. Finally the removed clone leaves a clean scan (exit 0). The test
does not establish general semantic equivalence or prove all other consumers
are independent; it validates the detection-to-retirement mechanism with a
controlled, reproducible counterexample.

### Scope-aware renamed fingerprints

The existing renamed fingerprint now uses the Python compiler's lexical
symbol table for supported module-level function definitions. Parameters and
ordinary assigned locals are normalized by binding, not file-wide spelling.
Comprehensions have separate lexical frames; their first iterable is evaluated
in the surrounding frame. External names, imported names, attributes,
defaults, decorators, annotations and constants are retained. This is a
candidate detector, not a proof of behavior, keyword API or reflective
equivalence.

Nested definitions/closures, classes, lambdas, generic definitions, local
annotations, assignment expressions and special binders are exact-only until
their binding semantics are supported. The report distinguishes
`fingerprint_kind` (`scope_normalized` or `exact_only`), per-scan counts,
and `normalization_complete`. In renamed mode CLI exit 2 also covers
incomplete normalization, even when the source scan itself is complete.
Exact-only matches can still appear in the groups. Narrow the declared
symbol scope for a conclusive renamed-fingerprint experiment; do not
interpret an incomplete report as absence of duplicates.

Use existing mutation and acceptance probes to validate any actual removal.
Digests for renamed mode are intentionally changed; compare new results
under a fixed xprobe revision and Python AST grammar.

## Historical native measurement receipt

This is the complete historical record, not a new run. The [original JSON](https://github.com/myon-bioinformatics/xprobe/blob/bfc1db64c4288c8e60ece88a499cf501a9c4f6a7/docs/evidence/convention-discovery.json) remains available at its immutable revision. Its SHA-256 is `22009de4eb59d513ee4662d016e09a2c8fabec6fa8b86e0d814bd08689f386ab`. The native TOON below preserves the original values, types, key order and number tokens.

~~~toon
observed_date: 2026-10-21
source_mode: static; no target imports or test execution
recipes[4]:
  - repository: myon-bioinformatics/search_seq_including_spaces
    commit: 725a3602327b083e60263a1eabc83a82436b84c3
    options:
      include[3]: sequence_readers.py,structured_readers.py,protein/*.py
      patterns[2]: read_*,*validate*
      exclude_dirs[7]: .git,.venv,venv,node_modules,__pycache__,build,dist
    source_sha256:
      sequence_readers.py: 65c991dd6495bb0d38ca023fc1dbdcdbc7fb68eabe8aef19d077be49b0008027
      structured_readers.py: 05ffa411e8b9c58c5777874c6d82a320558af726567fda33f6be42769aad1bdd
      "protein/__init__.py": ad97e871d204e1f500eea419fd4178cfc014ccb13af8c507ca46df514d9a0276
      "protein/features.py": eb362422b5f056c46c3209fdab319e508be1783aad4c3f262ed36ba38f860bff
      "protein/parse.py": 2a7443134e31bd11d45eaa2de012a1d826547eb3cd9a26512efa068419f04db5
      "protein/provenance.py": 3733116f4e78acda71355a2d7b7ab9aec3ea371479e596a8b9bcf62e6070ef80
      "protein/residues.py": c8fbb47fa0efa6afeab9ed6cb36559e5a1d537d937ac2f5ca1b4586abf66de52
      "protein/roi.py": 1884119828c741afd9ceca64fbbd4d349faca3b7288428f6aececb0d40dc38db
      "protein/search_seq_including_spaces_render.py": 06e62ae29043dcef6c037fcf12cc0f9f7e55c1c183b6d01f91a65bb0f2feaedc
    files: 9
    symbol_count: 6
    symbols[6]{path,name,qualname,kind,line}:
      sequence_readers.py,read_sequences,read_sequences,function,88
      structured_readers.py,read_genbank,read_genbank,function,98
      structured_readers.py,read_json,read_json,function,41
      structured_readers.py,objects,read_json.objects,function,48
      structured_readers.py,objects,read_json.objects,function,66
      protein/parse.py,read_fasta,read_fasta,function,57
    errors: []
    skipped: []
    truncated: false
    cli_exit_code: 0
    cli_output_lines: 6
  - repository: myon-bioinformatics/Ironmate
    commit: 68898410f540ee25187f278e4a81e0b8fc0ef191
    options:
      include[1]: *.py
      patterns[3]: *transform*,*export*,*render*
      exclude_dirs[9]: .git,.venv,venv,node_modules,__pycache__,build,dist,tests,vendor
    source_sha256:
      browser_matrix.py: 83a80b409b0c90a86cce6cabd4ea40fd73f5740556a252481ddf06e6cb0fcd9e
      flow_export.py: c8910ce604969d24860b000279d48380d00583f63592da69bd9af62e59a3416a
      flow_workspace.py: f901f0b8330a5a7655310767693eea2a47ef31df2309006e21915c4668ab9e49
      grid_output.py: 1047e105caf439c2864edaa4c2f7b0dbc3d57c861802c59892c1d30899355a88
      grid_png.py: c6e82a90fe74f62e9d98c96e712f0b3df83976f38ca5145cd71e3127677b4bd0
      grid_preview.py: 163f5674e8b50f95ecbf5d099a5c67ab705e19516479941c62221468c41fe052
      grid_svg.py: 28717db7838a3d85a5a57dad0c805664fd4148b6e21261ccdfcbacaeb1ac9d99
      grid_tools.py: cbd80dd81bac0e20e34caafd5d2a5a37204ef388a75eacbdcc65b8e1994bc21c
      image_compare.py: 4488b79fc2f37b83e762bfe0ddecc44b0edee498f14af28643ca4d8245c85ab3
      image_digest.py: 07740dd6c1fc7e33f8261a0e41346673c853958fc4f5e0f880000cd32267c192
      image_studio.py: d2781d4a041479c021b674a4c56d4e7be89014ebb79632c835ab70ec83c829a4
      ironmate_image.py: 813d914db6d147e66b1a6666abf4b892a9d166c6e237c90a91d1dbbfe5b1fc2a
      mermaid_svg.py: b5224dd76519064a7321292ec195c3f72985308f251cfa18233fc55dfcf31239
      photo_grid.py: 356a36ae3ddf8222bbac9f320c9cd2f6f89deeb28ab370cdda585dba77f10322
      pixel_arcade_engine.py: 9bbb92a09281cff1e18967880257a2c6730e235ce6543cf77a85afa0880cabe4
      pixel_grid.py: ebbeac89cd1df36207e5e879e195317c842390f22eedc3ed2cd02c0fe82a8d86
      pptx_inspect.py: a85463f6c79b2f447844d06e413ae4e46edf1300a556d4ad8fa40b333bfdac60
      pptx_layout.py: 0c994fb4376f379ba5d2628cb432d31f2d78ecba680ce4592dd62fa8b14f58a5
      pptx_mapping.py: a565a5a4cbd4674732a474cf3361acffbb0f0c20489d3e3de64eb809b2a277d4
      pptx_ooxml.py: cb601adbe7b5d8f690e80f82540e0722796744ab3433c43d135a3de50b9baa67
      pptx_pipeline.py: 7cbc5730c650f55ba59fd837089cdf1d64a65348d5d7025c7cfcf29372b697ca
      pptx_preview.py: ee735ae0a65b18f9587baa5368eb50f8bf3453638b40f287aa9e7f61551f8e16
      pptx_render.py: 3840c6ef641ac68f0b115f85782ac1d7039e39b824499b58ad8fe5d8b37bf043
      pptx_replace.py: 30f843856db7358dcfa22d862a46db57ff2a521f067ade1aef61717d95938155
      pptx_spec.py: 998e7cefa51965636b1b824b356235ed0d6f3923e6b04627a1ec46e368262b3e
      pptx_xml.py: 0850aa4a34298d0bf57af37ad1dd881e745c41bcc492736441d0f5a256a0f080
      size_estimate.py: d109c2f53f318a0e22490fbce8b14abcc141d92579c1cd1a889d2bc08d9eb635
      studio_alignment.py: 04790461e68c2eb771e3fa7bf45b3512baf2b022ce41f4b8e8ffa386e1b5e96c
      studio_candidate_selection.py: e7ce717acb669a515785668f09645d3ad32dfdd7a4cb2304631381df730149b9
      studio_image_quality.py: f5a829651200ba58b6f6c0592047e0e2cd78c5fa04e286bfb01e493e33dcc71b
      studio_ingress.py: bd666931450bcd6cfc6729da3d2480ce0df56947e86d353ec58f3596323ef6bc
      studio_shape_metrics.py: 52ed5d1ba65266799d17000cc1829d0d75bab7b84715cbfd332df255fe63f315
      svg_raster.py: 79b257ef920fca155b073cd4ac49bfb7797e7b57216b376a35d6626c0cfccba3
      xlsx_csv.py: d4ecc5d4f232f2ca85b0fa8149592cc5ac3a7d737a3c8e444d2b6c378ead378d
      xlsx_ooxml.py: bb63882cf947d19b997f05833215066076a879e269e5b848ea2fc24037b70fda
      xlsx_render.py: 7f0af8f6ef8af196bd1035a9cfd2aee98d7049527019a9a98121e27f1ff20f06
      xlsx_spec.py: 7712d1a1492d19b24510e662e1781162609a882c192e60a8254219411a53f33a
      "pptx/__init__.py": b0304609385e5357a65ec6746476b84c6a99803fa1dd8029bc81e8ff3da51af2
      "pptx/presentation.py": 625667cb34e89d86024402d7febb4c72d80cd07d68a90bab07c37dd372871251
      "pptx/util.py": 34cff346b528f3b895a894e01b797f0b85fd6c5fe22ed9b6a7459aa0c8ba68d8
      "pptx/dml/__init__.py": cea326b28f30da9dd1780899183b1c5ef69b0ddfd32040a1909ca64391874b18
      "pptx/dml/color.py": d4962d50fe4239f7c6a44b5204ffc2ec9638877b2fb3baea553bf6c4c75756fa
      "pptx/enum/__init__.py": adc6dea8d163a56e62b27ec30dd5ee2a818e745a4b86fcf7d8baab246373be62
      "pptx/enum/dml.py": 2dc218b102b88d248133e857a87b32d41d81f4872d2d78b0f7e8758472a5bdb7
      "pptx/enum/shapes.py": ce3751b864f945c51f5f144ddc478669506b9bf7d31edd446a6682fb4c5c5eb5
      "pptx/enum/text.py": 520f122a0461c9a0f8066858be8d409b9a68c13425b0827013358dc3d4fe16d8
      "scripts/build_slide_shell.py": e555553c0842b63af25ee7ecf36577db79323dd565b05015cefc4defe3e951a1
      "scripts/cdn_pypdf_pages.py": 66d998e395b7ef6533d138751e1695ea290767ade4c7eec556e73a36cbe99084
      "scripts/fetch_module.py": 2770a46838187fb2a09e67bf58310db3f52bd7dc109d75ea5f10205ae12e2340
      "scripts/littlebit_jev_3way_survey.py": b39984a0fa3bcce7216adaabc1381997a22efe622726b61269b1892aadfde6c7
      "scripts/pages_catalog.py": e26c42cd0c25991b632012a3528fbc00ef162def0182eaeeef6c4109ea9d81e6
      "scripts/quality_experiment.py": c7614ceb46bab9e6f161a8a8e63e0fe157b7e1ddabc44cd12572e85dc4e189e2
      "scripts/quality_selection_experiment.py": 64e6fded791bcf3db33c0d28f37cf231386f42926ee3880e3579bcbef634fae8
      "scripts/survey_holdout.py": ce694f1e80deaf5b8b97600f5c8bc62d892e1644bd6a2857db4bb8fa92c91334
      "scripts/vendor_enrollment_audit.py": 658830abee6a8d8e1f870f1c10002e0b4b4ea01e8bf751e9df19d5a5367bcf86
    files: 55
    symbol_count: 11
    symbols[11]{path,name,qualname,kind,line}:
      flow_export.py,render_flow,render_flow,function,61
      flow_workspace.py,patch_and_render,patch_and_render,function,84
      flow_workspace.py,render_workspace,render_workspace,function,80
      image_studio.py,render_scene,render_scene,function,216
      mermaid_svg.py,render_mermaid,render_mermaid,function,14
      pixel_grid.py,render,render,function,284
      pptx_preview.py,render_preview_html,render_preview_html,function,9
      pptx_render.py,_renderer,_renderer,function,20
      pptx_render.py,render_bytes,render_bytes,function,68
      pptx_replace.py,transform,transform,function,23
      scripts/littlebit_jev_3way_survey.py,render_svg,render_svg,function,481
    errors: []
    skipped: []
    truncated: false
    cli_exit_code: 0
    cli_output_lines: 11
  - repository: myon-bioinformatics/browser-test-kit
    commit: 75d736d26f6752ff7bc1436ae414f6578e321f43
    options:
      include[1]: scripts/*.py
      patterns[3]: *probe*,*capture*,*validate*
      exclude_dirs[7]: .git,.venv,venv,node_modules,__pycache__,build,dist
    source_sha256:
      "scripts/app_comparison.py": cbff6693a54ea56174b060d85a9e13d469f9deb7432f06b7fbd160a49bdc0742
      "scripts/app_digest.py": 281d9ac8607babbbbf5f15ab0f7fea870a0f7fbe93920c4a93988a54434fad41
      "scripts/app_digest_comment.py": 7a5b9fbfa458716446fffa936b9d4837137233ec39320bf7d18e7c59bafdb39e
      "scripts/btk_events.py": d091638495799eb41c31dbe326530236096f3ea2976b7fb36867ad19785f7311
      "scripts/check_capture_evidence.py": b9192edeb72ee856de10127c56ce0dfbe24596708f0ec49d34eb4dcd0f6692d3
      "scripts/check_evidence.py": 60dc86b7f9053a7add2ca6fe9b8054265cd488160275d65a0e1c5850f4afcf22
      "scripts/check_png.py": 12d5c7c0189b53540649ea26d57aeca827588b9118050d10b100b185845a2ad6
      "scripts/evidence_board.py": 6d2c443aec99753e9e1efb698b2fab1ccebfcdc0848cf8972c365cef6b1e1f2c
      "scripts/gh_identity.py": fa560589b132893d2bab4859aee14b781e54aa170b53092d28ab3554abc550c1
      "scripts/gh_ops.py": 3f9be2015bdfa86daec100b9595db8b6f78511d83f1e8b3f48b8fed60e594dba
      "scripts/git_commit.py": 01046af6d78c1c7dbafe0b23d96f251cd6a6911bf3c351edd9d7a6cdcdc7536e
      "scripts/hit_probe.py": 4622c00481f40eb6ecc59ad247a78b4fc21ddd41f826bdd4935ed4f738b09c6e
      "scripts/html_builder.py": 8aedfbc64ba35691aa4ed3bc6cfd11116b9e684f32ae99b75d4328c6abc22046
      "scripts/image_diff.py": 7f07e413df52578571643e720d8ee356118b521b2dccd9b8d3c188103e6fd15a
      "scripts/interaction.py": 875c57386704ba0124999a233d2ddc7f771f30f592631fe40aa4d74353618484
      "scripts/jsonl_digest.py": b02c4880336c3fce5427b818bfe19175c13f0acb8bf1204c6208ac85bb20f730
      "scripts/mirror_check.py": 0d221194e58dbbef1bd456602195f5c898534caecd8c5dcf2f0720a857c33015
      "scripts/page_text.py": e87c106d76eb20077c9565bbdaa420daa2a803c6be2b0a48eb2c3fe2db1ee964
      "scripts/platform_adapter.py": 62a72bfc0898e9f2ae3037d5177672d6191f78046880e29b47c096a8789fe395
      "scripts/platform_probe.py": a8ad1eeb784dc22637c3f05d5d188d09c675f71335c294a264af42a3ba6284c3
      "scripts/probe_capture_rejections.py": 7551b2fcd58d12d0e8ea8304b6e8facd74e8169ca85aaf3a15d4b4cb6a4968ff
      "scripts/publish_check.py": 5066433baf033395fff2af3e74dce7cc2e0ffd021ce8b5e63e0482d14a8c886f
      "scripts/pw_install_plan.py": 49e46471b0036979b2f8c9c04c6877444ca8f7b8fd707cc04f3a64044799a2e8
      "scripts/py_matrix.py": 3741ccec48fe746f182d314b9b50c6191d0e7587cfa38fc5938a4d06a8e3e87c
      "scripts/pytest_brief.py": bf035fca0943e691fd11b51f32849e393b132bf56a944ee27cbeb244fcbbc9a3
      "scripts/pytest_btk_events.py": 873b07fbc6c3e836f6d05acf0cf461661c18cec9f5fbc5aeb15a1f877d7f8ab3
      "scripts/repo_overview.py": 8238d905807f7e1ea7014a388a7f9450f1a57b24094f78b42878bcd8ecae4032
      "scripts/route_trail.py": 0e722cf3701457161456c5725c1cc2cb7f68f6171524a276cabb876fd5e5fd76
      "scripts/terminal_browser.py": 0718b4687eb6c3f5e5975fc64d6e637a70699bd08802e0f6f277193999bd6b44
      "scripts/twin_parity.py": 436ceb8d4b739c2295b346dec523b03181db908456287ae5f5c7db8b6b8f9383
      "scripts/write_capture_evidence.py": 59905c0b6f8d9ad71ca0f1338beefa764a4bfc1f79a6893f2e5f705380fc740d
    files: 31
    symbol_count: 7
    symbols[7]{path,name,qualname,kind,line}:
      scripts/btk_events.py,validate,validate,function,53
      scripts/gh_identity.py,validate_repository_metadata_v1,validate_repository_metadata_v1,function,2931
      scripts/gh_ops.py,_validate_branch_name,_validate_branch_name,function,259
      scripts/gh_ops.py,_validate_branch_segment,_validate_branch_segment,function,244
      scripts/platform_adapter.py,validate_url,validate_url,function,84
      scripts/platform_probe.py,capture,_collect.capture,function,208
      scripts/route_trail.py,validate_steps,validate_steps,function,189
    errors: []
    skipped: []
    truncated: false
    cli_exit_code: 0
    cli_output_lines: 7
  - repository: myon-bioinformatics/myon-bioinformatics
    commit: 2192ff22acafdd09e80ac722df91ee937aaedd5e
    options:
      include[2]: vendor_sync.py,tools/*.py
      patterns[3]: validate*,verify*,collect*
      exclude_dirs[7]: .git,.venv,venv,node_modules,__pycache__,build,dist
    source_sha256:
      vendor_sync.py: df9312da9cf134b5616e8d2c8fc3cbf7329c3e8f57d1fa792baff9728fc6efcc
      "tools/__init__.py": 162fac70fc94ac6788bc3098c65bf5c80e7f7891016b939b558c6c8b3113b0e2
      "tools/minpy.py": 1acd095a6c3aea0449defc2673129834c61dc52fa8e93307fa3828c10ec98395
      "tools/parent_pin_check.py": 67c5266684e18240b1a40dd9a50439e6505f2422192c019b3233a125d4e1adf5
    files: 4
    symbol_count: 12
    symbols[12]{path,name,qualname,kind,line}:
      vendor_sync.py,collect_lock_pins,collect_lock_pins,function,2081
      vendor_sync.py,collect_workflow_pins,collect_workflow_pins,function,2122
      vendor_sync.py,validate,validate,function,151
      vendor_sync.py,validate_child_heads,validate_child_heads,function,1298
      vendor_sync.py,validate_minpy_bundle,validate_minpy_bundle,function,104
      vendor_sync.py,validate_parent_pr_ref,validate_parent_pr_ref,function,1317
      vendor_sync.py,verify_child_lock_against_parent,verify_child_lock_against_parent,function,895
      vendor_sync.py,verify_reference_identity,verify_reference_identity,function,1359
      vendor_sync.py,verify_repository_id_identity,verify_repository_id_identity,function,1346
      vendor_sync.py,verify_workflow_template_copy,verify_workflow_template_copy,function,863
      tools/parent_pin_check.py,collect_text_pins,collect_text_pins,function,360
      tools/parent_pin_check.py,collect_workflow_pins,collect_workflow_pins,function,328
    errors: []
    skipped: []
    truncated: false
    cli_exit_code: 0
    cli_output_lines: 12
non_python_trial:
  repository: myon-bioinformatics/browser-test-kit
  include[2]: *.yml,*.yaml
  include_hidden: true
  files[6]: .github/dependabot.yml,.github/workflows/actionlint.yml,.github/workflows/platform-apps.yml,.github/workflows/platform-matrix.yml,.github/workflows/playwright.yml,.github/workflows/python-support.yml
implementation_sha256: 8ea9fa6c9327fee6e50b88ed47f3f6d4cd420e454a67137caeec58fe0657ba27
validation:
  python: 3.12.14
  node: 24.19.0
  pytest_passed: 505
  coverage_percent: 99.06
  focused_cases: 30
  runner: pytest with scripts.xprobe_pytest; no duplicate unittest runner
~~~
