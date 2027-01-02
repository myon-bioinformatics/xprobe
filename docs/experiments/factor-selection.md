# Factor selection experiment — 2026-10-28

Issue: https://github.com/myon-bioinformatics/xprobe/issues/8

Baseline: main `45618dde1099202d202f31f9d0015abea89ca8fb`.
The unchanged seeded shuffle is compared with opt-in, stable-ID-tied greedy
maximum marginal pair coverage. Both enumerate the same 36 candidates, apply
the same exact eligibility filter, and fill the same budget. No dependencies,
low-rank approximation, binary decomposition or scale correction are added.

## Reproduce

```sh
python -S scripts/benchmark_factor_selection.py --output /tmp/factor-selection.json
uv run pytest -q tests/test_factor_generation.py

# Restore the historical receipt without re-running any measurement:
python -S scripts/benchmark_factor_selection.py --restore-receipt --output /tmp/archived-factor-selection.json
```

The native TOON receipt at the end of this document records all 90 method/budget/seed runs,
selected IDs, exclusions, pair counts/rates, raw timing samples, CPU samples,
Python/platform and producer revision. New runs use the v2 receipt with one
canonical `yourself.collect()` snapshot named `coordinator_environment`;
worker RSS remains separately observed in each worker. The snapshot describes
only the coordinator, not a separately verified worker environment. The
historical v1 receipt remains exactly reconstructable with its original number spellings and bytes. Five seeds: 0, 1, 7, 42, 99; nine budgets:
0, 1, 6, 10, 12, 18, 24, 30, 36. Each cell uses a fresh Python `-S` worker,
one warm-up and five samples of 25 complete report generations. Method order
alternates. Wall/CPU measurements exclude imports, coverage, consumer checks,
serialization and tracing. Timing samples are descriptive, not CI thresholds.

Memory is measured in a separate traced generation in each worker. Tracemalloc
peak means Python allocation peak for complete generation. RSS is the worker's
whole-process high-water mark, including imports and the traced generation;
it is not incremental selection memory. Linux reports KiB converted to bytes;
macOS reports bytes; unavailable resource metrics are null. These tiny presets
do not establish scaling to large products or production consumer workloads.

## Result

Pair coverage is exact against the 42 target pairs. Ranges span the five seeds.

| Budget | Seeded pairs | Greedy pairs | Seeded wall µs | Greedy wall µs |
| --- | --- | --- | --- | --- |
| 0 | 0/42 | 0/42 | 187.0 | 285.1 |
| 1 | 2/42 | 3/42 | 187.3 | 312.9 |
| 6 | 9–14/42 | 18/42 | 193.9 | 350.7 |
| 10 | 15–18/42 | 22/42 | 198.4 | 398.2 |
| 12 | 18–20/42 | 24/42 | 196.0 | 385.0 |
| 18 | 24–26/42 | 30/42 | 196.0 | 415.3 |
| 24 | 31–32/42 | 36/42 | 190.6 | 457.5 |
| 30 | 36–38/42 | 42/42 | 189.6 | 462.5 |
| 36 | 42/42 | 42/42 | 189.7 | 458.9 |

Wall values are medians of the per-worker medians across seeds. At budget 10:

| Method | CPU µs/call | Traced peak bytes | Whole-worker peak RSS bytes |
| --- | --- | --- | --- |
| seeded | 198.3 | 32806 | 14151680 |
| greedy | 398.1 | 32570 | 14151680 |

At seed 7/budget 10, coverage rises from 16/42 (38.1%) to 22/42 (52.4%).
Across the five measured seeds, greedy improves pair coverage at every measured
nonzero partial budget, reaching 42/42 at budget 30 rather than 36. On these
presets 30 is also necessary: each of empty, nul, unicode and long needs its own
case per number category (24 cases), and newline needs six more cases, which
also cover whitespace and ASCII. This argument is fixture-specific.

Greedy costs approximately twice the complete generation time at budget 10.
No memory saving is established: small traced-peak differences and process RSS
are not evidence of scalable savings. The heuristic scans remaining candidates
per selected case and stores pair masks; this has quadratic worst-case ranking
cost when selecting the full population. Production use stays opt-in.

## Consumer checks and fault detection

The actual `xprobe.search_text` API is exercised with text as input, literal `x`
as pattern and number as `max_matches`. An independent oracle rejects invalid
limits and counts literal occurrences per line, bounded by the limit. Every
selected case in all 90 runs agrees with this strict oracle. This is an in-repo
consumer check, not a sibling repository's historical regression replay. No
historical consumer bugs were demonstrated; that metric is null in the raw data.
External consumer regression detection remains unmeasured.

A separate controlled mutation passes positive limits as `max_matches + 1`.
At budget 10, seeded selection detects this fault for 2/5 seeds (42 and 99),
while greedy detects it for 0/5, despite higher pair coverage. At budget 30 both
detect it for 5/5 seeds. Only the long/positive fixture reveals this mutation;
stable-ID ties can delay that input. This counterexample has a regression test.
It is a synthetic fault, not a discovered or historical regression. The existing
API and its exact validation/results remain the oracle; ranking never decides
pass/fail. This limited mutation sample is not a general fault-detection rate.

## Decision and evidence contract

Add only `selection='greedy'` as an optional API strategy, retaining the seeded
default and CLI behavior. Do not claim it improves bug detection. The measured
pair-coverage gain warrants a small, optional exact heuristic, while low-rank
approximation still needs a separate implementation and experiment.

For seed 7/count 10, both methods enumerate 36, select 10, and exclude 26 via
`limit`. Exact eligibility exclusions are 0 and approximation exclusions are
separately 0. Greedy ranking is not reported as approximation pruning. The
required v1 report fields and accounting identities are unchanged; only greedy
adds descriptive selection metadata.

Regression tests protect seeded order, unchanged default reports, greedy ties
and prefixes, RNG isolation, exact counts/coverage, partial/all-covered/empty
inputs, consumer oracles and the coverage-vs-fault counterexample. An independent
comparison against the original main module matched all 50 default reports
(5 seeds × 10 budgets). Timing is never asserted as a test threshold.


## Local validation

Python 3.14.8 with the locked development environment and installed test-only
Node readers: 701 pytest tests passed (plus 13 subtests), 97.65% branch-inclusive
coverage (required minimum 90%), and 5 Node launcher tests passed. The stdlib-only isolated replay and changed
boundary-set accounting tests exercise both strategies. All required runtime
code remains in the single `xprobe.py` file. CI across other operating systems
and Python versions must still run on the PR.

## Historical receipt (native TOON)

