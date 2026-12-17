"""Fleet contracts through the parent's shared checks (vendor/fleet_check.py): locks, pins, Node entry,
the Python runtime floor and the benchmark guard."""
import json, os, re, sys, unittest
from pathlib import Path
from textwrap import dedent

import pytest, yaml


from scripts.xprobe_support import load_vendored


fleet = load_vendored("xprobe_fleet_check", "vendor/fleet_check.py")

ROOT = fleet.repo_root(__file__)
PARENT_WORKFLOW_PIN = "main"  # 🔁 own sources follow main (2026-11-28)
PARENT_CI_ACTIONS = {
    ("ci.yml", "classify-changes"): 1,
    ("ci.yml", "compare-python-results"): 2,
}
ACCEPTED = {
    "vendor/cli_args.py",
    "vendor/py_launch.cjs",
    "vendor/fleet_check.py",
    "AGENTS.md",  # 📜 the parent's canonical template
}  # 🔁 locked destinations; they follow main
TOOL, ENV_VAR = "xprobe.py", "XPROBE_PYTHON"
CASES = [{"id": "help", "args": ["--help"], "rc": 0}, {"id": "bogus", "args": ["--bogus"], "rc": 2}, {"id": "hidden-rules", "args": ["--hidden-rules"], "rc": 0}, {"id": "hidden-text", "args": ["--hidden-text", "--root", "LICENSE"], "rc": 0}, {"id": "strip-missing", "args": ["--strip-hidden", "no-such-file"], "rc": 2}]
needs_node = pytest.mark.skipif(fleet.node() is None, reason="Node 26+ not available (set NODE)")


def test_vendor_loading_delegates_to_locked_cli_args():
    from unittest.mock import patch

    provider = load_vendored("xprobe_cli_args", "vendor/cli_args.py")
    with patch.object(provider, "load_vendored", wraps=provider.load_vendored) as delegate:
        assert load_vendored("xprobe_fleet_check", "vendor/fleet_check.py") is fleet
        delegate.assert_called_with("xprobe_fleet_check", ROOT / "vendor/fleet_check.py")  # after the cli_args bootstrap itself


def test_vendor_lock_matches_checked_in_bytes_and_accepted_commits():
    fleet.check_lock(ROOT, sources={
        "vendor/cli_args.py": ("myon-bioinformatics/cli_args", "cli_args.py"),
        "vendor/xml_structure.py": ("myon-bioinformatics/Ironmate", "ironlib/xml_structure.py"),
        "vendor/ironmate-LICENSE": ("myon-bioinformatics/Ironmate", "LICENSE"),
        "vendor/myon-bioinformatics-LICENSE": (fleet.PARENT, "LICENSE"),
        "vendor/py_launch.cjs": (fleet.PARENT, "tools/py_launch.cjs"),
        "vendor/fleet_check.py": (fleet.PARENT, "tools/fleet_check.py"),
        "AGENTS.md": (fleet.PARENT, "templates/agents/xprobe.md"),
        "formal/lean-toolchain": (fleet.PARENT, "tests/fixtures/lean/lean-toolchain"),
    })


def test_parent_workflow_references_use_reviewed_rollout_commit():
    refs = fleet.parent_refs(ROOT, skip=(".vendor-sync-tools",))
    assert set(refs) == {PARENT_WORKFLOW_PIN}
    for (workflow, action), count in PARENT_CI_ACTIONS.items():
        text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
        assert text.count(f"uses: {fleet.PARENT}/.github/actions/{action}@{PARENT_WORKFLOW_PIN}\n") == count


def test_python_result_parity_has_one_automatic_entry():
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert text.count('candidate-versions: "3.12"') == 2
    assert "Compare generated corpus results" in text
    assert "Compare JUnit import results" in text


def test_every_release_action_is_pinned_by_full_sha_with_a_version_comment():
    assert ("actions/upload-artifact", "cf430e030ddbb5b0abf93d22962f4752f3646cd9", "v7.0.2") in fleet.check_actions(ROOT)


def test_no_per_tool_wrapper_and_readme_documents_the_direct_command():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"node vendor/py_launch.cjs --env-var {ENV_VAR} -- {TOOL}" in readme
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert pkg["engines"]["node"] == ">=26"