```toon
schema: ironmate-typed-json/1
value:
  schema: xprobe.factor-selection-benchmark.v1
  producer_revision: 5d9b98e72a2ab4842920bca11ce70b2dedfa1327
  worktree_dirty: false
  python: "3.12.14 (main, Aug 25 2026, 14:00:49) [Clang 22.1.3 ]"
  platform: Linux-6.18.55-x86_64-with-glibc2.39
  repeats: 5
  batch: 25
  memory_notes: "tracemalloc: separate generation; RSS: whole worker high-water including imports and traced generation; not incremental selection RSS"
  rows[90]:
    - method: greedy
      budget: 0
      seed: 0
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 351526.52,338887.48,337340.32,316899.08,292530.32
      cpu_ns_per_call_samples[5]: 351328.8,338799.76,337247.84,316825.48,292443.24
      wall_ns_per_call_median: 337340.32
      cpu_ns_per_call_median: 337247.84
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 0
      seed: 0
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 187493.96,179760.64,180306.28,180176.08,194859.04
      cpu_ns_per_call_samples[5]: 187292.48,179701.6,180270.44,180133.84,194793.64
      wall_ns_per_call_median: 180306.28
      cpu_ns_per_call_median: 180270.44
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 0
      seed: 1
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 201799.12,200691.04,187089.32,207122.36,196233.52
      cpu_ns_per_call_samples[5]: 201640.6,200606.72,186988.04,207055.48,196180.52
      wall_ns_per_call_median: 200691.04
      cpu_ns_per_call_median: 200606.72
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 0
      seed: 1
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 347029.72,332542.28,292907.32,339188.72,303250.48
      cpu_ns_per_call_samples[5]: 346795.64,332454.32,292811.4,339117.84,303161.2
      wall_ns_per_call_median: 332542.28
      cpu_ns_per_call_median: 332454.32
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 0
      seed: 7
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 187002.8,180204.16,180879.96,195192.72,188218.24
      cpu_ns_per_call_samples[5]: 186825.4,180154.64,180833.28,195101.28,188153.8
      wall_ns_per_call_median: 187002.8
      cpu_ns_per_call_median: 186825.4
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 0
      seed: 7
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 270249.16,313089.72,283225.88,282735.16,283884.92
      cpu_ns_per_call_samples[5]: 270050.32,312982.2,283152.24,282671.12,283826.4
      wall_ns_per_call_median: 283225.88
      cpu_ns_per_call_median: 283152.24
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 0
      seed: 42
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 290309.36,280642.84,282301.68,285135.6,301624.08
      cpu_ns_per_call_samples[5]: 290132.6,280563.2,282230.48,285074.32,301556.8
      wall_ns_per_call_median: 285135.6
      cpu_ns_per_call_median: 285074.32
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 0
      seed: 42
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 218486.64,198079.48,194392.36,183985.04,189819.44
      cpu_ns_per_call_samples[5]: 217979.32,198012.04,194341.36,183935.92,189764.96
      wall_ns_per_call_median: 194392.36
      cpu_ns_per_call_median: 194341.36
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 0
      seed: 99
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 190462.4,180320.36,179655.32,178811.6,182743.52
      cpu_ns_per_call_samples[5]: 190234.48,180263.64,179614.28,178777.44,182669.6
      wall_ns_per_call_median: 180320.36
      cpu_ns_per_call_median: 180263.64
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 0
      seed: 99
      selected_ids: []
      candidate_total: 36
      selected_count: 0
      exclusions:
        already_covered: 0
        limit: 36
        approximation: 0
      covered_pairs: 0
      target_pairs: 42
      pair_coverage: 0
      wall_ns_per_call_samples[5]: 279219.44,285451.24,279932.88,271737.36,271432.48
      cpu_ns_per_call_samples[5]: 278816.2,285372.72,279865.36,271691.56,271380.72
      wall_ns_per_call_median: 279219.44
      cpu_ns_per_call_median: 278816.2
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 0
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 1
      seed: 0
      selected_ids[1]: factor-v1-newline-large
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 3
      target_pairs: 42
      pair_coverage: 0.07142857142857142
      wall_ns_per_call_samples[5]: 292163,280816.24,277223.6,304750.36,321915.44
      cpu_ns_per_call_samples[5]: 291990.56,280748.24,277163.32,304662.2,321848.56
      wall_ns_per_call_median: 292163
      cpu_ns_per_call_median: 291990.56
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 1
      seed: 0
      selected_ids[1]: factor-v1-empty-negative
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 2
      target_pairs: 42
      pair_coverage: 0.047619047619047616
      wall_ns_per_call_samples[5]: 187300.44,183348.48,184131.68,181949.56,182063.32
      cpu_ns_per_call_samples[5]: 186919.16,183286.92,184087.36,181907.28,182019.04
      wall_ns_per_call_median: 183348.48
      cpu_ns_per_call_median: 183286.92
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 1
      seed: 1
      selected_ids[1]: factor-v1-long-none
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 2
      target_pairs: 42
      pair_coverage: 0.047619047619047616
      wall_ns_per_call_samples[5]: 186255.68,184591.52,181871.44,179815.96,265278.48
      cpu_ns_per_call_samples[5]: 186056.28,184521.56,181825.56,179779.32,265084.56
      wall_ns_per_call_median: 184591.52
      cpu_ns_per_call_median: 184521.56
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 1
      seed: 1
      selected_ids[1]: factor-v1-newline-large
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 3
      target_pairs: 42
      pair_coverage: 0.07142857142857142
      wall_ns_per_call_samples[5]: 291692.28,315760.56,295723.12,369135.84,326412.6
      cpu_ns_per_call_samples[5]: 291255.08,315686.2,295640,368986.68,326283.96
      wall_ns_per_call_median: 315760.56
      cpu_ns_per_call_median: 315686.2
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 1
      seed: 7
      selected_ids[1]: factor-v1-long-zero
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 2
      target_pairs: 42
      pair_coverage: 0.047619047619047616
      wall_ns_per_call_samples[5]: 192233.48,224853.88,275595.16,239868.48,244023.2
      cpu_ns_per_call_samples[5]: 192023.12,224724.96,275498.44,239742.88,243905.04
      wall_ns_per_call_median: 239868.48
      cpu_ns_per_call_median: 239742.88
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 1
      seed: 7
      selected_ids[1]: factor-v1-newline-large
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 3
      target_pairs: 42
      pair_coverage: 0.07142857142857142
      wall_ns_per_call_samples[5]: 326705.08,363944.4,323591.52,291566.48,324418.76
      cpu_ns_per_call_samples[5]: 326457.04,363762.88,323473.36,291488.64,324329.84
      wall_ns_per_call_median: 324418.76
      cpu_ns_per_call_median: 324329.84
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 1
      seed: 42
      selected_ids[1]: factor-v1-newline-large
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 3
      target_pairs: 42
      pair_coverage: 0.07142857142857142
      wall_ns_per_call_samples[5]: 301269.88,405075.6,312912.68,314137.32,294948.72
      cpu_ns_per_call_samples[5]: 301022,404935.28,312815.96,314056.16,294864.84
      wall_ns_per_call_median: 312912.68
      cpu_ns_per_call_median: 312815.96
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 1
      seed: 42
      selected_ids[1]: factor-v1-space-large
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 2
      target_pairs: 42
      pair_coverage: 0.047619047619047616
      wall_ns_per_call_samples[5]: 186401.08,284322.32,211316.24,187292.04,183892.12
      cpu_ns_per_call_samples[5]: 186215.28,284202.2,211237.68,187241.2,183844.96
      wall_ns_per_call_median: 187292.04
      cpu_ns_per_call_median: 187241.2
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 1
      seed: 99
      selected_ids[1]: factor-v1-long-positive
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 2
      target_pairs: 42
      pair_coverage: 0.047619047619047616
      wall_ns_per_call_samples[5]: 196496.68,184964.52,199524.48,183482.28,192338.4
      cpu_ns_per_call_samples[5]: 196289.48,184902.12,199471,183434.76,192293.96
      wall_ns_per_call_median: 192338.4
      cpu_ns_per_call_median: 192293.96
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 1
      seed: 99
      selected_ids[1]: factor-v1-newline-large
      candidate_total: 36
      selected_count: 1
      exclusions:
        already_covered: 0
        limit: 35
        approximation: 0
      covered_pairs: 3
      target_pairs: 42
      pair_coverage: 0.07142857142857142
      wall_ns_per_call_samples[5]: 289810.64,276323.48,302077.92,300840.04,279174.16
      cpu_ns_per_call_samples[5]: 289512.48,276262.8,302012.68,300772.04,279114.2
      wall_ns_per_call_median: 289810.64
      cpu_ns_per_call_median: 289512.48
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 1
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 6
      seed: 0
      selected_ids[6]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 381389.52,315899.92,376065.08,359744.48,333616.24
      cpu_ns_per_call_samples[5]: 381142.32,315814.36,375972.24,359664.8,333530.76
      wall_ns_per_call_median: 359744.48
      cpu_ns_per_call_median: 359664.8
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 6
      seed: 0
      selected_ids[6]: factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-newline-positive,factor-v1-nul-large,factor-v1-nul-none,factor-v1-newline-wrong_type
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 14
      target_pairs: 42
      pair_coverage: 0.3333333333333333
      wall_ns_per_call_samples[5]: 244238.28,287675.8,283371.72,292664.52,284964.12
      cpu_ns_per_call_samples[5]: 243975.16,287576.8,283281.2,292563,284864.36
      wall_ns_per_call_median: 284964.12
      cpu_ns_per_call_median: 284864.36
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 6
      seed: 1
      selected_ids[6]: factor-v1-long-none,factor-v1-nul-none,factor-v1-empty-positive,factor-v1-long-negative,factor-v1-nul-zero,factor-v1-unicode-large
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 10
      target_pairs: 42
      pair_coverage: 0.23809523809523808
      wall_ns_per_call_samples[5]: 200410.6,189651.16,212201.6,192913.28,197386.44
      cpu_ns_per_call_samples[5]: 200249.36,189591.52,212127.84,192863.56,197333.84
      wall_ns_per_call_median: 197386.44
      cpu_ns_per_call_median: 197333.84
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14155776
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 6
      seed: 1
      selected_ids[6]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 321216.36,350670.76,353804.32,392529.92,339630.92
      cpu_ns_per_call_samples[5]: 321004.48,350589.32,353726,392435.12,339255.24
      wall_ns_per_call_median: 350670.76
      cpu_ns_per_call_median: 350589.32
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 6
      seed: 7
      selected_ids[6]: factor-v1-long-zero,factor-v1-unicode-negative,factor-v1-space-none,factor-v1-empty-wrong_type,factor-v1-unicode-wrong_type,factor-v1-unicode-large
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 9
      target_pairs: 42
      pair_coverage: 0.21428571428571427
      wall_ns_per_call_samples[5]: 195358.56,182173.88,188816.72,180180.88,178597.68
      cpu_ns_per_call_samples[5]: 195166.6,182116,188757.04,180146.64,178561.92
      wall_ns_per_call_median: 182173.88
      cpu_ns_per_call_median: 182116
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 6
      seed: 7
      selected_ids[6]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 343659.44,325014.88,316877,349297.12,344726.6
      cpu_ns_per_call_samples[5]: 343451.48,324949.56,316823.52,349181.6,344661.68
      wall_ns_per_call_median: 343659.44
      cpu_ns_per_call_median: 343451.48
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 6
      seed: 42
      selected_ids[6]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 373154.68,352284.8,350120.4,369982.68,332215.76
      cpu_ns_per_call_samples[5]: 372948.12,352190.48,350035.28,369889.6,332147.48
      wall_ns_per_call_median: 352284.8
      cpu_ns_per_call_median: 352190.48
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 6
      seed: 42
      selected_ids[6]: factor-v1-space-large,factor-v1-newline-negative,factor-v1-empty-wrong_type,factor-v1-unicode-large,factor-v1-long-positive,factor-v1-nul-zero
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 12
      target_pairs: 42
      pair_coverage: 0.2857142857142857
      wall_ns_per_call_samples[5]: 199258.84,194551.32,185274.96,186464.76,191937.44
      cpu_ns_per_call_samples[5]: 199071.6,194484.76,185222.6,186403.16,191871.28
      wall_ns_per_call_median: 191937.44
      cpu_ns_per_call_median: 191871.28
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 6
      seed: 99
      selected_ids[6]: factor-v1-long-positive,factor-v1-space-large,factor-v1-empty-negative,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-empty-zero
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 10
      target_pairs: 42
      pair_coverage: 0.23809523809523808
      wall_ns_per_call_samples[5]: 203750.44,185456.04,207203.28,193940.88,192470.24
      cpu_ns_per_call_samples[5]: 203552.68,185394.08,207130.36,193871.48,192399.28
      wall_ns_per_call_median: 193940.88
      cpu_ns_per_call_median: 193871.48
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 6
      seed: 99
      selected_ids[6]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero
      candidate_total: 36
      selected_count: 6
      exclusions:
        already_covered: 0
        limit: 30
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 361664.96,330429.84,352554,334105.84,321211.16
      cpu_ns_per_call_samples[5]: 352070.68,330344,351876.8,334026.28,321157.92
      wall_ns_per_call_median: 334105.84
      cpu_ns_per_call_median: 334026.28
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 6
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 10
      seed: 0
      selected_ids[10]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 22
      target_pairs: 42
      pair_coverage: 0.5238095238095238
      wall_ns_per_call_samples[5]: 374953.8,413341.68,427323.6,420864,404893.76
      cpu_ns_per_call_samples[5]: 374748.84,413265.28,427246.48,420787.44,404806.28
      wall_ns_per_call_median: 413341.68
      cpu_ns_per_call_median: 413265.28
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 10
      seed: 0
      selected_ids[10]: factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-newline-positive,factor-v1-nul-large,factor-v1-nul-none,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-long-negative,factor-v1-space-zero,factor-v1-empty-wrong_type
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 187977.84,194555.8,185407.6,181857.84,202577.04
      cpu_ns_per_call_samples[5]: 187800.88,194490.76,185358.84,181814.36,202522.32
      wall_ns_per_call_median: 187977.84
      cpu_ns_per_call_median: 187800.88
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 10
      seed: 1
      selected_ids[10]: factor-v1-long-none,factor-v1-nul-none,factor-v1-empty-positive,factor-v1-long-negative,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-nul-wrong_type,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-space-none
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 17
      target_pairs: 42
      pair_coverage: 0.40476190476190477
      wall_ns_per_call_samples[5]: 218454.64,209805.96,212099.8,181892.28,198045.08
      cpu_ns_per_call_samples[5]: 218276.96,209705,212011.24,181838,197969.16
      wall_ns_per_call_median: 209805.96
      cpu_ns_per_call_median: 209705
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 10
      seed: 1
      selected_ids[10]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 22
      target_pairs: 42
      pair_coverage: 0.5238095238095238
      wall_ns_per_call_samples[5]: 408865.36,404617.12,394390.68,398163.64,352484.68
      cpu_ns_per_call_samples[5]: 408662.04,404349.88,394307.52,398072.28,352431.24
      wall_ns_per_call_median: 398163.64
      cpu_ns_per_call_median: 398072.28
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 10
      seed: 7
      selected_ids[10]: factor-v1-long-zero,factor-v1-unicode-negative,factor-v1-space-none,factor-v1-empty-wrong_type,factor-v1-unicode-wrong_type,factor-v1-unicode-large,factor-v1-space-positive,factor-v1-nul-wrong_type,factor-v1-newline-positive,factor-v1-newline-negative
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 16
      target_pairs: 42
      pair_coverage: 0.38095238095238093
      wall_ns_per_call_samples[5]: 259184,205314.8,211124,244719.44,190550.52
      cpu_ns_per_call_samples[5]: 258931,205225.16,211045,244642.56,190498.48
      wall_ns_per_call_median: 211124
      cpu_ns_per_call_median: 211045
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 10
      seed: 7
      selected_ids[10]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 22
      target_pairs: 42
      pair_coverage: 0.5238095238095238
      wall_ns_per_call_samples[5]: 366965.76,351683.08,379454.2,389174.44,375871.96
      cpu_ns_per_call_samples[5]: 366736.12,351600,379390.12,389095.76,375802.76
      wall_ns_per_call_median: 375871.96
      cpu_ns_per_call_median: 375802.76
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 10
      seed: 42
      selected_ids[10]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 22
      target_pairs: 42
      pair_coverage: 0.5238095238095238
      wall_ns_per_call_samples[5]: 471275.88,420369.48,396599.24,410270.68,393639.72
      cpu_ns_per_call_samples[5]: 471026.4,420252.08,396499.16,410169.92,393536.52
      wall_ns_per_call_median: 410270.68
      cpu_ns_per_call_median: 410169.92
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 10
      seed: 42
      selected_ids[10]: factor-v1-space-large,factor-v1-newline-negative,factor-v1-empty-wrong_type,factor-v1-unicode-large,factor-v1-long-positive,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-unicode-zero,factor-v1-nul-none,factor-v1-unicode-positive
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 17
      target_pairs: 42
      pair_coverage: 0.40476190476190477
      wall_ns_per_call_samples[5]: 198621.12,206691.24,188557.52,180544.64,180941.24
      cpu_ns_per_call_samples[5]: 198421.84,206616.04,188510.28,180502.8,180903
      wall_ns_per_call_median: 188557.52
      cpu_ns_per_call_median: 188510.28
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 10
      seed: 99
      selected_ids[10]: factor-v1-long-positive,factor-v1-space-large,factor-v1-empty-negative,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-empty-zero,factor-v1-long-wrong_type,factor-v1-long-negative,factor-v1-nul-positive,factor-v1-empty-large
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 15
      target_pairs: 42
      pair_coverage: 0.35714285714285715
      wall_ns_per_call_samples[5]: 199329.36,208608.96,198365.52,196791.96,195961.08
      cpu_ns_per_call_samples[5]: 199111.24,208533.28,198307.68,196734.56,195893.68
      wall_ns_per_call_median: 198365.52
      cpu_ns_per_call_median: 198307.68
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 10
      seed: 99
      selected_ids[10]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive
      candidate_total: 36
      selected_count: 10
      exclusions:
        already_covered: 0
        limit: 26
        approximation: 0
      covered_pairs: 22
      target_pairs: 42
      pair_coverage: 0.5238095238095238
      wall_ns_per_call_samples[5]: 429671.16,380190.08,365418.24,345912.44,351623.8
      cpu_ns_per_call_samples[5]: 417577.28,380068.32,365356.88,345386.76,351559.96
      wall_ns_per_call_median: 365418.24
      cpu_ns_per_call_median: 365356.88
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 10
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 12
      seed: 0
      selected_ids[12]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 24
      target_pairs: 42
      pair_coverage: 0.5714285714285714
      wall_ns_per_call_samples[5]: 375685.32,359594.6,386731.96,372425.6,374045.24
      cpu_ns_per_call_samples[5]: 375479.52,359505.36,386661.76,372368.08,373972.44
      wall_ns_per_call_median: 374045.24
      cpu_ns_per_call_median: 373972.44
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 12
      seed: 0
      selected_ids[12]: factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-newline-positive,factor-v1-nul-large,factor-v1-nul-none,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-long-negative,factor-v1-space-zero,factor-v1-empty-wrong_type,factor-v1-space-none,factor-v1-newline-zero
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 20
      target_pairs: 42
      pair_coverage: 0.47619047619047616
      wall_ns_per_call_samples[5]: 201234.2,198474.48,205531.12,192928.96,194555.4
      cpu_ns_per_call_samples[5]: 201042.12,198408.64,205472.72,192870.4,194493.2
      wall_ns_per_call_median: 198474.48
      cpu_ns_per_call_median: 198408.64
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 12
      seed: 1
      selected_ids[12]: factor-v1-long-none,factor-v1-nul-none,factor-v1-empty-positive,factor-v1-long-negative,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-nul-wrong_type,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-nul-negative
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 193850.72,223311.12,191310.08,200135.36,193629.6
      cpu_ns_per_call_samples[5]: 193680,223218.32,191264.4,200083.88,193568.64
      wall_ns_per_call_median: 193850.72
      cpu_ns_per_call_median: 193680
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14151680
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 12
      seed: 1
      selected_ids[12]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 24
      target_pairs: 42
      pair_coverage: 0.5714285714285714
      wall_ns_per_call_samples[5]: 405450.16,393845.92,414598.36,390280.52,432412.44
      cpu_ns_per_call_samples[5]: 405245.4,393521.92,414514.76,390189.8,432326
      wall_ns_per_call_median: 405450.16
      cpu_ns_per_call_median: 405245.4
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14147584
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 12
      seed: 7
      selected_ids[12]: factor-v1-long-zero,factor-v1-unicode-negative,factor-v1-space-none,factor-v1-empty-wrong_type,factor-v1-unicode-wrong_type,factor-v1-unicode-large,factor-v1-space-positive,factor-v1-nul-wrong_type,factor-v1-newline-positive,factor-v1-newline-negative,factor-v1-unicode-none,factor-v1-nul-none
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 208743.56,232253.4,194380.28,210078.76,187948.64
      cpu_ns_per_call_samples[5]: 208545.68,232175.6,194312.52,209481.84,187842.12
      wall_ns_per_call_median: 208743.56
      cpu_ns_per_call_median: 208545.68
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 12
      seed: 7
      selected_ids[12]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 24
      target_pairs: 42
      pair_coverage: 0.5714285714285714
      wall_ns_per_call_samples[5]: 422440.16,388538.68,379752.64,415931.96,381034.6
      cpu_ns_per_call_samples[5]: 422230.6,388452,379674.16,415850.36,380966.48
      wall_ns_per_call_median: 388538.68
      cpu_ns_per_call_median: 388452
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 12
      seed: 42
      selected_ids[12]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 24
      target_pairs: 42
      pair_coverage: 0.5714285714285714
      wall_ns_per_call_samples[5]: 379820.76,379562.32,362445.36,351298.16,367054.24
      cpu_ns_per_call_samples[5]: 379576.8,379478.28,362376.4,351236.68,366988.88
      wall_ns_per_call_median: 367054.24
      cpu_ns_per_call_median: 366988.88
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 12
      seed: 42
      selected_ids[12]: factor-v1-space-large,factor-v1-newline-negative,factor-v1-empty-wrong_type,factor-v1-unicode-large,factor-v1-long-positive,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-unicode-zero,factor-v1-nul-none,factor-v1-unicode-positive,factor-v1-long-zero,factor-v1-space-none
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 19
      target_pairs: 42
      pair_coverage: 0.4523809523809524
      wall_ns_per_call_samples[5]: 202483.76,204959.88,196016.4,186525.68,185017.4
      cpu_ns_per_call_samples[5]: 202306.4,204874.24,195950.16,186478.88,184970.24
      wall_ns_per_call_median: 196016.4
      cpu_ns_per_call_median: 195950.16
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 12
      seed: 99
      selected_ids[12]: factor-v1-long-positive,factor-v1-space-large,factor-v1-empty-negative,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-empty-zero,factor-v1-long-wrong_type,factor-v1-long-negative,factor-v1-nul-positive,factor-v1-empty-large,factor-v1-space-none,factor-v1-nul-negative
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 18
      target_pairs: 42
      pair_coverage: 0.42857142857142855
      wall_ns_per_call_samples[5]: 206763.76,194589.44,186195.56,179329.6,186274.12
      cpu_ns_per_call_samples[5]: 206546.72,194511.64,186137.96,179291,186225.32
      wall_ns_per_call_median: 186274.12
      cpu_ns_per_call_median: 186225.32
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 12
      seed: 99
      selected_ids[12]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero
      candidate_total: 36
      selected_count: 12
      exclusions:
        already_covered: 0
        limit: 24
        approximation: 0
      covered_pairs: 24
      target_pairs: 42
      pair_coverage: 0.5714285714285714
      wall_ns_per_call_samples[5]: 384992.92,383983.44,380098.72,391739.12,419803.88
      cpu_ns_per_call_samples[5]: 384803,383902.04,380024.68,390570.36,408581.92
      wall_ns_per_call_median: 384992.92
      cpu_ns_per_call_median: 384803
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 12
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 18
      seed: 0
      selected_ids[18]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 30
      target_pairs: 42
      pair_coverage: 0.7142857142857143
      wall_ns_per_call_samples[5]: 429101.88,415903.12,411251.28,393855.56,411195.64
      cpu_ns_per_call_samples[5]: 428893.76,415797.48,411178.6,393807.56,411094.48
      wall_ns_per_call_median: 411251.28
      cpu_ns_per_call_median: 411178.6
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 18
      seed: 0
      selected_ids[18]: factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-newline-positive,factor-v1-nul-large,factor-v1-nul-none,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-long-negative,factor-v1-space-zero,factor-v1-empty-wrong_type,factor-v1-space-none,factor-v1-newline-zero,factor-v1-long-wrong_type,factor-v1-empty-zero,factor-v1-unicode-none,factor-v1-nul-wrong_type,factor-v1-space-positive,factor-v1-empty-large
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 25
      target_pairs: 42
      pair_coverage: 0.5952380952380952
      wall_ns_per_call_samples[5]: 211677.56,184302.68,180281.44,200249.56,197331.96
      cpu_ns_per_call_samples[5]: 211495.68,184247.96,180247.24,200169.24,197232.48
      wall_ns_per_call_median: 197331.96
      cpu_ns_per_call_median: 197232.48
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: seeded
      budget: 18
      seed: 1
      selected_ids[18]: factor-v1-long-none,factor-v1-nul-none,factor-v1-empty-positive,factor-v1-long-negative,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-nul-wrong_type,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-nul-negative,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-space-large,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-unicode-wrong_type
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 24
      target_pairs: 42
      pair_coverage: 0.5714285714285714
      wall_ns_per_call_samples[5]: 188959.32,196465.88,182407.48,190197.2,189114.72
      cpu_ns_per_call_samples[5]: 188789.12,196400.44,182370.4,190144.32,189048.72
      wall_ns_per_call_median: 189114.72
      cpu_ns_per_call_median: 189048.72
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 18
      seed: 1
      selected_ids[18]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 30
      target_pairs: 42
      pair_coverage: 0.7142857142857143
      wall_ns_per_call_samples[5]: 430390.56,594396.72,429354.6,444175.8,409452.6
      cpu_ns_per_call_samples[5]: 430191.64,594272.44,428978.24,444098.32,409384.72
      wall_ns_per_call_median: 430390.56
      cpu_ns_per_call_median: 430191.64
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 18
      seed: 7
      selected_ids[18]: factor-v1-long-zero,factor-v1-unicode-negative,factor-v1-space-none,factor-v1-empty-wrong_type,factor-v1-unicode-wrong_type,factor-v1-unicode-large,factor-v1-space-positive,factor-v1-nul-wrong_type,factor-v1-newline-positive,factor-v1-newline-negative,factor-v1-unicode-none,factor-v1-nul-none,factor-v1-long-none,factor-v1-newline-large,factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-space-zero
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 26
      target_pairs: 42
      pair_coverage: 0.6190476190476191
      wall_ns_per_call_samples[5]: 208242.44,220204.88,239648.96,255798.12,251759.24
      cpu_ns_per_call_samples[5]: 208063.76,220108.88,239590.28,255733.88,251684.64
      wall_ns_per_call_median: 239648.96
      cpu_ns_per_call_median: 239590.28
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 18
      seed: 7
      selected_ids[18]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 30
      target_pairs: 42
      pair_coverage: 0.7142857142857143
      wall_ns_per_call_samples[5]: 415327.84,411469.64,412302.52,425710.72,407990.8
      cpu_ns_per_call_samples[5]: 415124.48,411394.52,412232.56,425606.84,407902.52
      wall_ns_per_call_median: 412302.52
      cpu_ns_per_call_median: 412232.56
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 18
      seed: 42
      selected_ids[18]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 30
      target_pairs: 42
      pair_coverage: 0.7142857142857143
      wall_ns_per_call_samples[5]: 421720.36,424655.52,407177.6,395904.6,418756.64
      cpu_ns_per_call_samples[5]: 421537.6,424573.32,407102.56,395829.36,418633.68
      wall_ns_per_call_median: 418756.64
      cpu_ns_per_call_median: 418633.68
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 18
      seed: 42
      selected_ids[18]: factor-v1-space-large,factor-v1-newline-negative,factor-v1-empty-wrong_type,factor-v1-unicode-large,factor-v1-long-positive,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-unicode-zero,factor-v1-nul-none,factor-v1-unicode-positive,factor-v1-long-zero,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-unicode-none,factor-v1-space-positive,factor-v1-nul-positive,factor-v1-newline-none,factor-v1-long-wrong_type
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 25
      target_pairs: 42
      pair_coverage: 0.5952380952380952
      wall_ns_per_call_samples[5]: 193906.36,218461.4,184689.72,181637.52,194336.68
      cpu_ns_per_call_samples[5]: 193710.04,218361.08,184631.76,181596.84,194280.48
      wall_ns_per_call_median: 193906.36
      cpu_ns_per_call_median: 193710.04
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 18
      seed: 99
      selected_ids[18]: factor-v1-long-positive,factor-v1-space-large,factor-v1-empty-negative,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-empty-zero,factor-v1-long-wrong_type,factor-v1-long-negative,factor-v1-nul-positive,factor-v1-empty-large,factor-v1-space-none,factor-v1-nul-negative,factor-v1-empty-wrong_type,factor-v1-long-zero,factor-v1-unicode-none,factor-v1-nul-none,factor-v1-newline-zero,factor-v1-space-negative
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 25
      target_pairs: 42
      pair_coverage: 0.5952380952380952
      wall_ns_per_call_samples[5]: 210177.72,203420.72,187206.32,196048.04,184841.92
      cpu_ns_per_call_samples[5]: 210047.92,203343.96,187153.48,195985.84,184772.36
      wall_ns_per_call_median: 196048.04
      cpu_ns_per_call_median: 195985.84
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 18
      seed: 99
      selected_ids[18]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero
      candidate_total: 36
      selected_count: 18
      exclusions:
        already_covered: 0
        limit: 18
        approximation: 0
      covered_pairs: 30
      target_pairs: 42
      pair_coverage: 0.7142857142857143
      wall_ns_per_call_samples[5]: 399595.76,392341.2,422303.16,463210.12,415299.84
      cpu_ns_per_call_samples[5]: 398531,392261.64,422241.84,463150.68,415208.6
      wall_ns_per_call_median: 415299.84
      cpu_ns_per_call_median: 415208.6
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 18
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 24
      seed: 0
      selected_ids[24]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 36
      target_pairs: 42
      pair_coverage: 0.8571428571428571
      wall_ns_per_call_samples[5]: 433145.52,420282.96,437534.16,417304.08,429252.48
      cpu_ns_per_call_samples[5]: 432956.96,420212.04,437465.28,417229.2,429156.92
      wall_ns_per_call_median: 429252.48
      cpu_ns_per_call_median: 429156.92
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 24
      seed: 0
      selected_ids[24]: factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-newline-positive,factor-v1-nul-large,factor-v1-nul-none,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-long-negative,factor-v1-space-zero,factor-v1-empty-wrong_type,factor-v1-space-none,factor-v1-newline-zero,factor-v1-long-wrong_type,factor-v1-empty-zero,factor-v1-unicode-none,factor-v1-nul-wrong_type,factor-v1-space-positive,factor-v1-empty-large,factor-v1-nul-positive,factor-v1-unicode-large,factor-v1-empty-none,factor-v1-long-positive,factor-v1-space-negative,factor-v1-nul-negative
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 31
      target_pairs: 42
      pair_coverage: 0.7380952380952381
      wall_ns_per_call_samples[5]: 194958.4,193263.84,181242.88,188435.36,188703.32
      cpu_ns_per_call_samples[5]: 194752.4,193186.88,181209.84,188382.12,188632.08
      wall_ns_per_call_median: 188703.32
      cpu_ns_per_call_median: 188632.08
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 24
      seed: 1
      selected_ids[24]: factor-v1-long-none,factor-v1-nul-none,factor-v1-empty-positive,factor-v1-long-negative,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-nul-wrong_type,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-nul-negative,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-space-large,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-unicode-wrong_type,factor-v1-nul-large,factor-v1-newline-zero,factor-v1-unicode-positive,factor-v1-empty-negative,factor-v1-unicode-none,factor-v1-empty-large
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 31
      target_pairs: 42
      pair_coverage: 0.7380952380952381
      wall_ns_per_call_samples[5]: 191695.04,186296.92,187665.36,193862.32,184082.8
      cpu_ns_per_call_samples[5]: 191502.32,186205.64,187603.76,193812.96,184029.24
      wall_ns_per_call_median: 187665.36
      cpu_ns_per_call_median: 187603.76
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 24
      seed: 1
      selected_ids[24]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 36
      target_pairs: 42
      pair_coverage: 0.8571428571428571
      wall_ns_per_call_samples[5]: 472860.64,450778.52,478241.56,427180.16,463166.8
      cpu_ns_per_call_samples[5]: 472653.2,450678.56,439912.52,427090.24,463073.76
      wall_ns_per_call_median: 463166.8
      cpu_ns_per_call_median: 450678.56
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14282752
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 24
      seed: 7
      selected_ids[24]: factor-v1-long-zero,factor-v1-unicode-negative,factor-v1-space-none,factor-v1-empty-wrong_type,factor-v1-unicode-wrong_type,factor-v1-unicode-large,factor-v1-space-positive,factor-v1-nul-wrong_type,factor-v1-newline-positive,factor-v1-newline-negative,factor-v1-unicode-none,factor-v1-nul-none,factor-v1-long-none,factor-v1-newline-large,factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-space-zero,factor-v1-nul-large,factor-v1-long-wrong_type,factor-v1-newline-zero,factor-v1-empty-positive,factor-v1-long-large,factor-v1-space-negative
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 31
      target_pairs: 42
      pair_coverage: 0.7380952380952381
      wall_ns_per_call_samples[5]: 197512.6,183070.44,196716.24,192709,181722.84
      cpu_ns_per_call_samples[5]: 197341.04,182999.28,196654.44,192657.68,181678.16
      wall_ns_per_call_median: 192709
      cpu_ns_per_call_median: 192657.68
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: false
          detecting_ids: []
    - method: greedy
      budget: 24
      seed: 7
      selected_ids[24]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 36
      target_pairs: 42
      pair_coverage: 0.8571428571428571
      wall_ns_per_call_samples[5]: 504515.16,504495.92,431803.12,438086.6,473623.4
      cpu_ns_per_call_samples[5]: 504312.28,504150.84,431744.36,437998.48,473540.52
      wall_ns_per_call_median: 473623.4
      cpu_ns_per_call_median: 473540.52
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 24
      seed: 42
      selected_ids[24]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 36
      target_pairs: 42
      pair_coverage: 0.8571428571428571
      wall_ns_per_call_samples[5]: 454666.04,457896.04,465756.32,445429.28,457514.68
      cpu_ns_per_call_samples[5]: 454484.96,457783.88,465654.8,445323.76,457402.52
      wall_ns_per_call_median: 457514.68
      cpu_ns_per_call_median: 457402.52
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 24
      seed: 42
      selected_ids[24]: factor-v1-space-large,factor-v1-newline-negative,factor-v1-empty-wrong_type,factor-v1-unicode-large,factor-v1-long-positive,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-unicode-zero,factor-v1-nul-none,factor-v1-unicode-positive,factor-v1-long-zero,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-unicode-none,factor-v1-space-positive,factor-v1-nul-positive,factor-v1-newline-none,factor-v1-long-wrong_type,factor-v1-space-negative,factor-v1-unicode-negative,factor-v1-empty-negative,factor-v1-long-none,factor-v1-newline-zero,factor-v1-nul-negative
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 31
      target_pairs: 42
      pair_coverage: 0.7380952380952381
      wall_ns_per_call_samples[5]: 188321.16,191047.28,188250.68,190619.08,201189.8
      cpu_ns_per_call_samples[5]: 188114.92,190773.24,188209.04,190563.36,201119.48
      wall_ns_per_call_median: 190619.08
      cpu_ns_per_call_median: 190563.36
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14270464
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 24
      seed: 99
      selected_ids[24]: factor-v1-long-positive,factor-v1-space-large,factor-v1-empty-negative,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-empty-zero,factor-v1-long-wrong_type,factor-v1-long-negative,factor-v1-nul-positive,factor-v1-empty-large,factor-v1-space-none,factor-v1-nul-negative,factor-v1-empty-wrong_type,factor-v1-long-zero,factor-v1-unicode-none,factor-v1-nul-none,factor-v1-newline-zero,factor-v1-space-negative,factor-v1-newline-large,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-newline-wrong_type,factor-v1-nul-large,factor-v1-newline-none
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 32
      target_pairs: 42
      pair_coverage: 0.7619047619047619
      wall_ns_per_call_samples[5]: 207313.84,192212.24,191474.32,192366.48,220464.44
      cpu_ns_per_call_samples[5]: 207111.16,192130.88,191424.2,192309.96,220384.12
      wall_ns_per_call_median: 192366.48
      cpu_ns_per_call_median: 192309.96
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 24
      seed: 99
      selected_ids[24]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero
      candidate_total: 36
      selected_count: 24
      exclusions:
        already_covered: 0
        limit: 12
        approximation: 0
      covered_pairs: 36
      target_pairs: 42
      pair_coverage: 0.8571428571428571
      wall_ns_per_call_samples[5]: 426187.08,419021.44,415238.2,438247.64,416183.2
      cpu_ns_per_call_samples[5]: 425742.28,418947.76,415184.16,438192.76,416124.76
      wall_ns_per_call_median: 419021.44
      cpu_ns_per_call_median: 418947.76
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 24
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 30
      seed: 0
      selected_ids[30]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 512840.92,539973,498727.28,510378,453227.44
      cpu_ns_per_call_samples[5]: 512596.2,539850.72,498630.24,510266.32,453132.2
      wall_ns_per_call_median: 510378
      cpu_ns_per_call_median: 510266.32
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 30
      seed: 0
      selected_ids[30]: factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-newline-positive,factor-v1-nul-large,factor-v1-nul-none,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-long-negative,factor-v1-space-zero,factor-v1-empty-wrong_type,factor-v1-space-none,factor-v1-newline-zero,factor-v1-long-wrong_type,factor-v1-empty-zero,factor-v1-unicode-none,factor-v1-nul-wrong_type,factor-v1-space-positive,factor-v1-empty-large,factor-v1-nul-positive,factor-v1-unicode-large,factor-v1-empty-none,factor-v1-long-positive,factor-v1-space-negative,factor-v1-nul-negative,factor-v1-space-wrong_type,factor-v1-newline-large,factor-v1-space-large,factor-v1-long-none,factor-v1-unicode-zero,factor-v1-unicode-wrong_type
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 36
      target_pairs: 42
      pair_coverage: 0.8571428571428571
      wall_ns_per_call_samples[5]: 190534.52,199186.36,203613.04,213578.84,243166.68
      cpu_ns_per_call_samples[5]: 190368.24,199120.08,203539.48,213529.48,243097.84
      wall_ns_per_call_median: 203613.04
      cpu_ns_per_call_median: 203539.48
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 30
      seed: 1
      selected_ids[30]: factor-v1-long-none,factor-v1-nul-none,factor-v1-empty-positive,factor-v1-long-negative,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-nul-wrong_type,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-nul-negative,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-space-large,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-unicode-wrong_type,factor-v1-nul-large,factor-v1-newline-zero,factor-v1-unicode-positive,factor-v1-empty-negative,factor-v1-unicode-none,factor-v1-empty-large,factor-v1-space-negative,factor-v1-unicode-zero,factor-v1-newline-negative,factor-v1-nul-positive,factor-v1-newline-large,factor-v1-newline-positive
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 38
      target_pairs: 42
      pair_coverage: 0.9047619047619048
      wall_ns_per_call_samples[5]: 193146.04,191207.12,342187.2,194377.48,186254.84
      cpu_ns_per_call_samples[5]: 192961.32,191142.6,341858.32,194323.36,186199.24
      wall_ns_per_call_median: 193146.04
      cpu_ns_per_call_median: 192961.32
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 30
      seed: 1
      selected_ids[30]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 462523.44,473306.92,442744.4,489327.04,452570.84
      cpu_ns_per_call_samples[5]: 462323.84,473236.88,442678.64,489245.48,452440.36
      wall_ns_per_call_median: 462523.44
      cpu_ns_per_call_median: 462323.84
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 30
      seed: 7
      selected_ids[30]: factor-v1-long-zero,factor-v1-unicode-negative,factor-v1-space-none,factor-v1-empty-wrong_type,factor-v1-unicode-wrong_type,factor-v1-unicode-large,factor-v1-space-positive,factor-v1-nul-wrong_type,factor-v1-newline-positive,factor-v1-newline-negative,factor-v1-unicode-none,factor-v1-nul-none,factor-v1-long-none,factor-v1-newline-large,factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-space-zero,factor-v1-nul-large,factor-v1-long-wrong_type,factor-v1-newline-zero,factor-v1-empty-positive,factor-v1-long-large,factor-v1-space-negative,factor-v1-newline-none,factor-v1-empty-zero,factor-v1-nul-negative,factor-v1-space-wrong_type,factor-v1-long-positive,factor-v1-newline-wrong_type
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 37
      target_pairs: 42
      pair_coverage: 0.8809523809523809
      wall_ns_per_call_samples[5]: 215942.04,194141.96,185470.88,185344.72,181514.12
      cpu_ns_per_call_samples[5]: 215711.16,194060.16,185410.92,185291.52,181450.6
      wall_ns_per_call_median: 185470.88
      cpu_ns_per_call_median: 185410.92
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 30
      seed: 7
      selected_ids[30]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 454057.48,488107.6,590931.48,478024,487932.16
      cpu_ns_per_call_samples[5]: 453853.64,486894.76,590822.92,477868.96,487825.36
      wall_ns_per_call_median: 487932.16
      cpu_ns_per_call_median: 486894.76
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 30
      seed: 42
      selected_ids[30]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 432398.04,429062.2,431535.88,425885.04,427359.6
      cpu_ns_per_call_samples[5]: 432230.72,429004.28,431475.96,425839.2,427281.32
      wall_ns_per_call_median: 429062.2
      cpu_ns_per_call_median: 429004.28
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 30
      seed: 42
      selected_ids[30]: factor-v1-space-large,factor-v1-newline-negative,factor-v1-empty-wrong_type,factor-v1-unicode-large,factor-v1-long-positive,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-unicode-zero,factor-v1-nul-none,factor-v1-unicode-positive,factor-v1-long-zero,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-unicode-none,factor-v1-space-positive,factor-v1-nul-positive,factor-v1-newline-none,factor-v1-long-wrong_type,factor-v1-space-negative,factor-v1-unicode-negative,factor-v1-empty-negative,factor-v1-long-none,factor-v1-newline-zero,factor-v1-nul-negative,factor-v1-empty-positive,factor-v1-long-large,factor-v1-unicode-wrong_type,factor-v1-nul-large,factor-v1-empty-large,factor-v1-nul-wrong_type
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 37
      target_pairs: 42
      pair_coverage: 0.8809523809523809
      wall_ns_per_call_samples[5]: 188095.24,195093.36,202325.48,185850.28,189553.08
      cpu_ns_per_call_samples[5]: 187883.76,195034,202274.76,185796.28,189484.16
      wall_ns_per_call_median: 189553.08
      cpu_ns_per_call_median: 189484.16
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 30
      seed: 99
      selected_ids[30]: factor-v1-long-positive,factor-v1-space-large,factor-v1-empty-negative,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-empty-zero,factor-v1-long-wrong_type,factor-v1-long-negative,factor-v1-nul-positive,factor-v1-empty-large,factor-v1-space-none,factor-v1-nul-negative,factor-v1-empty-wrong_type,factor-v1-long-zero,factor-v1-unicode-none,factor-v1-nul-none,factor-v1-newline-zero,factor-v1-space-negative,factor-v1-newline-large,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-newline-wrong_type,factor-v1-nul-large,factor-v1-newline-none,factor-v1-long-large,factor-v1-nul-wrong_type,factor-v1-space-positive,factor-v1-empty-positive,factor-v1-long-none,factor-v1-empty-none
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 38
      target_pairs: 42
      pair_coverage: 0.9047619047619048
      wall_ns_per_call_samples[5]: 188513.84,180909.96,181861.04,180627.2,181024.16
      cpu_ns_per_call_samples[5]: 188324.44,180857.72,181830.4,180594.12,180981.48
      wall_ns_per_call_median: 181024.16
      cpu_ns_per_call_median: 180981.48
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 30
      seed: 99
      selected_ids[30]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero
      candidate_total: 36
      selected_count: 30
      exclusions:
        already_covered: 0
        limit: 6
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 470184.64,464866.96,453312.4,442253.68,445901.2
      cpu_ns_per_call_samples[5]: 458979.68,464778.68,453236.72,442182.72,445770.44
      wall_ns_per_call_median: 453312.4
      cpu_ns_per_call_median: 453236.72
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 30
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 36
      seed: 0
      selected_ids[36]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero,factor-v1-space-large,factor-v1-space-negative,factor-v1-space-none,factor-v1-space-positive,factor-v1-space-wrong_type,factor-v1-space-zero
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 448651.32,455262.12,451806.88,452501.16,438286.08
      cpu_ns_per_call_samples[5]: 448431.16,455180.4,451737.72,452424.32,438211.16
      wall_ns_per_call_median: 451806.88
      cpu_ns_per_call_median: 451737.72
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 36
      seed: 0
      selected_ids[36]: factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-newline-positive,factor-v1-nul-large,factor-v1-nul-none,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-long-negative,factor-v1-space-zero,factor-v1-empty-wrong_type,factor-v1-space-none,factor-v1-newline-zero,factor-v1-long-wrong_type,factor-v1-empty-zero,factor-v1-unicode-none,factor-v1-nul-wrong_type,factor-v1-space-positive,factor-v1-empty-large,factor-v1-nul-positive,factor-v1-unicode-large,factor-v1-empty-none,factor-v1-long-positive,factor-v1-space-negative,factor-v1-nul-negative,factor-v1-space-wrong_type,factor-v1-newline-large,factor-v1-space-large,factor-v1-long-none,factor-v1-unicode-zero,factor-v1-unicode-wrong_type,factor-v1-newline-negative,factor-v1-long-zero,factor-v1-newline-none,factor-v1-empty-positive,factor-v1-unicode-positive,factor-v1-unicode-negative
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 190920.32,185948.4,185031,185741.28,179711
      cpu_ns_per_call_samples[5]: 190738,185891.6,184989.88,185689.32,179670.76
      wall_ns_per_call_median: 185741.28
      cpu_ns_per_call_median: 185689.32
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 36
      seed: 1
      selected_ids[36]: factor-v1-long-none,factor-v1-nul-none,factor-v1-empty-positive,factor-v1-long-negative,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-nul-wrong_type,factor-v1-newline-wrong_type,factor-v1-long-large,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-nul-negative,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-space-large,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-unicode-wrong_type,factor-v1-nul-large,factor-v1-newline-zero,factor-v1-unicode-positive,factor-v1-empty-negative,factor-v1-unicode-none,factor-v1-empty-large,factor-v1-space-negative,factor-v1-unicode-zero,factor-v1-newline-negative,factor-v1-nul-positive,factor-v1-newline-large,factor-v1-newline-positive,factor-v1-unicode-negative,factor-v1-long-zero,factor-v1-space-zero,factor-v1-newline-none,factor-v1-empty-none,factor-v1-space-positive
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 219949.64,204372.2,219706.52,210818.72,201428.12
      cpu_ns_per_call_samples[5]: 219721.92,204002.12,219630.56,210738.56,201363.84
      wall_ns_per_call_median: 210818.72
      cpu_ns_per_call_median: 210738.56
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 36
      seed: 1
      selected_ids[36]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero,factor-v1-space-large,factor-v1-space-negative,factor-v1-space-none,factor-v1-space-positive,factor-v1-space-wrong_type,factor-v1-space-zero
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 465728.24,550753.72,454022.2,485248.16,453455.36
      cpu_ns_per_call_samples[5]: 465560.24,482828.76,453936.96,485144.96,453348.08
      wall_ns_per_call_median: 465728.24
      cpu_ns_per_call_median: 465560.24
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 36
      seed: 7
      selected_ids[36]: factor-v1-long-zero,factor-v1-unicode-negative,factor-v1-space-none,factor-v1-empty-wrong_type,factor-v1-unicode-wrong_type,factor-v1-unicode-large,factor-v1-space-positive,factor-v1-nul-wrong_type,factor-v1-newline-positive,factor-v1-newline-negative,factor-v1-unicode-none,factor-v1-nul-none,factor-v1-long-none,factor-v1-newline-large,factor-v1-empty-negative,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-space-zero,factor-v1-nul-large,factor-v1-long-wrong_type,factor-v1-newline-zero,factor-v1-empty-positive,factor-v1-long-large,factor-v1-space-negative,factor-v1-newline-none,factor-v1-empty-zero,factor-v1-nul-negative,factor-v1-space-wrong_type,factor-v1-long-positive,factor-v1-newline-wrong_type,factor-v1-unicode-positive,factor-v1-empty-none,factor-v1-empty-large,factor-v1-unicode-zero,factor-v1-space-large,factor-v1-nul-positive
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 208787.24,187789.56,181716.8,182597.36,195930.28
      cpu_ns_per_call_samples[5]: 208612.56,187725.52,181668.92,182541.84,195858.84
      wall_ns_per_call_median: 187789.56
      cpu_ns_per_call_median: 187725.52
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 36
      seed: 7
      selected_ids[36]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero,factor-v1-space-large,factor-v1-space-negative,factor-v1-space-none,factor-v1-space-positive,factor-v1-space-wrong_type,factor-v1-space-zero
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 522124.16,489044.2,482081.36,533906.28,516528.88
      cpu_ns_per_call_samples[5]: 521735.76,488935,482002.32,533820.92,516449.92
      wall_ns_per_call_median: 516528.88
      cpu_ns_per_call_median: 516449.92
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 36
      seed: 42
      selected_ids[36]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero,factor-v1-space-large,factor-v1-space-negative,factor-v1-space-none,factor-v1-space-positive,factor-v1-space-wrong_type,factor-v1-space-zero
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 428830.68,436138.04,446110.32,432321.48,421537.24
      cpu_ns_per_call_samples[5]: 428650.56,436054.8,446017.6,432249.92,421477.52
      wall_ns_per_call_median: 432321.48
      cpu_ns_per_call_median: 432249.92
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14401536
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 36
      seed: 42
      selected_ids[36]: factor-v1-space-large,factor-v1-newline-negative,factor-v1-empty-wrong_type,factor-v1-unicode-large,factor-v1-long-positive,factor-v1-nul-zero,factor-v1-long-negative,factor-v1-unicode-zero,factor-v1-nul-none,factor-v1-unicode-positive,factor-v1-long-zero,factor-v1-space-none,factor-v1-space-wrong_type,factor-v1-unicode-none,factor-v1-space-positive,factor-v1-nul-positive,factor-v1-newline-none,factor-v1-long-wrong_type,factor-v1-space-negative,factor-v1-unicode-negative,factor-v1-empty-negative,factor-v1-long-none,factor-v1-newline-zero,factor-v1-nul-negative,factor-v1-empty-positive,factor-v1-long-large,factor-v1-unicode-wrong_type,factor-v1-nul-large,factor-v1-empty-large,factor-v1-nul-wrong_type,factor-v1-empty-none,factor-v1-newline-positive,factor-v1-newline-large,factor-v1-newline-wrong_type,factor-v1-empty-zero,factor-v1-space-zero
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 196840.4,192319.6,202539.4,196665,185234.92
      cpu_ns_per_call_samples[5]: 196649.2,192255.44,202478.68,196609.96,185184.56
      wall_ns_per_call_median: 196665
      cpu_ns_per_call_median: 196609.96
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14532608
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: seeded
      budget: 36
      seed: 99
      selected_ids[36]: factor-v1-long-positive,factor-v1-space-large,factor-v1-empty-negative,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-empty-zero,factor-v1-long-wrong_type,factor-v1-long-negative,factor-v1-nul-positive,factor-v1-empty-large,factor-v1-space-none,factor-v1-nul-negative,factor-v1-empty-wrong_type,factor-v1-long-zero,factor-v1-unicode-none,factor-v1-nul-none,factor-v1-newline-zero,factor-v1-space-negative,factor-v1-newline-large,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-newline-wrong_type,factor-v1-nul-large,factor-v1-newline-none,factor-v1-long-large,factor-v1-nul-wrong_type,factor-v1-space-positive,factor-v1-empty-positive,factor-v1-long-none,factor-v1-empty-none,factor-v1-space-zero,factor-v1-newline-positive,factor-v1-space-wrong_type,factor-v1-newline-negative,factor-v1-unicode-negative,factor-v1-unicode-zero
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 185728.48,189748.96,199730,193724.92,178417.04
      cpu_ns_per_call_samples[5]: 185551.52,189689.64,198822.84,193658.76,178360
      wall_ns_per_call_median: 189748.96
      cpu_ns_per_call_median: 189689.64
      tracemalloc_peak_bytes: 32806
      process_peak_rss_bytes: 14532608
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
    - method: greedy
      budget: 36
      seed: 99
      selected_ids[36]: factor-v1-newline-large,factor-v1-newline-negative,factor-v1-newline-none,factor-v1-newline-positive,factor-v1-newline-wrong_type,factor-v1-newline-zero,factor-v1-empty-large,factor-v1-empty-negative,factor-v1-empty-none,factor-v1-empty-positive,factor-v1-empty-wrong_type,factor-v1-empty-zero,factor-v1-long-large,factor-v1-long-negative,factor-v1-long-none,factor-v1-long-positive,factor-v1-long-wrong_type,factor-v1-long-zero,factor-v1-nul-large,factor-v1-nul-negative,factor-v1-nul-none,factor-v1-nul-positive,factor-v1-nul-wrong_type,factor-v1-nul-zero,factor-v1-unicode-large,factor-v1-unicode-negative,factor-v1-unicode-none,factor-v1-unicode-positive,factor-v1-unicode-wrong_type,factor-v1-unicode-zero,factor-v1-space-large,factor-v1-space-negative,factor-v1-space-none,factor-v1-space-positive,factor-v1-space-wrong_type,factor-v1-space-zero
      candidate_total: 36
      selected_count: 36
      exclusions:
        already_covered: 0
        limit: 0
        approximation: 0
      covered_pairs: 42
      target_pairs: 42
      pair_coverage: 1
      wall_ns_per_call_samples[5]: 486205.2,525697.52,458940.12,443761.56,442048.2
      cpu_ns_per_call_samples[5]: 485954.56,525607.52,458849.48,443689.72,441976
      wall_ns_per_call_median: 458940.12
      cpu_ns_per_call_median: 458849.48
      tracemalloc_peak_bytes: 32570
      process_peak_rss_bytes: 14532608
      consumer:
        target: "xprobe.search_text(literal x, max_matches=number)"
        checks: 36
        mismatches: []
        historical_regressions_detected: null
        injected_fault:
          mutation: positive max_matches passed as max_matches + 1
          detected: true
          detecting_ids[1]: factor-v1-long-positive
number_tokens[74]:
  - path[3]: rows,0,pair_coverage
    token: "0.0"
  - path[3]: rows,1,pair_coverage
    token: "0.0"
  - path[3]: rows,2,pair_coverage
    token: "0.0"
  - path[3]: rows,3,pair_coverage
    token: "0.0"
  - path[3]: rows,4,pair_coverage
    token: "0.0"
  - path[3]: rows,5,pair_coverage
    token: "0.0"
  - path[3]: rows,6,pair_coverage
    token: "0.0"
  - path[3]: rows,7,pair_coverage
    token: "0.0"
  - path[3]: rows,8,pair_coverage
    token: "0.0"
  - path[3]: rows,9,pair_coverage
    token: "0.0"
  - path[4]: rows,10,wall_ns_per_call_samples,0
    token: "292163.0"
  - path[3]: rows,10,wall_ns_per_call_median
    token: "292163.0"
  - path[4]: rows,13,cpu_ns_per_call_samples,2
    token: "295640.0"
  - path[4]: rows,16,cpu_ns_per_call_samples,0
    token: "301022.0"
  - path[4]: rows,18,cpu_ns_per_call_samples,2
    token: "199471.0"
  - path[4]: rows,21,cpu_ns_per_call_samples,3
    token: "292563.0"
  - path[4]: rows,23,cpu_ns_per_call_samples,2
    token: "353726.0"
  - path[4]: rows,24,cpu_ns_per_call_samples,1
    token: "182116.0"
  - path[3]: rows,24,cpu_ns_per_call_median
    token: "182116.0"
  - path[4]: rows,25,wall_ns_per_call_samples,2
    token: "316877.0"
  - path[4]: rows,29,wall_ns_per_call_samples,2
    token: "352554.0"
  - path[4]: rows,29,cpu_ns_per_call_samples,1
    token: "330344.0"
  - path[4]: rows,30,wall_ns_per_call_samples,3
    token: "420864.0"
  - path[4]: rows,32,cpu_ns_per_call_samples,1
    token: "209705.0"
  - path[4]: rows,32,cpu_ns_per_call_samples,3
    token: "181838.0"
  - path[3]: rows,32,cpu_ns_per_call_median
    token: "209705.0"
  - path[4]: rows,34,wall_ns_per_call_samples,0
    token: "259184.0"
  - path[4]: rows,34,wall_ns_per_call_samples,2
    token: "211124.0"
  - path[4]: rows,34,cpu_ns_per_call_samples,0
    token: "258931.0"
  - path[4]: rows,34,cpu_ns_per_call_samples,2
    token: "211045.0"
  - path[3]: rows,34,wall_ns_per_call_median
    token: "211124.0"
  - path[3]: rows,34,cpu_ns_per_call_median
    token: "211045.0"
  - path[4]: rows,35,cpu_ns_per_call_samples,1
    token: "351600.0"
  - path[4]: rows,37,cpu_ns_per_call_samples,4
    token: "180903.0"
  - path[4]: rows,42,cpu_ns_per_call_samples,0
    token: "193680.0"
  - path[3]: rows,42,cpu_ns_per_call_median
    token: "193680.0"
  - path[4]: rows,43,cpu_ns_per_call_samples,4
    token: "432326.0"
  - path[4]: rows,45,cpu_ns_per_call_samples,1
    token: "388452.0"
  - path[3]: rows,45,cpu_ns_per_call_median
    token: "388452.0"
  - path[4]: rows,48,cpu_ns_per_call_samples,3
    token: "179291.0"
  - path[4]: rows,49,cpu_ns_per_call_samples,0
    token: "384803.0"
  - path[3]: rows,49,cpu_ns_per_call_median
    token: "384803.0"
  - path[4]: rows,59,cpu_ns_per_call_samples,0
    token: "398531.0"
  - path[4]: rows,64,wall_ns_per_call_samples,3
    token: "192709.0"
  - path[3]: rows,64,wall_ns_per_call_median
    token: "192709.0"
  - path[3]: rows,70,pair_coverage
    token: "1.0"
  - path[4]: rows,70,wall_ns_per_call_samples,1
    token: "539973.0"
  - path[4]: rows,70,wall_ns_per_call_samples,3
    token: "510378.0"
  - path[3]: rows,70,wall_ns_per_call_median
    token: "510378.0"
  - path[3]: rows,73,pair_coverage
    token: "1.0"
  - path[3]: rows,75,pair_coverage
    token: "1.0"
  - path[4]: rows,75,wall_ns_per_call_samples,3
    token: "478024.0"
  - path[3]: rows,76,pair_coverage
    token: "1.0"
  - path[4]: rows,77,cpu_ns_per_call_samples,1
    token: "195034.0"
  - path[3]: rows,79,pair_coverage
    token: "1.0"
  - path[3]: rows,80,pair_coverage
    token: "1.0"
  - path[3]: rows,81,pair_coverage
    token: "1.0"
  - path[4]: rows,81,wall_ns_per_call_samples,2
    token: "185031.0"
  - path[4]: rows,81,wall_ns_per_call_samples,4
    token: "179711.0"
  - path[4]: rows,81,cpu_ns_per_call_samples,0
    token: "190738.0"
  - path[3]: rows,82,pair_coverage
    token: "1.0"
  - path[3]: rows,83,pair_coverage
    token: "1.0"
  - path[3]: rows,84,pair_coverage
    token: "1.0"
  - path[3]: rows,85,pair_coverage
    token: "1.0"
  - path[4]: rows,85,cpu_ns_per_call_samples,1
    token: "488935.0"
  - path[3]: rows,86,pair_coverage
    token: "1.0"
  - path[3]: rows,87,pair_coverage
    token: "1.0"
  - path[4]: rows,87,wall_ns_per_call_samples,3
    token: "196665.0"
  - path[3]: rows,87,wall_ns_per_call_median
    token: "196665.0"
  - path[3]: rows,88,pair_coverage
    token: "1.0"
  - path[4]: rows,88,wall_ns_per_call_samples,2
    token: "199730.0"
  - path[4]: rows,88,cpu_ns_per_call_samples,4
    token: "178360.0"
  - path[3]: rows,89,pair_coverage
    token: "1.0"
  - path[4]: rows,89,cpu_ns_per_call_samples,4
    token: "441976.0"
lexical_sha256: 5929f4f5ccaa7334fc885e06cd291f3016cc3abc9f74422fafdb544b3418b2d3
source_sha256: 1e53f6530c9c9556df08e6a5975ef8f05066eb44fdcd4ef7600dfc8223b4d013
```