@needs_node
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_node_matches_python(case):
    via_node, via_python = fleet.node_parity(ROOT, TOOL, ENV_VAR, *case["args"])
    assert via_python[0] == case["rc"]
    assert via_node == via_python


@needs_node
def test_vendored_launcher_keeps_its_contract():
    fleet.launcher_contract(ROOT, ENV_VAR)


# The runtime floor is 3.12. Full test suites and the stdlib job use 3.15.
def _daily_routine_json(expression, *, matrix=False):
    # Check the exact schedule selector, not just the embedded JSON literals.
    condition = r"github\.event_name == 'schedule' && github\.event\.schedule == '49 21 \* \* \*'"
    choices = condition + r" && '([^']+)' \|\| '([^']+)'"
    if matrix:
        choices = r"fromJSON\(" + choices + r"\)"
    match = re.fullmatch(r"\$\{\{ " + choices + r" \}\}", expression)
    assert match is not None
    return tuple(map(json.loads, match.groups()))


def test_stdlib_runtime_and_os_test_matrix_use_python_315():
    assert fleet.python_floor(ROOT, job='test', workflow='ci.yml') == ('3.12', ['3.15'])
    assert ('python -S -m unittest discover -s tests -p test_xprobe.py -v'
            in fleet.workflow_job(ROOT, 'test', 'ci.yml'))
    workflow = yaml.load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert workflow["on"]["schedule"] == [{"cron": "49 21 * * *"}, {"cron": "49 0-20,22-23 * * *"}]
    jobs = workflow["jobs"]
    for name, axis, values in (("test", "python", ["3.15"]), ("node", "node", ["26", "latest"])):
        matrix = jobs[name]["strategy"]["matrix"]
        assert matrix[axis] == values
        assert _daily_routine_json(matrix["os"], matrix=True) == (
            ["ubuntu-latest", "windows-latest", "macos-latest"],
            ["ubuntu-latest", "windows-latest"],
        )
        assert jobs[name]["if"] == "github.event.schedule != '49 0-20,22-23 * * *'"


@pytest.mark.parametrize(("os_name", "run_all", "suites", "files", "coverage_gate"), [
    ("Linux", "false", '["config_discovery"]', [], True),
    ("macOS", "false", '["config_discovery","xprobe_cli"]',
     ["tests/test_config_discovery.py", "tests/test_xprobe_cli.py"], False),
    ("macOS", "true", "[]", [], True),
    ("Windows", "true", '["xprobe_cli"]', [], True),
    ("Windows", "false", '["xprobe_cli","removed"]', [], True),
    ("Windows", "false", "bad JSON", [], True),
])
def test_ci_preserves_full_coverage_and_selects_known_os_tests(os_name, run_all, suites, files, coverage_gate):
    runner = load_vendored("xprobe_ci_run_coverage_tests", "scripts/run_coverage_tests.py")
    arguments = runner.build_pytest_args(
        ROOT, runner_os=os_name, run_all=run_all, selected_suites=suites, repository="example/xprobe"
    )
    assert ("--cov-fail-under=90" in arguments) == coverage_gate
    assert [path for path in arguments if path.startswith("tests/")] == files
    assert "--junitxml=reports/junit.xml" in arguments
    test_job = fleet.workflow_job(ROOT, "test")
    assert "python -S scripts/run_coverage_tests.py" in test_job
    assert "uv sync" not in test_job
    assert "--output reports/failures.json" in test_job
    assert "enforce-rfp: true" in fleet.workflow_job(ROOT, "actionlint")


@pytest.mark.parametrize("exit_code", [0, 7])
def test_coverage_runner_requires_checked_exit(monkeypatch, exit_code):
    import subprocess

    runner = load_vendored("xprobe_ci_run_coverage_tests", "scripts/run_coverage_tests.py")
    monkeypatch.setattr(runner, "build_pytest_args",
                        lambda *args, **kwargs: [sys.executable, "-c", f"raise SystemExit({exit_code})"])
    if exit_code:
        with pytest.raises(subprocess.CalledProcessError) as exc:
            runner.main([])
        assert exc.value.returncode == exit_code
    else:
        assert runner.main([]) == 0


def test_coverage_runner_rejects_unobserved_exit(monkeypatch):
    import subprocess

    runner = load_vendored("xprobe_ci_run_coverage_tests", "scripts/run_coverage_tests.py")
    provider = load_vendored("xprobe_cli_args", "vendor/cli_args.py")
    monkeypatch.setattr(runner, "build_pytest_args", lambda *args, **kwargs: [sys.executable, "-V"])
    incomplete = provider.CommandResult((sys.executable, "-V"), None, "", "", False)
    monkeypatch.setattr(provider, "_run_command_with_bytes", lambda *args, **kwargs: (incomplete, b"", b""))
    with pytest.raises(subprocess.SubprocessError, match="no observed exit status"):
        runner.main([])


def test_junit_cli_output_writes_atomically_only_on_complete_import(tmp_path):
    import xprobe

    junit_xml = tmp_path / "sample.xml"
    junit_xml.write_text(
        '<testsuite name="s" tests="2" failures="2">'
        '<testcase classname="c" name="a"><failure message="m1">t1</failure></testcase>'
        '<testcase classname="c" name="b"><failure message="m2">t2</failure></testcase>'
        '</testsuite>\n',
        encoding="utf-8",
    )
    out = tmp_path / "nested/failures.json"
    assert xprobe.main(["--junit", str(junit_xml), "--repository", "o/r", "--report-id", "r1", "--output", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["truncated"] is False and len(payload["cases"]) == 2

    truncated_out = tmp_path / "nested/truncated.json"
    assert xprobe.main([
        "--junit", str(junit_xml), "--max-matches", "1", "--output", str(truncated_out)
    ]) == 3
    assert not truncated_out.exists()

    bad_dir = tmp_path / "as_dir"
    bad_dir.mkdir()
    assert xprobe.main(["--junit", str(junit_xml), "--output", str(bad_dir)]) == 2

    with pytest.raises(SystemExit) as exc:
        xprobe.main(["--output", str(out)])
    assert exc.value.code == 2


class BenchmarkParityTests(unittest.TestCase):
    """Benchmark ID checks must run even with Python optimization enabled."""

    def run_benchmark(self, optimized, mismatch):
        selection = ("side_effect=itertools.cycle([[{'id': 'expected'}], [{'id': 'different'}]])"
                     if mismatch else "return_value=[{'id': 'expected'}]")
        patch = ("import itertools\n"
                 "g['xprobe'].generate_factor_cases = mock.Mock(return_value={'cases': [], 'matrix': {'uncovered_pairs': []}})\n"
                 f"g['xprobe']._greedy_factor_cases = mock.Mock({selection})")
        return fleet.run_main(ROOT, "scripts/benchmark_factor_popcount.py", patch, optimized=optimized, timeout=30)

    def test_mismatch_exits_without_publishing_measurements(self):
        for optimized in (False, True):
            with self.subTest(optimized=optimized):
                result = self.run_benchmark(optimized, mismatch=True)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn("Factor selection ID mismatch: binary_string", result.stderr)
                self.assertIn("repetition=0", result.stderr)

    def test_matching_results_still_publish_measurements(self):
        for optimized in (False, True):
            with self.subTest(optimized=optimized):
                result = self.run_benchmark(optimized, mismatch=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["selected_ids"], ["expected"])
                for samples in report["samples_ns"].values():
                    self.assertEqual(len(samples), 21)


# 🧰 Scripts: 📝 each one describes itself and ⌨️ one that reads sys.argv declares its arguments (argparse /
# cli_args). Read with ast, never run; the portfolio's script catalog reads the same facts.

class ScriptsDescribeThemselves(unittest.TestCase):
    def test_every_script_has_a_description_and_declared_arguments(self):
        fleet.check_scripts(fleet.repo_root(__file__))

    def test_pull_request_ci_stays_quick(self):
        # ⏱ push limited to branches, superseded PR runs cancelled, every job timed (fleet_check.check_ci)
        fleet.check_ci(fleet.repo_root(__file__))

    def test_root_scripts_import_only_the_standard_library(self):
        root = fleet.repo_root(__file__)
        for path in sorted(root.glob("*.py")):
            if path.name != "conftest.py":
                fleet.check_imports(root, path.name)

    def test_no_top_level_vendor_package_imports(self):
        assert fleet.check_no_vendor_package_imports(ROOT) == []


def test_shared_failure_handoff_reuses_actual_test_report_matrix():
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]
    collector = jobs["failure-identity"]
    assert collector["needs"] == ["changes", "node", "vendor-locked", "actionlint", "test", "python-result-parity"]
    assert collector["if"] == "${{ !cancelled() && (github.event.schedule != '49 0-20,22-23 * * *' || contains(needs.*.result, 'failure')) }}"
    assert collector["permissions"] == {"contents": "read", "actions": "read"}
    assert collector["uses"] == fleet.PARENT + "/.github/workflows/reusable-junit-identity.yml@main"
    inputs = collector["with"]
    assert inputs["producer-failed"] == "${{ contains(needs.*.result, 'failure') }}"
    assert inputs["commit-sha"] == "${{ github.sha }}"
    assert inputs["artifact-pattern"] == "test-report-*"
    matrix = jobs["test"]["strategy"]["matrix"]
    scheduled_os, routine_os = _daily_routine_json(matrix["os"], matrix=True)
    parity = jobs["python-result-parity"]
    # The collector always expects this report, including the daily scheduled CI; the hourly
    # AGENTS.md check skips both the report and the collector (unless something failed).
    assert parity["if"] == "github.event.schedule != '49 0-20,22-23 * * *'"
    relocation = next(step for step in parity["steps"]
                      if step.get("name") == "Relocation acceptance (Python 3.12)")
    upload = next(step for step in parity["steps"]
                  if step.get("name") == "Preserve relocation acceptance JUnit")
    assert relocation["if"] == "${{ !cancelled() }}"
    assert "--python 3.12" in relocation["run"]
    assert "tests/test_relocation_probe.py" in relocation["run"]
    assert upload["if"] == "always()"
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert upload["with"]["if-no-files-found"] == "error"
    report_path = upload["with"]["path"]
    assert "--junitxml " + report_path in relocation["run"]
    assert upload["with"]["name"].startswith(inputs["artifact-pattern"].removesuffix("*"))
    inventories = _daily_routine_json(inputs["expected-reports"])
    for platforms, inventory in zip((scheduled_os, routine_os), inventories, strict=True):
        expected = [
            f"test-report-{os_name}-py{version}/junit.xml"
            for os_name in platforms for version in matrix["python"]
        ]
        expected.append(upload["with"]["name"] + "/" + Path(report_path).name)
        assert inventory == expected

    uploads = {step["name"]: step["with"] for step in jobs["test"]["steps"]
               if step.get("uses", "").startswith("actions/upload-artifact@")}
    actual = uploads["Preserve test report (including failed tests)"]
    fixture = uploads["Preserve controlled-failure fixture evidence separately"]
    assert actual["name"].startswith("test-report-")
    assert actual["path"].splitlines() == [
        "reports/junit.xml", "reports/failures.json", "reports/pytest-events.jsonl"
    ]
    assert not fixture["name"].startswith("test-report-")
    assert fixture["path"] == "reports/controlled-failure/"


def test_retired_runtime_lane_is_absorbed_by_primary_ci():
    doc = yaml.load((ROOT / ".github/workflows/ci.yml").read_text(), Loader=yaml.BaseLoader)
    assert doc["on"]["schedule"] == [{"cron": "49 21 * * *"}, {"cron": "49 0-20,22-23 * * *"}]
    job = doc["jobs"]["follow-main"]
    assert job["if"] == "github.event_name == 'schedule'"
    assert job["uses"].endswith("/reusable-follow-main.yml@main")
    assert job["with"]["check"] == "uv run --locked pytest -q"
    step = next(s for s in doc["jobs"]["test"]["steps"] if s.get("name") == "Exercise stdlib runtime before development sync")
    assert step["if"] == "matrix.os == 'ubuntu-latest'"
    assert "continue-on-error" not in step
    assert "test" in doc["jobs"]["failure-identity"]["needs"]
