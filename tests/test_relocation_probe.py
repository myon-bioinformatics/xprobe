"""Relocation and mutation validity, including real separately staged file layouts."""
import os
from pathlib import Path

import pytest

from xprobe import python_ast_mutation_catalog, relocation_probe, relocation_probe_batch


@pytest.fixture(scope="module")
def cli():
    from scripts.xprobe_support import load_vendored

    return load_vendored("xprobe_cli_args", "vendor/cli_args.py")


def _isolated_environment(cli, workspace, **extra):
    """Test policy: only OS essentials, staged home/temp paths and declared inputs."""
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    env.update({key: str(workspace) for key in ("HOME", "USERPROFILE", "TMP", "TEMP", "TMPDIR")})
    return cli.build_env({**env, **extra}, inherit=False)


def source(tmp_path):
    path = tmp_path / "scripts" / "tool.py"
    path.parent.mkdir()
    path.write_bytes(b"payload")
    return path


def test_relocation_reuses_snapshot_and_removes_old_layout(tmp_path):
    original = source(tmp_path)
    roots = []

    def observe(root, placements):
        roots.append(root)
        path = placements["scripts/tool.py"]
        assert path.is_relative_to(root)
        assert path.read_bytes() == b"payload"
        if len(roots) == 2:
            assert path == root / "talklib/tool.py"
            assert not (root / "scripts").exists()
            assert not roots[0].exists()
        path.write_bytes(b"changed")
        return b"same"

    result = relocation_probe(tmp_path, {"scripts/tool.py": "talklib/tool.py"}, observe=observe)
    assert result["status"] == "pass"
    assert result["baseline_sha256"] == result["relocated_sha256"]
    assert original.read_bytes() == b"payload"
    assert all(not root.exists() for root in roots)


def test_batch_reuses_only_successful_identical_baseline(tmp_path, cli):
    import sys

    (tmp_path / "entry.py").write_text(
        "from pathlib import Path\nprint(Path(__file__).with_name('data.txt').read_text())\n",
        encoding="utf-8")
    (tmp_path / "data.txt").write_text("42", encoding="utf-8")
    (tmp_path / "unused.txt").write_text("unused", encoding="utf-8")
    files = {name: name for name in ("entry.py", "data.txt", "unused.txt")}
    trials = [
        {"files": files, "delete_files": ["unused.txt"]},
        {"files": {**files, "unused.txt": "other.txt"}},
        {"files": files, "delete_files": ["data.txt"]},
        {"files": {**files, "entry.py": "renamed.py"}},
    ]
    observed = []

    def observe(workspace, placements):
        observed.append(workspace)
        assert all(not earlier.exists() for earlier in observed[:-1])
        return cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["entry.py"]))),
            cwd=workspace, env=_isolated_environment(cli, workspace),
            stdin=b"", timeout=10, max_output_bytes=4096,
        ).stdout

    independent = [relocation_probe(tmp_path, observe=observe, **trial) for trial in trials]
    assert len(observed) == 8
    observed.clear()
    first = relocation_probe_batch(tmp_path, trials, observe=observe)
    assert len(observed) == 5
    assert all(not root.exists() for root in observed)
    assert [report.pop("baseline_reused") for report in first] == [False, True, True, True]
    assert first == independent
    assert [report["status"] for report in first] == ["pass", "pass", "deletion_failed", "pass"]
    # A new call has no authority to reuse an earlier observation.
    observed.clear()
    second = relocation_probe_batch(tmp_path, trials, observe=observe)
    assert second[0]["baseline_reused"] is False and len(observed) == 5
    assert (tmp_path / "data.txt").read_text(encoding="utf-8") == "42"


@pytest.mark.parametrize("delete_asset", [False, True], ids=["relocation", "deletion"])
def test_batch_declares_candidate_execution_conditions_without_phase_inference(tmp_path, cli, delete_asset):
    import sys

    entry = tmp_path / "entry.py"
    entry.write_text("import os; print(os.environ['PROBE_VALUE'])\n", encoding="utf-8")
    asset = tmp_path / "asset.txt"
    asset.write_bytes(b"unused")
    files = {"entry.py": "entry.py", "asset.txt": "asset.txt"}
    options = {"delete_files": ["asset.txt"]} if delete_asset else {}
    calls = []

    def observer(value, *, candidate=False):
        def observe(workspace, placements):
            calls.append((value, workspace))
            assert ("asset.txt" in placements) is not (candidate and delete_asset)
            assert (workspace / "asset.txt").exists() is not (candidate and delete_asset)
            assert all(not earlier.exists() for _, earlier in calls[:-1])
            return cli.run_command_bytes(
                cli.Command((sys.executable, "-I", "-S", "-B", str(placements["entry.py"]))),
                cwd=workspace, env=_isolated_environment(cli, workspace, PROBE_VALUE=value),
                stdin=b"", timeout=10, max_output_bytes=4096,
            ).stdout
        return observe

    def failed(workspace, placements):
        calls.append(("failure", workspace))
        assert ("asset.txt" in placements) is not delete_asset
        assert (workspace / "asset.txt").exists() is not delete_asset
        raise RuntimeError("expected candidate failure")

    trials = [
        {"files": files, **options, "observe_candidate": observer("same", candidate=True)},
        {"files": files, **options, "observe_candidate": observer("changed", candidate=True)},
        {"files": files, **options, "observe_candidate": failed},
        {"files": files},
    ]
    reports = relocation_probe_batch(tmp_path, trials, observe=observer("same"))
    assert [value for value, _ in calls] == ["same", "same", "changed", "failure", "same"]
    assert all(not workspace.exists() for _, workspace in calls)
    assert [report["baseline_reused"] for report in reports] == [False, True, True, True]
    failure = "deletion_failed" if delete_asset else "relocated_failed"
    assert [report["status"] for report in reports] == ["pass", "output_changed", failure, "pass"]
    assert all(report["candidate_attempted"] for report in reports)
    assert reports[2]["error_type"] == "RuntimeError"
    for trial, report in zip(trials, reports, strict=True):
        removed = bool(trial.get("delete_files"))
        assert report["mutation_plan"]["files_removed"] == int(removed)
        assert (report["baseline_snapshot_sha256"] != report["candidate_snapshot_sha256"]) is removed
        assert report["schema"] == ("xprobe-deletion/1" if removed else "xprobe-relocation/1")
        key = "candidate_sha256" if removed else "relocated_sha256"
        assert (report[key] is None) is (report["status"] == failure)
        if removed:
            assert report["deleted_files"] == ["asset.txt"]
            assert "relocated_sha256" not in report
    assert len({report["baseline_sha256"] for report in reports}) == 1
    assert entry.read_text(encoding="utf-8") == "import os; print(os.environ['PROBE_VALUE'])\n"

    assert asset.read_bytes() == b"unused"

    calls.clear()
    with pytest.raises(TypeError, match="observe_candidate must be callable"):
        relocation_probe_batch(tmp_path, [trials[0], {"files": files, "observe_candidate": None}],
                               observe=observer("same"))
    assert calls == []


@pytest.mark.parametrize("change", [
    "bytes",
    pytest.param("mode", marks=pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits required")),
])
def test_batch_rechecks_source_and_declared_order_between_trials(tmp_path, change):
    one = tmp_path / "one"
    two = tmp_path / "two"
    one.write_bytes(b"a")
    two.write_bytes(b"b")
    if change == "mode":
        one.chmod(0o600)
    layout = {"one": "one", "two": "two"}
    reversed_layout = dict(reversed(tuple(layout.items())))
    calls = []
    modes = []

    def observe(workspace, placements):
        calls.append(workspace)
        if change == "mode":
            modes.append(placements["one"].stat().st_mode & 0o777)
        data = b"".join(p.read_bytes() for p in placements.values())
        if len(calls) == 2:
            # Deliberate fixture change between trials, not a mutation by xprobe.
            if change == "bytes":
                one.write_bytes(b"c")
            else:
                one.chmod(0o644)
        return data

    reports = relocation_probe_batch(
        tmp_path, [{"files": f} for f in (layout, layout, reversed_layout, reversed_layout)],
        observe=observe)
    assert [r["baseline_reused"] for r in reports] == [False, False, False, True]
    assert reports[0]["baseline_snapshot_sha256"] != reports[1]["baseline_snapshot_sha256"]
    assert reports[1]["baseline_snapshot_sha256"] == reports[2]["baseline_snapshot_sha256"]
    assert reports[1]["baseline_sha256"] != reports[2]["baseline_sha256"]
    assert len(calls) == 7 and all(not p.exists() for p in calls)
    assert two.read_bytes() == b"b"
    if change == "mode":
        assert reports[0]["baseline_sha256"] == reports[1]["baseline_sha256"]
        assert modes == [0o600] * 2 + [0o644] * 5
        assert one.read_bytes() == b"a" and one.stat().st_mode & 0o777 == 0o644
    else:
        assert reports[0]["baseline_sha256"] != reports[1]["baseline_sha256"]
        assert one.read_bytes() == b"c"


def test_batch_does_not_reuse_failed_baseline_or_skip_invalid_candidate(tmp_path):
    source(tmp_path)
    calls = []
    trial = {"files": {"scripts/tool.py": "tool.py"}}

    def observe(workspace, placements):
        calls.append(workspace)
        if len(calls) == 1:
            raise RuntimeError("transient baseline failure")
        return b"same"

    reports = relocation_probe_batch(tmp_path, [trial] * 3, observe=observe)
    assert [r["status"] for r in reports] == ["baseline_failed", "pass", "pass"]
    assert [r["baseline_reused"] for r in reports] == [False, False, True]
    assert [r["candidate_attempted"] for r in reports] == [False, True, True]
    assert len(calls) == 4
    calls.clear()
    with pytest.raises(ValueError, match="nonportable file placement"):
        relocation_probe_batch(tmp_path, [trial, {"files": {"scripts/tool.py": "NUL"}}],
                               observe=lambda *args: calls.append(args) or b"same")
    assert len(calls) == 2
    assert all(not args[0].exists() for args in calls)



@pytest.mark.parametrize("bad_trials", [[], (), None, {}, [{}], [None],
    [{"files": {"scripts/tool.py": "tool.py"}, "baseline_cache": {}}],
    [{"files": {"scripts/tool.py": "tool.py"}}, {"unknown": True}],
])
def test_batch_rejects_invalid_declarations_before_observation(tmp_path, bad_trials):
    original = source(tmp_path)
    calls = []
    with pytest.raises(ValueError, match="trials must"):
        relocation_probe_batch(tmp_path, bad_trials, observe=lambda *args: calls.append(args) or b"same")
    assert calls == []
    assert original.read_bytes() == b"payload"


def test_batch_same_output_does_not_authorize_different_source_sets(tmp_path):
    original = source(tmp_path)
    asset = tmp_path / "unused.txt"
    asset.write_bytes(b"unused")
    one = {"scripts/tool.py": "scripts/tool.py"}
    two = {**one, "unused.txt": "unused.txt"}
    trials = [{"files": files} for files in (one, two, two, one)]
    calls = []

    def observe(workspace, placements):
        calls.append(workspace)
        return placements["scripts/tool.py"].read_bytes()

    independent = [relocation_probe(tmp_path, observe=observe, **trial) for trial in trials]
    assert len(calls) == 8 and all(not root.exists() for root in calls)
    calls.clear()
    reports = relocation_probe_batch(tmp_path, trials, observe=observe)
    assert len(calls) == 6 and all(not root.exists() for root in calls)
    assert [report.pop("baseline_reused") for report in reports] == [False, False, True, True]
    assert reports == independent
    assert len({report["baseline_sha256"] for report in reports}) == 1
    assert len({report["baseline_snapshot_sha256"] for report in reports}) == 2
    assert original.read_bytes() == b"payload" and asset.read_bytes() == b"unused"


@pytest.mark.parametrize("fault, error, message", [
    ("candidate_stage", OSError, "candidate_stage"),
    ("baseline_stage", OSError, "baseline_stage"),
    ("missing_source", ValueError, "declared source is not a regular file"),
    ("oversized_source", ValueError, "declared source bytes exceed max_bytes"),
])
def test_batch_reuse_retains_revalidation_gates(tmp_path, monkeypatch, fault, error, message):
    original = source(tmp_path)
    calls = []
    staged = []
    original_open = Path.open

    def open_file(path, *args, **kwargs):
        if args and args[0] == "xb":
            staged.append(path)
            if len(calls) == 2 and (
                (fault == "candidate_stage" and path.name == "blocked.py")
                or (fault == "baseline_stage" and path.name == "tool.py")
            ):
                raise OSError(fault)
        return original_open(path, *args, **kwargs)

    def observe(root, placements):
        calls.append(root)
        assert placements["scripts/tool.py"].read_bytes() == b"payload"
        if len(calls) == 2:
            # Adversarial fixture changes between trials, not probe side effects.
            if fault == "missing_source":
                original.unlink()
            elif fault == "oversized_source":
                original.write_bytes(b"payload!")
        return b"ok"

    monkeypatch.setattr(Path, "open", open_file)
    trials = [{"files": {"scripts/tool.py": name}} for name in ("moved.py", "blocked.py")]
    with pytest.raises(error, match=message):
        relocation_probe_batch(tmp_path, trials, observe=observe, max_bytes=7)
    assert len(calls) == 2 and all(not root.exists() for root in calls)
    assert len(staged) == {"candidate_stage": 3, "baseline_stage": 4,
                           "missing_source": 2, "oversized_source": 2}[fault]
    assert all(not path.exists() for path in staged)
    assert all(not (path.parent.parent if path.name == "tool.py" else path.parent).exists()
               for path in staged)
    if fault == "missing_source":
        assert not original.exists()
    else:
        assert original.read_bytes() == (b"payload!" if fault == "oversized_source" else b"payload")



def test_snapshot_identity_is_independent_of_output_and_declaration_order(tmp_path, cli):
    import sys

    entry = tmp_path / "tool.py"
    asset = tmp_path / "asset.txt"
    entry.write_bytes(b"print(42)\n")
    asset.write_bytes(b"first")
    calls = []

    def observe(workspace, placements):
        calls.append(workspace)
        return cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["tool.py"]))),
            cwd=workspace, env=_isolated_environment(cli, workspace),
            stdin=b"", timeout=10, max_output_bytes=4096,
        ).stdout

    first = relocation_probe(tmp_path, {"tool.py": "tool.py", "asset.txt": "asset.txt"}, observe=observe)
    second = relocation_probe(tmp_path, {"asset.txt": "asset.txt", "tool.py": "tool.py"}, observe=observe)
    asset.write_bytes(b"other")
    third = relocation_probe(tmp_path, {"tool.py": "tool.py", "asset.txt": "asset.txt"}, observe=observe)
    assert first["status"] == second["status"] == third["status"] == "pass"
    assert first["baseline_sha256"] == second["baseline_sha256"] == third["baseline_sha256"]
    assert first["baseline_snapshot_sha256"] == second["baseline_snapshot_sha256"]
    assert first["baseline_snapshot_sha256"] != third["baseline_snapshot_sha256"]
    for report in (first, second, third):
        assert report["baseline_snapshot_sha256"] == report["candidate_snapshot_sha256"]
    assert len(calls) == 6 and all(not root.exists() for root in calls)
    assert entry.read_bytes() == b"print(42)\n" and asset.read_bytes() == b"other"


@pytest.mark.parametrize("kind", ["path", "rename", "remove", "mode"])
def test_snapshot_identity_binds_prepared_layout_and_content(tmp_path, kind):
    from hashlib import sha256
    import json
    import stat

    entry = tmp_path / "tool.py"
    asset = tmp_path / "asset.txt"
    entry.write_bytes(b"value = 42\n")
    asset.write_bytes(b"asset")
    files = {"tool.py": "tool.py", "asset.txt": "asset.txt"}
    options = {}
    if kind == "path":
        files["asset.txt"] = "nested/moved.txt"
    elif kind == "rename":
        options["python_renames"] = {"tool.py": {"value": "changed"}}
    elif kind == "remove":
        options["delete_files"] = ["asset.txt"]
    else:
        if os.name == "nt":
            pytest.skip("POSIX permission bits required")
        asset.chmod(0o600)

    observed = []

    def observe(workspace, placements):
        rows = [[path.relative_to(workspace).as_posix(), stat.S_IMODE(path.stat().st_mode),
                 sha256(path.read_bytes()).hexdigest()] for path in placements.values()]
        rows.sort()
        observed.append(sha256(json.dumps(rows, ensure_ascii=True, separators=(",", ":")).encode("ascii")).hexdigest())
        return b"same"

    report = relocation_probe(tmp_path, files, observe=observe, **options)
    assert report["status"] == "pass"
    assert [report["baseline_snapshot_sha256"], report["candidate_snapshot_sha256"]] == observed
    assert entry.read_bytes() == b"value = 42\n" and asset.read_bytes() == b"asset"
    if kind == "mode":
        assert observed[0] == observed[1]
        asset.chmod(0o644)
        changed = relocation_probe(tmp_path, files, observe=observe)
        assert changed["baseline_snapshot_sha256"] != report["baseline_snapshot_sha256"]
    else:
        assert observed[0] != observed[1]


def test_failed_baseline_has_prepared_snapshot_but_no_candidate_observation(tmp_path):
    source(tmp_path)
    def fail(*_):
        raise RuntimeError("baseline failure")
    report = relocation_probe(tmp_path, {"scripts/tool.py": "moved.py"}, observe=fail)
    assert report["status"] == "baseline_failed"
    assert report["candidate_attempted"] is False
    assert report["relocated_sha256"] is None
    assert report["baseline_snapshot_sha256"] != report["candidate_snapshot_sha256"]
    assert all(len(report[key]) == 64 for key in ("baseline_snapshot_sha256", "candidate_snapshot_sha256"))


def test_fixed_path_fails_only_after_relocation(tmp_path):
    source(tmp_path)
    result = relocation_probe(
        tmp_path, {"scripts/tool.py": "talklib/tool.py"},
        observe=lambda root, _: (root / "scripts/tool.py").read_bytes(),
    )
    assert result["status"] == "relocated_failed"
    assert result["error_type"] == "FileNotFoundError"


def test_baseline_failure_is_not_relocation_evidence(tmp_path):
    source(tmp_path)
    calls = []

    def observe(root, _):
        calls.append(root)
        raise RuntimeError("do not leak this text")

    result = relocation_probe(tmp_path, {"scripts/tool.py": "tool.py"}, observe=observe)
    assert result["status"] == "baseline_failed"
    assert result["error_type"] == "RuntimeError"
    assert result["relocated_sha256"] is None
    assert len(calls) == 1
    assert "do not leak" not in str(result)


def test_output_change_and_bad_observation_contract(tmp_path):
    source(tmp_path)
    layout = {"scripts/tool.py": "tool.py"}
    result = relocation_probe(tmp_path, layout, observe=lambda root, p: p["scripts/tool.py"].parent.name.encode())
    assert result["status"] == "output_changed"
    assert result["baseline_sha256"] != result["relocated_sha256"]
    with pytest.raises(TypeError, match="return bytes"):
        relocation_probe(tmp_path, layout, observe=lambda *_: "text")
    with pytest.raises(TypeError, match="callable"):
        relocation_probe(tmp_path, layout, observe=None)


@pytest.mark.parametrize("bad_value", ["text", None, bytearray(b"payload")], ids=["text", "null", "bytearray"])
@pytest.mark.parametrize("stage, expected_calls", [
    ("baseline", ["bad"]),
    ("candidate", ["good", "bad"]),
    ("reused-baseline", ["good", "good", "bad"]),
])
@pytest.mark.parametrize("remove", [False, True], ids=["relocation", "deletion"])
def test_batch_invalid_observation_is_contract_error(tmp_path, bad_value, stage, expected_calls, remove):
    original = source(tmp_path)
    asset = tmp_path / "asset.txt"
    asset.write_bytes(b"unused")
    layout = {"scripts/tool.py": "scripts/tool.py", "asset.txt": "asset.txt"}
    trial = {"files": layout, **({"delete_files": ["asset.txt"]} if remove else {})}
    calls = []

    def good(workspace, placements):
        calls.append(("good", workspace))
        return placements["scripts/tool.py"].read_bytes()

    def bad(workspace, placements):
        calls.append(("bad", workspace))
        return bad_value

    invalid = {**trial, "observe_candidate": bad}
    trials = [trial, invalid] if stage == "reused-baseline" else [invalid]
    with pytest.raises(TypeError, match="observe must return bytes"):
        relocation_probe_batch(tmp_path, trials, observe=bad if stage == "baseline" else good)
    assert [label for label, _ in calls] == expected_calls
    assert all(not workspace.exists() for _, workspace in calls)
    assert original.read_bytes() == b"payload"
    assert asset.read_bytes() == b"unused"

    # A failed invocation must not supply a baseline to a later batch.
    calls.clear()
    reports = relocation_probe_batch(tmp_path, [trial, trial], observe=good)
    assert [r["status"] for r in reports] == ["pass", "pass"]
    assert [r["baseline_reused"] for r in reports] == [False, True]
    assert len(calls) == 3 and all(not workspace.exists() for _, workspace in calls)


@pytest.mark.parametrize("files", [
    {}, {"scripts/tool.py": "../tool.py"}, {"scripts/tool.py": "/tool.py"},
    {"scripts/tool.py": "C:tool.py"}, {"scripts/tool.py": "a\\b"},
    {"scripts/tool.py": "a/./b"}, {"scripts/tool.py": "a//b"},
    {"scripts/tool.py": "a\0b"}, {"scripts/tool.py": 1},
    {"scripts/tool.py": "A", "other.py": "a"},
    {"scripts/tool.py": "a", "other.py": "a/b"},
    {"missing.py": "tool.py"}, {"scripts": "folder"},
])
def test_invalid_manifest(tmp_path, files):
    source(tmp_path)
    with pytest.raises(ValueError):
        relocation_probe(tmp_path, files, observe=lambda *_: b"")


@pytest.mark.parametrize("bad", [
    "out/target.", "out/target ", "out./target", "out /target",
    "out/NUL.txt", "aux/source.py", "COM1.py", "lpt².log", "CONIN$",
    "out/CON .txt", "out/a?b", "out/a|b", 'out/a"b',
    "out/a<b", "out/a>b", "out/a*b", "out/a\x01b",
    "out/a\ud800b.py", "out/a\udcffb.py", "out/\udfff/target.py",
])
@pytest.mark.parametrize("at_source", [False, True])
def test_nonportable_paths_fail_before_observation(tmp_path, bad, at_source):
    original = source(tmp_path)
    calls = []
    layout = {bad: "moved.py"} if at_source else {"scripts/tool.py": bad}
    with pytest.raises(ValueError, match="nonportable file placement"):
        relocation_probe(tmp_path, layout, observe=lambda *args: calls.append(args) or b"")
    assert not calls
    assert original.read_bytes() == b"payload"


@pytest.mark.parametrize("layout", [
    {"scripts/tool.py": "A/tool.py", "other.py": "a/other.py"},
    {"scripts/tool.py": "a/Sub/tool.py", "other.py": "a/sub/other.py"},
    {"A/tool.py": "out/tool.py", "a/other.py": "out/other.py"},
])
def test_case_alias_directories_are_not_two_portable_placements(tmp_path, layout):
    original = source(tmp_path)
    (tmp_path / "other.py").write_bytes(b"other")
    calls = []
    with pytest.raises(ValueError, match="ambiguous directory spelling"):
        relocation_probe(tmp_path, layout, observe=lambda *args: calls.append(args) or b"")
    assert not calls
    assert original.read_bytes() == b"payload"


@pytest.mark.parametrize("targets, message", [
    (("out/\u304c.py", "out/\u304b\u3099.py"), "duplicate file placement"),
    (("\u304c/tool.py", "\u304b\u3099/other.py"), "ambiguous directory spelling"),
    (("\u304c", "\u304b\u3099/other.py"), "file placement conflicts with a directory"),
])
@pytest.mark.parametrize("at_source", [False, True])
def test_unicode_normalization_aliases_fail_before_observation(tmp_path, targets, message, at_source):
    original = source(tmp_path)
    other = tmp_path / "other.py"
    other.write_bytes(b"other")
    paths = ("scripts/tool.py", "other.py")
    layout = dict(zip(targets, paths) if at_source else zip(paths, targets))
    calls = []
    with pytest.raises(ValueError, match=message):
        relocation_probe(tmp_path, layout, observe=lambda *args: calls.append(args) or b"")
    assert not calls
    assert original.read_bytes() == b"payload"
    assert other.read_bytes() == b"other"


def test_consistent_shared_directory_and_unicode_names_are_portable(tmp_path):
    source(tmp_path)
    (tmp_path / "other.py").write_bytes(b"other")
    layout = {"scripts/tool.py": "日本語/with space.py", "other.py": "日本語/other-🚀.py"}
    report = relocation_probe(tmp_path, layout, observe=lambda _, paths: b"".join(
        paths[name].read_bytes() for name in layout))
    assert report["status"] == "pass"
    assert report["candidate_attempted"] is True
    assert report["mutation_plan"]["relative_paths_changed"] == 2


def test_byte_limit_and_non_directory_root(tmp_path):
    original = source(tmp_path)
    files = {"scripts/tool.py": "tool.py"}
    with pytest.raises(ValueError, match="max_bytes"):
        relocation_probe(tmp_path, files, observe=lambda *_: b"", max_bytes=1)
    with pytest.raises(ValueError, match="directory"):
        relocation_probe(original, files, observe=lambda *_: b"")


def test_destination_staging_failure_precedes_observation(tmp_path, monkeypatch):
    import tempfile

    original = source(tmp_path)
    staging = tmp_path / "staging"
    staging.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(staging))
    calls = []
    # The common CI filesystems (NTFS, APFS, ext4) cannot create a single
    # 4096-character path component. This passes portable syntax checks,
    # but fails when the real candidate workspace is populated.
    with pytest.raises(OSError):
        relocation_probe(tmp_path, {"scripts/tool.py": "x" * 4096},
                         observe=lambda *args: calls.append(args) or b"unexpected")
    assert not calls
    assert list(staging.iterdir()) == []
    assert original.read_bytes() == b"payload"


def test_candidate_staging_is_cleaned_after_baseline_failure(tmp_path, monkeypatch):
    import tempfile

    original = source(tmp_path)
    staging = tmp_path / "staging"
    staging.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(staging))
    calls = []

    def observe(workspace, placements):
        calls.append(workspace)
        assert placements["scripts/tool.py"].read_bytes() == b"payload"
        raise RuntimeError("baseline failed")

    report = relocation_probe(tmp_path, {"scripts/tool.py": "moved.py"}, observe=observe)
    assert report["status"] == "baseline_failed"
    assert report["candidate_attempted"] is False
    assert len(calls) == 1
    assert list(staging.iterdir()) == []
    assert original.read_bytes() == b"payload"


def test_symlink_is_not_copied(tmp_path):
    original = source(tmp_path)
    link = tmp_path / "link.py"
    try:
        link.symlink_to(original)
    except (NotImplementedError, OSError):
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="symlink"):
        relocation_probe(tmp_path, {"link.py": "tool.py"}, observe=lambda *_: b"")


def test_directory_alias_cannot_stage_external_source(tmp_path, cli):
    root = tmp_path / "declared"
    outside = tmp_path / "external payload"
    root.mkdir()
    outside.mkdir()
    original = outside / "tool.py"
    original.write_bytes(b"external source")
    alias = root / "alias directory"
    if os.name == "nt":
        # A directory junction is not a symlink on Windows and requires
        # neither administrator rights nor Developer Mode on NTFS.
        command = Path(os.environ["SYSTEMROOT"]) / "System32" / "cmd.exe"
        cli.run_command_bytes(
            cli.Command((str(command), "/d", "/c", "mklink", "/J", str(alias), str(outside))),
            cwd=root, env=_isolated_environment(cli, root), stdin=b"",
            timeout=10, max_output_bytes=4096, allowed_codes=(0,),
        )
    else:
        alias.symlink_to(outside, target_is_directory=True)
    try:
        assert alias.is_junction() if os.name == "nt" else alias.is_symlink()
        assert (alias / "tool.py").read_bytes() == b"external source"
        calls = []
        with pytest.raises(ValueError, match="symlink or junction"):
            relocation_probe(
                root, {"alias directory/tool.py": "moved/tool.py"},
                observe=lambda *args: calls.append(args) or b"unexpected",
            )
        assert not calls
        assert original.read_bytes() == b"external source"
        assert not (root / "moved").exists()
    finally:
        if os.name == "nt":
            alias.rmdir()
        else:
            alias.unlink()


def test_rename_tokens_preserves_literal_references_and_comments():
    from xprobe import rename_python_names

    data = (b"# coding: utf-8\r\n# old\r\ndef old():\r\n"
            b"    return 'old'\r\nold_value = old()\r\n")
    assert rename_python_names(data, {"old": "probe_42"}) == (
        b"# coding: utf-8\r\n# old\r\ndef probe_42():\r\n"
        b"    return 'old'\r\nold_value = probe_42()\r\n")


@pytest.mark.parametrize("names", [
    {}, {"old": "old"}, {"old": "class"}, {"old": "match"},
    {"old": "not valid"}, {"old": "other", "other": "next_name"},
    {"old": "x", "second": "x"}, {"absent": "new_name"},
    {"old": "second"}, {"old": 3},
])
def test_bad_name_mutation(names):
    from xprobe import rename_python_names

    with pytest.raises(ValueError):
        rename_python_names(b"old = second = 1\n", names)



@pytest.mark.parametrize("data, names, scope", [
    (b"def f():\n    old = 42\n    return old\n", {"old": "__debug__"}, None),
    (b"def f():\n    old = 42\n    return old\n", {"old": "__debug__"}, "f"),
    (b"from __future__ import annotations\n", {"annotations": "probe_feature"}, None),
])
def test_compiler_invalid_rename_is_configuration_error(tmp_path, data, names, scope):
    from xprobe import rename_python_names

    # AST validation differs across Python versions (notably __future__
    # imports). The executable-code contract is compiler rejection, not
    # whether ast.parse accepts the candidate on a particular interpreter.
    old, new = next(iter(names.items()))
    candidate = data.replace(old.encode(), new.encode())
    compile(data, "source.py", "exec", dont_inherit=True)
    with pytest.raises(SyntaxError):
        compile(candidate, "candidate.py", "exec", dont_inherit=True)
    with pytest.raises(ValueError, match="rename candidate does not compile"):
        rename_python_names(data, names, scope=scope)

    original = tmp_path / "entry.py"
    original.write_bytes(data)
    calls = []
    with pytest.raises(ValueError, match="rename candidate does not compile"):
        relocation_probe(
            tmp_path, {"entry.py": "moved.py"},
            observe=lambda *args: calls.append(args) or b"unexpected",
            python_renames={"entry.py": names},
            python_rename_scopes=None if scope is None else {"entry.py": scope},
        )
    assert not calls
    assert original.read_bytes() == data


@pytest.mark.parametrize("data", [
    b"return 1\nold = 42\n",
    b"def old(:\n    pass\n",
])
def test_compiler_invalid_rename_source_is_not_candidate_failure(tmp_path, data):
    from xprobe import rename_python_names

    with pytest.raises(ValueError, match="rename source does not compile"):
        rename_python_names(data, {"old": "new"})
    original = tmp_path / "entry.py"
    original.write_bytes(data)
    calls = []
    with pytest.raises(ValueError, match="rename source does not compile"):
        relocation_probe(
            tmp_path, {"entry.py": "moved.py"},
            observe=lambda *args: calls.append(args) or b"unexpected",
            python_renames={"entry.py": {"old": "new"}},
        )
    assert not calls
    assert original.read_bytes() == data



def test_name_mutation_bounds_and_encoding():
    from xprobe import rename_python_names

    data = b"# coding: latin-1\nold = '\xe9'\n"
    assert rename_python_names(data, {"old": "new"}) == data.replace(b"old", b"new")
    with pytest.raises(TypeError):
        rename_python_names("old = 1", {"old": "new"})
    with pytest.raises(ValueError, match="max_bytes"):
        rename_python_names(data, {"old": "new"}, max_bytes=1)
    with pytest.raises(ValueError, match="max_bytes"):
        rename_python_names(data, {"old": "long_name"}, max_bytes=len(data))



@pytest.mark.parametrize("data, scope", [
    (b"x=1\rx=2\nprint(x)\n", None),
    (b"x=1\rx=2\rprint(x)\r", None),
    (b"def f():\r    x=1\r    return x\r", "f"),
])
def test_name_mutation_rejects_bare_cr_before_observation(tmp_path, data, scope):
    # On some Python versions a NAME after bare CR is omitted by tokenize,
    # while ast.parse accepts both original and incompletely renamed source.
    from xprobe import rename_python_names
    with pytest.raises(ValueError, match="requires LF or CRLF"):
        rename_python_names(data, {"x": "renamed"}, scope=scope)
    original = tmp_path / "entry.py"
    original.write_bytes(data)
    calls = []
    with pytest.raises(ValueError, match="requires LF or CRLF"):
        relocation_probe(tmp_path, {"entry.py": "moved.py"},
                         observe=lambda *args: calls.append(args) or b"unexpected",
                         python_renames={"entry.py": {"x": "renamed"}},
                         python_rename_scopes=None if scope is None else {"entry.py": scope})
    assert not calls
    assert original.read_bytes() == data


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_name_mutation_preserves_supported_newlines(newline):
    from xprobe import rename_python_names
    data = newline.join((b"x=1", b"x=2", b"print(x)", b""))
    assert rename_python_names(data, {"x": "renamed"}) == data.replace(b"x", b"renamed")


@pytest.mark.parametrize("operation", ["rename", "scoped-rename", "delete"])
def test_mutation_rejects_non_roundtripping_encoding_before_observation(tmp_path, operation):
    # Both CP932 byte pairs decode to U+2252, but encoding chooses 81e0.
    # The comment is deliberately unrelated to the declared mutation.
    data = b"# coding: cp932\n# \x87\x90\ndef old():\n    value = 42\n    return value\n"
    canonical = data.decode("cp932").encode("cp932")
    assert canonical != data and canonical.splitlines()[1] == b"# \x81\xe0"
    compile(data, "entry.py", "exec", dont_inherit=True)
    compile(canonical, "entry.py", "exec", dont_inherit=True)
    if operation == "delete":
        options = {"python_deletions": {"entry.py": ["old"]}}
        expected = b"".join(canonical.splitlines(keepends=True)[:2]) + b"\n" * 3
    elif operation == "scoped-rename":
        options = {"python_renames": {"entry.py": {"value": "probe_value"}},
                   "python_rename_scopes": {"entry.py": "old"}}
        expected = canonical.replace(b"value", b"probe_value")
    else:
        options = {"python_renames": {"entry.py": {"old": "probe_old"}}}
        expected = canonical.replace(b"old", b"probe_old")
    original = tmp_path / "entry.py"
    original.write_bytes(data)
    calls = []

    def observe(_, placements):
        calls.append(placements["entry.py"].read_bytes())
        return b"same"

    layout = {"entry.py": "entry.py"}
    with pytest.raises(ValueError, match="encoding is not byte-round-trippable"):
        relocation_probe(tmp_path, layout, observe=observe, **options)
    assert not calls
    assert original.read_bytes() == data

    original.write_bytes(canonical)
    report = relocation_probe(tmp_path, layout, observe=observe, **options)
    assert report["status"] == "pass" and report["candidate_attempted"] is True
    assert report["mutation_plan"]["contents_changed"] == 1
    assert calls == [canonical, expected]
    assert original.read_bytes() == canonical


def test_relocation_renames_file_function_class_and_instance(tmp_path, cli):
    import sys
    original = b"def calculate():\n    return 42\nclass Worker:\n    pass\ninstance = Worker()\n"
    caller = b"from provider import calculate, Worker, instance\nprint(calculate(), isinstance(instance, Worker))\n"
    (tmp_path / "provider.py").write_bytes(original)
    (tmp_path / "caller.py").write_bytes(caller)

    def observe(workspace, placements):
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["caller.py"]))),
            cwd=workspace, env=_isolated_environment(cli, workspace),
            stdin=b"", timeout=10, max_output_bytes=4096,
        )
        return result.stdout

    names = {"calculate": "probe_fn_42", "Worker": "ProbeClass42", "instance": "probe_obj_42"}
    result = relocation_probe(
        tmp_path, {"provider.py": "probe_module_42.py", "caller.py": "probe_entry_42.py"},
        observe=observe,
        python_renames={"provider.py": names, "caller.py": {"provider": "probe_module_42", **names}},
    )
    assert result["status"] == "pass"
    assert result["renamed_files"] == 2 and result["rename_rules"] == 7
    assert (tmp_path / "provider.py").read_bytes() == original
    assert (tmp_path / "caller.py").read_bytes() == caller
    assert not (tmp_path / "probe_module_42.py").exists()

    # A hidden string reference survives lexical renaming and breaks the
    # relocated execution despite the declared imports being migrated.
    (tmp_path / "caller.py").write_bytes(
        caller + b"import provider\nprint(getattr(provider, 'calculate')())\n"
    )
    result = relocation_probe(
        tmp_path, {"provider.py": "probe_module_42.py", "caller.py": "probe_entry_42.py"},
        observe=observe,
        python_renames={"provider.py": names, "caller.py": {"provider": "probe_module_42", **names}},
    )
    assert result["status"] == "relocated_failed"
    assert result["error_type"] == "CalledProcessError"



@pytest.mark.parametrize("fault", [None, "package", "module"])
def test_package_relocation_preserves_relative_imports_and_exposes_stale_dynamic_names(tmp_path, cli, fault):
    import sys

    # The declared package includes its actual relative imports, not an
    # observer-supplied sys.path rewrite or a compatibility module.
    caller = (b"import importlib\nimport source_pkg\n"
              b"from source_pkg import work\nprint(work.calculate())\n")
    if fault == "package":
        caller += b"importlib.import_module('source_pkg')\n"
    elif fault == "module":
        caller += b"importlib.import_module('.work', source_pkg.__name__)\n"
    originals = {
        "entry.py": caller,
        "source_pkg/__init__.py": b"from . import work\n",
        "source_pkg/work.py": b"from .helper import payload\ndef calculate(): return payload\n",
        "source_pkg/helper.py": b"payload = 42\n",
    }
    for name, data in originals.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    layout = {
        "entry.py": "moved/renamed_entry.py",
        "source_pkg/__init__.py": "moved/probe_pkg/__init__.py",
        "source_pkg/work.py": "moved/probe_pkg/probe_work.py",
        "source_pkg/helper.py": "moved/probe_pkg/helper.py",
    }
    renames = {
        "entry.py": {"source_pkg": "probe_pkg", "work": "probe_work"},
        "source_pkg/__init__.py": {"work": "probe_work"},
    }
    roots, observations = [], []

    def observe(workspace, placements):
        roots.append(workspace)
        cwd = workspace / "empty"
        cwd.mkdir()
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["entry.py"]))),
            cwd=cwd, env=_isolated_environment(cli, cwd, PYTHONPATH=str(tmp_path)),
            stdin=b"", timeout=10, max_output_bytes=4096, allowed_codes=(0, 1),
        )
        observations.append((result.returncode, result.stdout, result.stderr))
        if result.returncode:
            raise RuntimeError("child import failed")
        return result.stdout

    report = relocation_probe(tmp_path, layout, observe=observe, python_renames=renames)
    assert report["candidate_attempted"] and len(roots) == len(observations) == 2
    assert report["mutation_plan"]["relative_paths_changed"] == 4
    assert report["mutation_plan"]["contents_changed"] == 2
    baseline = observations[0][1]
    assert baseline in (b"42\n", b"42\r\n")
    assert observations[0] == (0, baseline, b"")
    if fault is None:
        assert report["status"] == "pass"
        assert observations[1] == observations[0]
        assert report["baseline_sha256"] == report["relocated_sha256"]
    else:
        assert report["status"] == "relocated_failed"
        assert observations[1][0:2] == (1, baseline)
        missing = b"source_pkg" if fault == "package" else b"probe_pkg.work"
        assert b"ModuleNotFoundError" in observations[1][2]
        assert missing in observations[1][2]
        assert report["baseline_sha256"] and report["relocated_sha256"] is None
    assert all(not root.exists() for root in roots)
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())
    assert not (tmp_path / "moved").exists()


@pytest.mark.parametrize("renames", [{}, {"missing.py": {"old": "new"}}, {"data.txt": {"old": "new"}}])
def test_invalid_rename_manifest(tmp_path, renames):
    (tmp_path / "data.txt").write_bytes(b"old")
    with pytest.raises(ValueError):
        relocation_probe(tmp_path, {"data.txt": "data.txt"},
                         observe=lambda *_: b"", python_renames=renames)


def test_combined_mutated_byte_limit(tmp_path):
    for name in ("a.py", "b.py"):
        (tmp_path / name).write_bytes(b"a = 1\n")
    with pytest.raises(ValueError, match="mutated files"):
        relocation_probe(tmp_path, {"a.py": "a.py", "b.py": "b.py"},
                         observe=lambda *_: b"", max_bytes=12,
                         python_renames={"a.py": {"a": "long"}})



def test_aggregate_rename_budget_stops_before_remaining_files(tmp_path, monkeypatch):
    import xprobe

    files = {f"file_{index}.py": f"file_{index}.py" for index in range(4)}
    original = b"a = 1\n"
    for name in files:
        (tmp_path / name).write_bytes(original)
    calls = []
    rename = xprobe.rename_python_names

    def counted(data, names, **kwargs):
        calls.append(names)
        return rename(data, names, **kwargs)

    monkeypatch.setattr(xprobe, "rename_python_names", counted)
    observed = []
    rules = {name: {"a": "long_name_12"} for name in files}
    with pytest.raises(ValueError, match="mutated files exceed max_bytes"):
        relocation_probe(tmp_path, files, observe=lambda *args: observed.append(args),
                         max_bytes=24, python_renames=rules)
    assert len(calls) == 2
    assert observed == []
    assert all((tmp_path / name).read_bytes() == original for name in files)


@pytest.mark.parametrize("reverse", [False, True])
def test_aggregate_rename_budget_allows_compensating_shrink(tmp_path, reverse):
    originals = {"a.py": b"a = 1\n", "b.py": b"long_name = 1\n",
                 "fixed.txt": b"fixed"}
    for name, data in originals.items():
        (tmp_path / name).write_bytes(data)
    rules = {"a.py": {"a": "long_name"}, "b.py": {"long_name": "a"}}
    if reverse:
        rules = dict(reversed(list(rules.items())))
    observed = []

    def observe(root, placements):
        observed.append({name: path.read_bytes() for name, path in placements.items()})
        return b"same"

    result = relocation_probe(tmp_path, {name: name for name in originals},
                              observe=observe, python_renames=rules,
                              max_bytes=sum(map(len, originals.values())))
    assert result["status"] == "pass"
    assert result["mutation_plan"]["contents_changed"] == 2
    assert observed == [originals, {"a.py": originals["b.py"],
                                    "b.py": originals["a.py"],
                                    "fixed.txt": originals["fixed.txt"]}]
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())


@pytest.mark.parametrize("consumer, removed, status, baseline, candidate", [
    (b"from canonical import calculate\nprint(calculate())\n",
     ["legacy.py"], "pass", b"42", b"42"),
    (b"from legacy import calculate\nprint(calculate())\n",
     ["legacy.py"], "deletion_failed", b"42", None),
    (b"from importlib.util import find_spec\nprint(find_spec('legacy') is not None)\n",
     ["legacy.py"], "output_changed", b"True", b"False"),
    (b"from importlib.util import find_spec\n"
     b"print('42' + (' ' if find_spec('legacy') is not None else ''))\n",
     ["legacy.py"], "output_changed", b"42 ", b"42"),
    # Each alternative is removable on its own, but removing both loses the
    # consumer's only available implementation.
    *[(b"try:\n    from legacy import calculate\n"
       b"except ModuleNotFoundError:\n    from backup import calculate\n"
       b"print(calculate())\n", removed, status, b"42", candidate)
      for removed, status, candidate in (
          (["legacy.py"], "pass", b"42"),
          (["backup.py"], "pass", b"42"),
          (["backup.py", "legacy.py"], "deletion_failed", None),
      )],
], ids=["unused", "required", "dynamic-discovery", "trailing-space",
        "fallback-legacy", "fallback-backup", "fallback-both"])
def test_deletion_trial_detects_real_consumer_dependencies(tmp_path, cli, consumer,
                                                           removed, status, baseline, candidate):
    import sys
    from hashlib import sha256
    from subprocess import CalledProcessError

    originals = {
        "canonical.py": b"def calculate():\n    return 42\n",
        "legacy.py": b"from canonical import calculate\n",
        "backup.py": b"from canonical import calculate\n",
        "consumer.py": consumer,
    }
    for name, data in originals.items():
        (tmp_path / name).write_bytes(data)
    roots, outputs, failures = [], [], []

    def observe(workspace, placements):
        roots.append(workspace)
        expected = set(originals) - (set(removed) if len(roots) == 2 else set())
        assert set(placements) == expected
        for name in originals:
            assert (workspace / name).is_file() == (name in expected)
        try:
            completed = cli.run_command_bytes(
                cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["consumer.py"]))),
                cwd=workspace, env=_isolated_environment(cli, workspace),
                stdin=b"", timeout=10, max_output_bytes=4096,
            )
        except CalledProcessError as exc:
            failures.append((exc.returncode, exc.stdout, exc.stderr))
            raise
        assert completed.returncode == 0 and completed.stderr == b""
        outputs.append(completed.stdout)
        return completed.stdout

    result = relocation_probe(tmp_path, {name: name for name in originals},
                              observe=observe, delete_files=removed)
    assert result["schema"] == "xprobe-deletion/1"
    assert result["status"] == status
    assert result["candidate_attempted"] is True
    assert result["error_type"] == ("CalledProcessError" if candidate is None else None)
    assert (result["candidate_sha256"] is None) == (candidate is None)
    assert (result["baseline_sha256"] == result["candidate_sha256"]) == (status == "pass")
    assert outputs[0] in (baseline + b"\n", baseline + b"\r\n")
    newline = outputs[0][len(baseline):]
    assert outputs == ([baseline + newline] if candidate is None else
                       [baseline + newline, candidate + newline])
    assert result["baseline_sha256"] == sha256(outputs[0]).hexdigest()
    assert result["candidate_sha256"] == (None if candidate is None else
                                          sha256(outputs[1]).hexdigest())
    if candidate is None:
        assert len(failures) == 1
        code, stdout, stderr = failures[0]
        assert code == 1 and stdout == b""
        assert b"ModuleNotFoundError" in stderr
        missing = b"backup" if "backup.py" in removed else b"legacy"
        assert b"No module named '" + missing + b"'" in stderr
    else:
        assert not failures
    assert result["baseline_snapshot_sha256"] != result["candidate_snapshot_sha256"]
    assert result["deleted_files"] == sorted(removed)
    assert result["deleted_definitions"] == {}
    assert result["mutation_plan"]["files_removed"] == len(removed)
    assert len(roots) == 2 and all(not root.exists() for root in roots)
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())


@pytest.mark.parametrize("consumer, status", [
    ("print(42)\n", "pass"),
    ("print(calculate())\n", "deletion_failed"),
    ("print('calculate' in globals())\n", "output_changed"),
])
@pytest.mark.parametrize("relative_level, import_clause", [
    (0, "calculate"),
    (1, "annotations"),
    (1, "annotations as calculate"),
    (2, "annotations"),
    (2, "annotations as calculate"),
])
def test_import_deletion_observes_real_consumer(tmp_path, cli, consumer, status,
                                                relative_level, import_clause):
    import sys

    # Python 3.12 treats unknown names in relative __future__ imports as invalid at compile time.
    # Use a valid feature spelling for the non-aliased controls on every supported version.
    binding = import_clause.split()[-1]
    consumer = consumer.replace("calculate", binding)
    entry = "consumer.py"
    originals = {
        "canonical.py": b"def calculate(): return 42\n",
        entry: ("from canonical import calculate\n" + consumer).encode(),
    }
    if relative_level:
        package = "pkg" if relative_level == 1 else "pkg/sub"
        entry = package + "/consumer.py"
        originals = {
            "pkg/__init__.py": b"",
            "pkg/__future__.py": b"def calculate(): return 42\nannotations = calculate\n",
            entry: (f"from {'.' * relative_level}__future__ import {import_clause}\n"
                    + consumer).encode(),
        }
        if relative_level == 2:
            originals["pkg/sub/__init__.py"] = b""
    for name, data in originals.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    roots = []

    def observe(workspace, placements):
        roots.append(workspace)
        args = (("-m", entry.removesuffix(".py").replace("/", "."))
                if relative_level else (str(placements[entry]),))
        return cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", *args)),
            cwd=workspace, env=_isolated_environment(cli, workspace),
            stdin=b"", timeout=10, max_output_bytes=4096,
        ).stdout

    result = relocation_probe(tmp_path, {name: name for name in originals},
                              observe=observe, python_import_deletions={entry: [binding]})
    assert result["status"] == status
    assert result["deleted_imports"] == {entry: [binding]}
    assert result["mutation_plan"]["contents_changed"] == 1
    assert result["mutation_plan"]["files_removed"] == 0
    assert result["candidate_attempted"] and len(roots) == 2
    assert all(not root.exists() for root in roots)
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())
    assert (result["candidate_sha256"] == result["baseline_sha256"]) == (status == "pass")
    if status == "deletion_failed":
        assert result["candidate_sha256"] is None
        assert result["error_type"] == "CalledProcessError"


def test_unused_import_deletion_observes_registration_side_effect(tmp_path, cli):
    """Equal stdout cannot establish that an import's side effect is redundant."""
    import sys

    originals = {
        "registration.py": b"from pathlib import Path\nPath('registered.txt').write_bytes(b'registered')\n",
        "entry.py": b"import registration\nprint(42)\n",
    }
    for name, data in originals.items():
        (tmp_path / name).write_bytes(data)
    observed = []

    def observe(workspace, placements):
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["entry.py"]))),
            cwd=workspace, env=_isolated_environment(cli, workspace),
            stdin=b"", timeout=10, max_output_bytes=4096,
        )
        marker = workspace / "registered.txt"
        state = (result.stdout, marker.read_bytes() if marker.is_file() else None)
        observed.append((workspace, state))
        return repr(state).encode("ascii")

    receipt = relocation_probe(tmp_path, {name: name for name in originals},
                               observe=observe, python_import_deletions={"entry.py": ["registration"]})
    assert receipt["status"] == "output_changed"
    assert receipt["candidate_attempted"] and receipt["error_type"] is None
    assert receipt["mutation_plan"]["contents_changed"] == 1
    assert receipt["baseline_sha256"] != receipt["candidate_sha256"]
    assert len(observed) == 2
    baseline_state, candidate_state = (state for _, state in observed)
    assert baseline_state[0] == candidate_state[0]
    assert baseline_state[0].splitlines() == [b"42"]
    assert (baseline_state[1], candidate_state[1]) == (b"registered", None)
    assert all(not workspace.exists() for workspace, _ in observed)
    assert not (tmp_path / "registered.txt").exists()
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())


@pytest.mark.parametrize("data, binding", [
    (b"import os, sys\n", "os"),
    (b"import os\nimport os.path\n", "os"),
    (b"from __future__ import annotations\n", "annotations"),
    (b"from __future__ import annotations as renamed\n", "renamed"),
    (b"from os import *\n", "path"),
    (b"if True:\n    import os\n", "os"),
    (b"import os; value = 1\n", "os"),
])
def test_import_deletion_rejects_unsupported_sites_before_observation(tmp_path, data, binding):
    path = tmp_path / "entry.py"
    path.write_bytes(data)
    with pytest.raises(ValueError):
        relocation_probe(tmp_path, {"entry.py": "entry.py"},
                         observe=lambda *_: pytest.fail("invalid plan ran"),
                         python_import_deletions={"entry.py": [binding]})
    assert path.read_bytes() == data


@pytest.mark.parametrize("data, options, reject", [
    (b'import os\n"not a module docstring"\n', {"python_import_deletions": {"entry.py": ["os"]}}, True),
    (b'def obsolete(): pass\r\n"not a module docstring"\r\n',
     {"python_deletions": {"entry.py": ["obsolete"]}}, True),
    (b'import os\n""\n', {"python_import_deletions": {"entry.py": ["os"]}}, True),
    (b'import os\ndef obsolete(): pass\n"not a module docstring"\n',
     {"python_import_deletions": {"entry.py": ["os"]},
      "python_deletions": {"entry.py": ["obsolete"]}}, True),
    (b'"real module docstring"\nimport os\nvalue = 42\n',
     {"python_import_deletions": {"entry.py": ["os"]}}, False),
    (b'import os\nvalue = 42\n"not a module docstring"\n',
     {"python_import_deletions": {"entry.py": ["os"]}}, False),
])
def test_statement_deletion_does_not_promote_module_docstring(tmp_path, options, data, reject):
    path = tmp_path / "entry.py"
    path.write_bytes(data)
    observed = []

    def observe(workspace, placements):
        namespace = {"__doc__": None}
        exec(compile(placements["entry.py"].read_bytes(), "entry.py", "exec"), namespace)
        observed.append((workspace, namespace["__doc__"]))
        return repr(namespace["__doc__"]).encode("utf-8")

    if reject:
        with pytest.raises(ValueError, match="deletion changes module docstring"):
            relocation_probe(tmp_path, {"entry.py": "entry.py"}, observe=observe, **options)
        assert observed == []
    else:
        result = relocation_probe(tmp_path, {"entry.py": "entry.py"}, observe=observe, **options)
        expected = "real module docstring" if data.startswith(b'"') else None
        assert result["status"] == "pass" and result["candidate_attempted"] is True
        assert result["mutation_plan"]["contents_changed"] == 1
        assert [doc for _, doc in observed] == [expected, expected]
        assert all(not root.exists() for root, _ in observed)
    assert path.read_bytes() == data


def test_import_deletion_reuses_statement_mutation_with_definition(tmp_path):
    path = tmp_path / "entry.py"
    original = b"import os.path as path\r\nfrom os import (\r\n    getcwd as cwd,\r\n)\r\ndef unused(): pass\r\nvalue = 42\r\n"
    path.write_bytes(original)
    seen = []

    def observe(root, placements):
        seen.append(placements["entry.py"].read_bytes())
        return b"same"

    result = relocation_probe(tmp_path, {"entry.py": "entry.py"}, observe=observe,
                              python_import_deletions={"entry.py": ["path", "cwd"]},
                              python_deletions={"entry.py": ["unused"]})
    assert result["status"] == "pass"
    assert result["deleted_imports"] == {"entry.py": ["cwd", "path"]}
    assert result["deleted_definitions"] == {"entry.py": ["unused"]}
    assert seen == [original, b"\r\n" * 5 + b"value = 42\r\n"]
    assert path.read_bytes() == original


@pytest.mark.parametrize("reverse", [False, True])
def test_batch_statement_deletion_preserves_unselected_bindings(tmp_path, reverse, monkeypatch):
    import ast
    import xprobe

    validations = []
    real_compile = compile

    def observe_compile(source, filename, mode, **kwargs):
        validations.append((filename, isinstance(source, ast.Module)))
        return real_compile(source, filename, mode, **kwargs)

    monkeypatch.setattr(xprobe, "compile", observe_compile, raising=False)
    names = [f"old_{i}" for i in range(128)]
    aliases = [f"unused_{i}" for i in range(128)]
    tail = b"import math as kept_math\r\nvalue = kept_math.isqrt(1764)\r\n"
    original = ("".join(f"import math as {alias}\r\ndef {name}(): return 1\r\n"
                        for name, alias in zip(names, aliases)).encode() + tail)
    path = tmp_path / "entry.py"
    path.write_bytes(original)
    seen = []

    def observe(root, placements):
        data = placements["entry.py"].read_bytes()
        namespace = {}
        exec(compile(data, "entry.py", "exec"), namespace)
        seen.append((root, data, namespace["value"]))
        return str(namespace["value"]).encode()

    result = relocation_probe(
        tmp_path, {"entry.py": "entry.py"}, observe=observe,
        python_deletions={"entry.py": names[::-1] if reverse else names},
        python_import_deletions={"entry.py": aliases[::-1] if reverse else aliases})
    assert result["status"] == "pass"
    assert result["candidate_attempted"] is True
    assert result["deleted_definitions"] == {"entry.py": sorted(names)}
    assert result["deleted_imports"] == {"entry.py": sorted(aliases)}
    assert result["mutation_plan"]["contents_changed"] == 1
    assert validations == [("<xprobe-deletion-source>", True),
                           ("<xprobe-deletion-candidate>", True)]
    assert [data for _, data, _ in seen] == [original, b"\r\n" * 256 + tail]
    assert [value for _, _, value in seen] == [42, 42]
    assert all(not root.exists() for root, _, _ in seen)
    assert path.read_bytes() == original


@pytest.mark.parametrize("data, definitions, imports, message", [
    (b"import os as x, sys as x\n", None, ["x"],
     "expected one top-level single-binding ordinary import: x"),
    (b"import os as x\nimport sys as x\n", None, ["x"],
     "expected one top-level single-binding ordinary import: x"),
    (b"def old(): pass\n", ["missing", "old"], ["missing"],
     "expected one top-level definition: missing"),
])
def test_indexed_deletion_preserves_rejection_order(tmp_path, data, definitions, imports, message):
    path = tmp_path / "entry.py"
    path.write_bytes(data)
    options = {"python_import_deletions": {"entry.py": imports}}
    if definitions is not None:
        options["python_deletions"] = {"entry.py": definitions}
    with pytest.raises(ValueError, match=message):
        relocation_probe(tmp_path, {"entry.py": "entry.py"},
                         observe=lambda *_: pytest.fail("invalid plan ran"), **options)
    assert path.read_bytes() == data


def test_delete_definitions_preserves_encoding_and_unrelated_ast(tmp_path):
    source_bytes = (
        b"# coding: latin-1\r\n"
        b"def deco(fn): return fn\r\n"
        b"@(\r\n    deco\r\n)\r\n"
        b"def old(): return '\xe9'\r\n"
        b"async def abandoned(): return 1\r\n"
        b"class OldClass: pass\r\n"
        b"def keep(): return '\xe9'\r\n"
    )
    path = tmp_path / "provider.py"
    path.write_bytes(source_bytes)
    seen = []

    def observe(root, placements):
        data = placements["provider.py"].read_bytes()
        seen.append(data)
        return b"same"

    result = relocation_probe(tmp_path, {"provider.py": "provider.py"}, observe=observe,
                              python_deletions={"provider.py": ["old", "abandoned", "OldClass"]})
    assert result["status"] == "pass"
    assert result["deleted_definitions"] == {"provider.py": ["OldClass", "abandoned", "old"]}
    assert seen[0] == source_bytes == path.read_bytes()
    assert seen[1] == (b"# coding: latin-1\r\ndef deco(fn): return fn\r\n"
                       + b"\r\n" * 6 + b"def keep(): return '\xe9'\r\n")


@pytest.mark.parametrize("data", [
    b"def old():\n    nonlocal missing\n",
    b"def old(): pass\nreturn 1\n",
    b"def old(a, a): pass\n",
    b"def old():\n    break\n",
])
def test_compiler_invalid_definition_deletion_is_not_a_pass(tmp_path, data):
    path = tmp_path / "provider.py"
    path.write_bytes(data)
    with pytest.raises(SyntaxError):
        compile(data, "provider.py", "exec", dont_inherit=True)
    calls = []
    with pytest.raises(ValueError, match="deletion source does not compile"):
        relocation_probe(tmp_path, {"provider.py": "provider.py"},
                         observe=lambda *_: calls.append(True) or b"unrelated output",
                         python_deletions={"provider.py": ["old"]})
    assert not calls
    assert path.read_bytes() == data


def test_definition_deletion_exposes_hidden_reference_and_output_change(tmp_path):
    provider = tmp_path / "provider.py"
    provider.write_text("def old(): return 42\ndef keep(): return 7\n")
    files = {"provider.py": "provider.py"}

    def observe(root, placements):
        namespace = {}
        exec(compile(placements["provider.py"].read_bytes(), "provider.py", "exec"), namespace)
        return str(namespace["old"]()).encode()

    result = relocation_probe(tmp_path, files, observe=observe,
                              python_deletions={"provider.py": ["old"]})
    assert result["status"] == "deletion_failed"
    assert result["error_type"] == "KeyError"
    result = relocation_probe(tmp_path, files, observe=lambda root, p: p["provider.py"].read_bytes(),
                              python_deletions={"provider.py": ["old"]})
    assert result["status"] == "output_changed"
    assert result["baseline_sha256"] != result["candidate_sha256"]


@pytest.mark.parametrize("options", [
    {"delete_files": []}, {"delete_files": "legacy.py"},
    {"delete_files": ["unknown.py"]}, {"delete_files": ["legacy.py", "legacy.py"]},
    {"delete_files": ["legacy.py", "keep.py"]},
    {"delete_files": ["legacy.py"], "python_renames": {"keep.py": {"keep": "new"}}},
    {"python_deletions": {}}, {"python_deletions": {"unknown.py": ["old"]}},
    {"python_deletions": {"legacy.py": []}}, {"python_deletions": {"legacy.py": ["missing"]}},
    {"python_deletions": {"legacy.py": ["old", "old"]}},
    {"delete_files": ["legacy.py"], "python_deletions": {"legacy.py": ["old"]}},
    {"python_import_deletions": {}},
    {"python_import_deletions": {"legacy.py": None}},
    {"python_import_deletions": {"legacy.py": []}},
    {"python_import_deletions": {"unknown.py": ["name"]}},
    {"delete_files": ["legacy.py"], "python_import_deletions": {"legacy.py": ["name"]}},
])
def test_bad_deletion_manifest(tmp_path, options):
    (tmp_path / "legacy.py").write_text("def old(): pass\n")
    (tmp_path / "keep.py").write_text("def keep(): pass\n")
    with pytest.raises(ValueError):
        relocation_probe(tmp_path, {"legacy.py": "legacy.py", "keep.py": "keep.py"},
                         observe=lambda *_: pytest.fail("invalid plan ran"), **options)


def test_deletion_rejects_relocation_and_ambiguous_definitions(tmp_path):
    (tmp_path / "legacy.py").write_text("def old(): pass\ndef old(): pass\n")
    (tmp_path / "keep.py").write_text("def keep(): pass\n")
    with pytest.raises(ValueError, match="identity layout"):
        relocation_probe(tmp_path, {"legacy.py": "moved.py", "keep.py": "keep.py"},
                         observe=lambda *_: b"", delete_files=["legacy.py"])
    with pytest.raises(ValueError, match="one top-level"):
        relocation_probe(tmp_path, {"legacy.py": "legacy.py"},
                         observe=lambda *_: b"", python_deletions={"legacy.py": ["old"]})


def test_deletion_baseline_failure_is_inconclusive(tmp_path):
    (tmp_path / "legacy.py").write_bytes(b"legacy")
    (tmp_path / "keep.py").write_bytes(b"keep")
    calls = []

    def observe(root, placements):
        calls.append(root)
        raise RuntimeError("private detail")

    result = relocation_probe(tmp_path, {"legacy.py": "legacy.py", "keep.py": "keep.py"},
                              observe=observe, delete_files=["legacy.py"])
    assert result["status"] == "baseline_failed"
    assert result["candidate_sha256"] is None
    assert result["deleted_files"] == ["legacy.py"]
    assert len(calls) == 1 and not calls[0].exists()
    assert "private detail" not in str(result)


def test_scope_inventory_classifies_shadowed_and_closed_over_bindings():
    from xprobe import python_scope_bindings

    data = b"""value = 5
def outer(parameter):
    value = parameter
    def inner():
        nonlocal value
        global external
        value += 1
        return value + external
    return inner
def other():
    value = 9
    return value
"""
    rows = python_scope_bindings(data)
    assert rows == python_scope_bindings(data)
    by_name = {row["name"]: row for row in rows}
    def flags(row, name):
        return set(next(symbol["flags"] for symbol in row["symbols"]
                        if symbol["name"] == name))
    assert {"local", "assigned"} <= flags(by_name["outer"], "value")
    assert {"parameter", "local"} <= flags(by_name["outer"], "parameter")
    assert {"nonlocal", "free"} <= flags(by_name["inner"], "value")
    assert {"global", "declared_global"} <= flags(by_name["inner"], "external")
    assert {"local", "assigned"} <= flags(by_name["other"], "value")
    assert by_name["inner"]["parent"] == by_name["outer"]["id"]
    assert len({row["id"] for row in rows}) == len(rows)
    with pytest.raises(ValueError, match="bounds"):
        python_scope_bindings(data, max_scopes=1)
    with pytest.raises(ValueError, match="bounds"):
        python_scope_bindings(data, max_symbols=1)
    with pytest.raises(ValueError, match="max_bytes"):
        python_scope_bindings(data, max_bytes=1)


def test_scoped_rename_leaves_other_bindings_attributes_and_literals():
    from xprobe import rename_python_names

    data = ("# coding: latin-1\r\nold = 100\r\n"
            "def first(box, default=old):\r\n"
            "    old = 1\r\n"
            "    café = old; return café + old + box.old, 'old'\r\n"
            "def second():\r\n    old = 2\r\n    return old\r\n").encode("latin-1")
    expected = data.replace(b"    old = 1", b"    probe_local = 1").replace(
        b"caf\xe9 = old; return caf\xe9 + old + box.old",
        b"caf\xe9 = probe_local; return caf\xe9 + probe_local + box.old")
    assert rename_python_names(data, {"old": "probe_local"}, scope="first") == expected


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "latin-1"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_scoped_rename_many_names_on_unicode_line(encoding, newline):
    from xprobe import rename_python_names

    literal = repr("café old other" if encoding == "latin-1" else "日本語😀 old other")
    cookie = "latin-1" if encoding == "latin-1" else "utf-8"

    def source(first, second):
        return newline.join([
            "# coding: " + cookie,
            "old = 7",
            "def f():",
            f"    {first} = 42; {second} = 3",
            f"    return ({literal}, " + (f"{first}, {second}, " * 512) + literal + ")",
            "def g(): return old",
        ]).encode(encoding)

    original = source("old", "other")
    expected = source("probe_local", "probe_other")
    result = rename_python_names(original, {"old": "probe_local", "other": "probe_other"}, scope="f")
    assert result == expected
    before, after = {}, {}
    exec(compile(original, "before.py", "exec"), before)
    exec(compile(result, "after.py", "exec"), after)
    assert before["f"]() == after["f"]() == (
        ("café old other" if encoding == "latin-1" else "日本語😀 old other",)
        + (42, 3) * 512
        + ("café old other" if encoding == "latin-1" else "日本語😀 old other",)
    )
    assert before["g"]() == after["g"]() == 7


@pytest.mark.parametrize("data, scope", [
    (b"def f(old): return old\n", "f"),
    (b"old = 1\ndef f():\n global old\n old += 1\n", "f"),
    (b"def f():\n import os as old\n return old\n", "f"),
    (b"def f():\n old = 1\n def g(): return old\n return g()\n", "f"),
    (b"def f():\n old = 1\n return [old for old in range(3)]\n", "f"),
    (b"def f():\n try: pass\n except Exception as old: pass\n", "f"),
    (b"def f(obj):\n match obj:\n  case {'x': old}: return old\n", "f"),
    (b"def f():\n old = 1\n x: old = 2\n return old\n", "f"),
    (b"def f():\n old = 1\n return old\n def g(): pass\n", "f"),
    (b"def f():\n old = 1\n return old\ndef f(): pass\n", "f"),
    (b"def f():\n old = 1\n return old\n", "missing"),
    (b"def f():\n old = 1\n new = 2\n return old + new\n", "f"),
])
def test_scoped_rename_rejects_unresolved_or_unsupported_bindings(data, scope):
    from xprobe import rename_python_names

    with pytest.raises(ValueError):
        rename_python_names(data, {"old": "new"}, scope=scope)


def test_scoped_relocation_probes_behavior_and_stale_dynamic_name(tmp_path, cli):
    import sys
    path = tmp_path / "tool.py"
    source = b"def f():\n old = 42\n return old\ndef g():\n old = 7\n return old\nprint(f(), g())\n"
    path.write_bytes(source)

    def observe(workspace, placements):
        return cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["tool.py"]))),
            cwd=workspace, env=_isolated_environment(cli, workspace),
            stdin=b"", timeout=10, max_output_bytes=4096,
        ).stdout

    options = {"python_renames": {"tool.py": {"old": "probe_local"}},
               "python_rename_scopes": {"tool.py": "f"}}
    layout = {"tool.py": "moved.py"}
    report = relocation_probe(tmp_path, layout, observe=observe, **options)
    assert report["status"] == "pass"
    assert report["rename_scopes"] == {"tool.py": "f"}
    assert path.read_bytes() == source
    hidden = source.replace(b" return old\ndef g", b" return locals()['old']\ndef g")
    path.write_bytes(hidden)
    report = relocation_probe(tmp_path, layout, observe=observe, **options)
    assert report["status"] == "relocated_failed"
    assert report["error_type"] == "CalledProcessError"
    assert path.read_bytes() == hidden
    with pytest.raises(ValueError, match="python_rename_scopes"):
        relocation_probe(tmp_path, layout, observe=observe,
                         python_rename_scopes={"tool.py": "f"})


@pytest.mark.parametrize("case, paths, contents, removed", [
    ("root-only", 0, 0, 0),
    ("path-only", 1, 0, 0),
    ("name-only", 0, 1, 0),
    ("combined", 1, 1, 0),
    ("delete-file", 0, 0, 1),
    ("delete-definition", 0, 1, 0),
])
def test_mutation_receipt_counts_prepared_snapshot(tmp_path, case, paths, contents, removed):
    original = b"def old(): return 42\n"
    (tmp_path / "tool.py").write_bytes(original)
    (tmp_path / "extra.txt").write_bytes(b"extra")
    layout = {"tool.py": "tool.py", "extra.txt": "extra.txt"}
    options = {}
    if case in ("path-only", "combined"):
        layout["tool.py"] = "moved/tool.py"
    if case in ("name-only", "combined"):
        options["python_renames"] = {"tool.py": {"old": "new_name"}}
    if case == "delete-file":
        options["delete_files"] = ["extra.txt"]
    if case == "delete-definition":
        options["python_deletions"] = {"tool.py": ["old"]}
    calls = []

    def observe(workspace, placements):
        path = placements["tool.py"]
        calls.append((workspace, path.read_bytes(), len(placements),
                      path.relative_to(workspace).as_posix()))
        if len(calls) == 1:
            # A trusted observer can reuse or clear its original configuration.
            # This must not change the already prepared candidate or its receipt.
            layout.clear()
            for value in options.values():
                value.clear()
        return b"same"

    report = relocation_probe(tmp_path, layout, observe=observe, **options)
    assert report["status"] == "pass"
    assert report["files"] == 2
    assert report["candidate_attempted"] is True
    if case in ("name-only", "combined"):
        assert report["renamed_files"] == report["rename_rules"] == 1
    if case == "delete-file":
        assert report["deleted_files"] == ["extra.txt"]
    if case == "delete-definition":
        assert report["deleted_definitions"] == {"tool.py": ["old"]}
    assert report["mutation_plan"] == {
        "workspace_root_changed": True, "relative_paths_changed": paths,
        "contents_changed": contents, "files_removed": removed,
    }
    assert len(calls) == 2 and calls[0][0] != calls[1][0]
    assert (calls[0][1] != calls[1][1]) == bool(contents)
    assert calls[0][2] - calls[1][2] == removed
    assert calls[0][3] == "tool.py"
    assert calls[1][3] == ("moved/tool.py" if paths else "tool.py")
    assert not any(root.exists() for root, _, _, _ in calls)
    assert (tmp_path / "tool.py").read_bytes() == original
    assert (tmp_path / "extra.txt").read_bytes() == b"extra"


def test_mutation_receipt_does_not_claim_candidate_after_baseline_failure(tmp_path):
    source(tmp_path)
    calls = []

    def observe(root, placements):
        calls.append(root)
        raise RuntimeError("baseline failed")

    report = relocation_probe(tmp_path, {"scripts/tool.py": "moved.py"}, observe=observe)
    assert report["status"] == "baseline_failed"
    assert report["mutation_plan"]["relative_paths_changed"] == 1
    assert report["candidate_attempted"] is False
    assert report["relocated_sha256"] is None
    assert len(calls) == 1 and not calls[0].exists()

def test_seeded_relocation_factor_cases_exercise_coordinated_real_source(tmp_path, cli):
    import sys
    from xprobe import relocation_factor_cases
    originals = {
        "provider.py": b"def calculate(): return 42\n",
        "caller.py": (b"import provider\nfrom pathlib import Path\nimport sys\n"
                      b"print(provider.calculate())\n"
                      b"print(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"),
        "input.txt": b"payload",
    }
    for name, data in originals.items():
        (tmp_path / name).write_bytes(data)
    factors = ["module", "function", "asset"]
    plan = relocation_factor_cases(factors, seed=42, max_order=3, combination_count=4)
    assert plan == relocation_factor_cases(list(reversed(factors)), seed=42,
                                          max_order=3, combination_count=4)
    assert plan["candidate_total"] == plan["selected_count"] == 7
    assert plan["all_candidates_selected"]
    assert all(len(case["factors"]) == 1 for case in plan["cases"][:3])
    sample = relocation_factor_cases(factors, seed=42, max_order=3, combination_count=1)
    assert sample["cases"] == plan["cases"][:4]
    assert not sample["all_candidates_selected"]
    assert sample["selected_count"] == 4

    def observe(workspace, placements):
        asset = placements["input.txt"].relative_to(workspace).as_posix()
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["caller.py"]), asset)),
            cwd=workspace, env=_isolated_environment(cli, workspace),
            stdin=b"", timeout=10, max_output_bytes=4096)
        return result.stdout

    def run(case):
        selected = case["factors"]
        files = {name: name for name in originals}
        names = {}
        if "module" in selected:
            files["provider.py"] = "probe_module.py"
            names.setdefault("caller.py", {})["provider"] = "probe_module"
        if "function" in selected:
            for name in ("provider.py", "caller.py"):
                names.setdefault(name, {})["calculate"] = "probe_fn"
        if "asset" in selected:
            files["input.txt"] = "assets/input.txt"
        return relocation_probe(tmp_path, files, observe=observe, python_renames=names or None)

    for case in plan["cases"]:
        report = run(case)
        assert report["status"] == "pass", (case, report)
        assert report["candidate_attempted"]
        assert report["mutation_plan"]["relative_paths_changed"] == (
            int("module" in case["factors"]) + int("asset" in case["factors"]))
        assert report["mutation_plan"]["contents_changed"] == (
            2 if "function" in case["factors"] else int("module" in case["factors"]))
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())

    # The caller, not the observer, must consume the asset. An undeclared
    # fixed relative path works at baseline but breaks only asset-changing trials.
    faults = (
        (b"print(getattr(provider, 'calculate')())\n", {"function"}),
        (b"print(Path('input.txt').read_text(encoding='utf-8'))\n", {"asset"}),
        (b"print(getattr(provider, 'calculate')())\n"
         b"print(Path('input.txt').read_text(encoding='utf-8'))\n", {"function", "asset"}),
    )
    for suffix, broken_factors in faults:
        faulty = originals["caller.py"] + suffix
        (tmp_path / "caller.py").write_bytes(faulty)
        for case in plan["cases"]:
            report = run(case)
            expected = "relocated_failed" if broken_factors.intersection(case["factors"]) else "pass"
            assert report["status"] == expected, (case, report)
            assert report["baseline_sha256"] is not None
            assert report["candidate_attempted"]
        assert (tmp_path / "caller.py").read_bytes() == faulty

    # A successful process that exposes the changed layout is different from
    # an execution failure. Do not normalize the path away in this observer.
    (tmp_path / "caller.py").write_bytes(originals["caller.py"] + b"print(sys.argv[1])\n")
    for case in plan["cases"]:
        report = run(case)
        expected = "output_changed" if "asset" in case["factors"] else "pass"
        assert report["status"] == expected, (case, report)
        assert report["candidate_attempted"]

    (tmp_path / "caller.py").write_bytes(originals["caller.py"] + b"raise RuntimeError('baseline')\n")
    report = run(plan["cases"][0])
    assert report["status"] == "baseline_failed"
    assert not report["candidate_attempted"]
    assert (tmp_path / "provider.py").read_bytes() == originals["provider.py"]
    assert (tmp_path / "input.txt").read_bytes() == originals["input.txt"]
    assert not (tmp_path / "probe_module.py").exists()
    assert not (tmp_path / "assets").exists()


@pytest.mark.parametrize("max_order,total", [(1, 12), (2, 78), (12, 4095)])
def test_single_factor_plan_does_not_enumerate_unselected_combinations(monkeypatch, max_order, total):
    import hashlib
    import itertools
    from xprobe import relocation_factor_cases

    def unexpected(*args, **kwargs):
        pytest.fail("zero combination budget must not enumerate or hash combinations")

    ids = [f"f{i:02}" for i in range(12)]
    with monkeypatch.context() as patch:
        patch.setattr(itertools, "combinations", unexpected)
        patch.setattr(hashlib, "sha256", unexpected)
        plan = relocation_factor_cases(list(reversed(ids)), seed=42,
                                       max_order=max_order, combination_count=0)
    assert plan["candidate_total"] == total
    assert plan["selected_count"] == 12
    assert plan["all_candidates_selected"] is (total == 12)
    assert plan["cases"] == [{"id": name, "factors": [name]} for name in ids]


@pytest.mark.parametrize("seed", [-2**63, 578, 2**63 - 1])
def test_relocation_factor_sparse_rank_matches_complete_order(seed):
    import hashlib
    import itertools
    import json
    from xprobe import relocation_factor_cases

    ids = [f"f{i:02}" for i in range(12)]
    # Independent full-sort oracle, including the documented hash tie-break.
    groups = [group for size in range(2, 13)
              for group in itertools.combinations(ids, size)]
    ranked = sorted(groups, key=lambda group: (
        hashlib.sha256(json.dumps([seed, *group], separators=(",", ":"))
                       .encode("ascii")).digest(), group))
    for budget in (1, 32, 510, 511, 4095):
        plan = relocation_factor_cases(ids[::-1], seed=seed, max_order=12,
                                       combination_count=budget)
        expected = [(name,) for name in ids] + ranked[:budget]
        assert plan["cases"] == [{"id": "+".join(group), "factors": list(group)}
                                 for group in expected]
        assert plan["candidate_total"] == 4095
        assert plan["selected_count"] == len(expected)
        assert plan["all_candidates_selected"] is (budget >= len(ranked))


@pytest.mark.parametrize("ids, options", [
    ([], {}), (["a", "a"], {}), (["a+b"], {}), (["a"], {"seed": True}),
    (["a"], {"seed": 2**63}), (["a"], {"max_order": 0}),
    (["a"], {"combination_count": -1}), (["a"], {"combination_count": True}),
])
def test_relocation_factor_plan_rejects_invalid_declarations(ids, options):
    from xprobe import relocation_factor_cases

    with pytest.raises(ValueError):
        relocation_factor_cases(ids, **options)

@pytest.mark.parametrize("fault", [None, "environment", "cwd"])
def test_environment_key_factor_with_real_process_and_path(tmp_path, fault, cli, monkeypatch):
    import sys
    from hashlib import sha256
    from xprobe import relocation_factor_cases
    old_key, new_key = "XPROBE_ENV_ORIGINAL", "XPROBE_ENV_MUTATED"
    for key in (old_key, new_key, "XPROBE_UNDECLARED"):
        monkeypatch.setenv(key, "ambient")
    # The argument is the explicit contract. A literal old key is an
    # injected violation, not a change to the caller's public arguments.
    access = repr(old_key) if fault == "environment" else "sys.argv[1]"
    asset_access = repr("payload.txt") if fault == "cwd" else "sys.argv[2]"
    data = (
        "import os, sys\nfrom pathlib import Path\n"
        "if 'XPROBE_UNDECLARED' in os.environ: sys.exit(75)\n"
        "try:\n"
        f"    value = os.environ[{access}]\n"
        "except KeyError:\n"
        "    sys.exit(73)\n"
        "try:\n"
        f"    asset = Path({asset_access}).read_text(encoding='utf-8')\n"
        "except FileNotFoundError:\n"
        "    sys.exit(74)\n"
        "print(value, asset)\n"
    ).encode("ascii")
    original = tmp_path / "entry.py"
    original.write_bytes(data)
    payload = tmp_path / "payload.txt"
    payload.write_bytes(b"asset")
    plan = relocation_factor_cases(["environment", "path", "cwd"], seed=42,
                                   max_order=3, combination_count=4)
    assert plan["candidate_total"] == plan["selected_count"] == 7
    assert plan["all_candidates_selected"]
    for case in plan["cases"]:
        factors = case["factors"]
        calls = []
        roots = []

        def observe(workspace, placements):
            candidate = bool(roots)
            roots.append(workspace)
            key = new_key if candidate and "environment" in factors else old_key
            env = _isolated_environment(cli, workspace, **{key: "payload"})
            assert (old_key in env, new_key in env) == (key == old_key, key == new_key)
            cwd = workspace
            if candidate and "cwd" in factors:
                cwd = workspace / "other cwd"
                cwd.mkdir()
            result = cli.run_command_bytes(
                cli.Command((sys.executable, "-E", "-s", "-S", "-B",
                             str(placements["entry.py"]), key, str(placements["payload.txt"]))),
                cwd=cwd, env=env, stdin=b"", timeout=10,
                max_output_bytes=4096, allowed_codes=(0, 73, 74),
            )
            calls.append((key, result.returncode, result.stdout, result.stderr,
                          cwd.relative_to(workspace).as_posix()))
            if result.returncode == 73:
                raise KeyError(key)
            if result.returncode == 74:
                raise FileNotFoundError("payload.txt")
            return result.stdout

        destination = "moved/entry.py" if "path" in factors else "entry.py"
        report = relocation_probe(tmp_path, {"entry.py": destination, "payload.txt": "payload.txt"},
                                  observe=observe)
        # An expected exit code, not just any execution error, identifies
        # the injected stale-key failure. Output newline follows the OS.
        baseline = calls[0][2]
        assert baseline in (b"payload asset\n", b"payload asset\r\n")
        assert calls[0] == (old_key, 0, baseline, b"", ".")
        assert report["baseline_sha256"] == sha256(baseline).hexdigest()
        assert len(calls) == 2 and report["candidate_attempted"]
        candidate_key = new_key if "environment" in factors else old_key
        broken = fault in factors
        code = {"environment": 73, "cwd": 74}[fault] if broken else 0
        assert calls[1] == (candidate_key, code, b"" if broken else baseline, b"",
                            "other cwd" if "cwd" in factors else ".")
        assert report["status"] == ("relocated_failed" if broken else "pass"), report
        assert report["error_type"] == {0: None, 73: "KeyError", 74: "FileNotFoundError"}[code]
        assert report["mutation_plan"]["relative_paths_changed"] == int("path" in factors)
        assert report["mutation_plan"]["contents_changed"] == 0
        assert original.read_bytes() == data
        assert payload.read_bytes() == b"asset"
        assert all(not root.exists() for root in roots)
    assert not (tmp_path / "moved").exists()
    assert not (tmp_path / "other cwd").exists()
    assert all(os.environ[key] == "ambient" for key in (old_key, new_key, "XPROBE_UNDECLARED"))


@pytest.mark.parametrize("layout", ["undeclared", "coordinated", "split", "bytecode-only"])
def test_real_process_stages_only_declared_import_dependencies(tmp_path, layout, cli):
    import py_compile
    import sys
    from hashlib import sha256

    entry = (
        b"import sys\n"
        b"try:\n"
        b"    from probe_hidden_dependency import payload\n"
        b"except ModuleNotFoundError as exc:\n"
        b"    if exc.name != 'probe_hidden_dependency': raise\n"
        b"    sys.exit(73)\n"
        b"print(payload)\n"
    )
    source_name = "probe_hidden_dependency.py"
    cache_name = "probe_hidden_dependency.pyc"
    # A real sourceless cache can satisfy imports despite -B (which only
    # disables bytecode writes). Its distinct payload proves which file ran.
    seed = tmp_path / "stale_source.py"
    seed.write_bytes(b"payload = 'cached payload'\n")
    cache = tmp_path / cache_name
    py_compile.compile(str(seed), cfile=str(cache), dfile=source_name, doraise=True)
    seed.unlink()
    originals = {"entry.py": entry, source_name: b"payload = 'declared payload'\n",
                 cache_name: cache.read_bytes()}
    for name, data in originals.items():
        if name != cache_name:
            (tmp_path / name).write_bytes(data)
    files = {"entry.py": "moved/entry.py"}
    if layout in ("coordinated", "split"):
        files[source_name] = "moved/" + source_name if layout == "coordinated" else source_name
    elif layout == "bytecode-only":
        files[cache_name] = "moved/" + cache_name
    calls = []
    roots = []

    def observe(workspace, placements):
        roots.append(workspace)
        staged = {p.relative_to(workspace).as_posix()
                  for p in workspace.rglob("*") if p.is_file()}
        assert staged == {p.relative_to(workspace).as_posix()
                          for p in placements.values()}
        # The original source and bytecode are not importable via an ambient
        # PYTHONPATH. Only the declared layout may satisfy the child import.
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B",
                         str(placements["entry.py"]))),
            cwd=workspace, env=_isolated_environment(cli, workspace, PYTHONPATH=str(tmp_path)),
            stdin=b"", timeout=10, max_output_bytes=4096, allowed_codes=(0, 73),
        )
        calls.append((result.returncode, result.stdout, result.stderr))
        assert {p.relative_to(workspace).as_posix()
                for p in workspace.rglob("*") if p.is_file()} == staged
        if result.returncode == 73:
            raise ModuleNotFoundError("probe_hidden_dependency")
        return result.stdout

    report = relocation_probe(tmp_path, files, observe=observe)
    expected = {
        "undeclared": ("baseline_failed", 1, 1),
        "coordinated": ("pass", 2, 2),
        "split": ("relocated_failed", 2, 1),
        "bytecode-only": ("pass", 2, 2),
    }
    status, attempts, moved = expected[layout]
    assert report["status"] == status, report
    assert report["candidate_attempted"] is (attempts == 2)
    assert report["mutation_plan"]["relative_paths_changed"] == moved
    assert len(calls) == len(roots) == attempts
    if layout == "undeclared":
        assert calls == [(73, b"", b"")]
        assert report["baseline_sha256"] is None
    else:
        payload = b"cached payload" if layout == "bytecode-only" else b"declared payload"
        baseline = calls[0][1]
        assert baseline in (payload + b"\n", payload + b"\r\n")
        assert calls[0] == (0, baseline, b"")
        assert report["baseline_sha256"] == sha256(baseline).hexdigest()
        assert calls[1] == ((0, baseline, b"") if status == "pass" else (73, b"", b""))
    assert report["error_type"] == (None if status == "pass" else "ModuleNotFoundError")
    assert report["relocated_sha256"] == (report["baseline_sha256"] if status == "pass" else None)
    assert all(not root.exists() for root in roots)
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())
    assert not (tmp_path / "moved").exists()


def test_ast_mutation_catalog_preserves_postorder_and_single_site_contract():
    import ast

    source = '''"""module doc"""
def f(a):
    """function doc"""
    if __name__ == "__main__":
        return 0
    if not (a == "日本語"):
        return 1
    return ""
'''
    replacements = [
        ('"function doc"', '"function doX"'),
        ("return 0", "return 1"),
        ('"日本語"', '"日本X"'),
        ('a == "日本語"', 'a != "日本語"'),
        ('not (a == "日本語")', '(a == "日本語")'),
        ("        return 1\n", "        return 2\n"),
        ('return ""', 'return "X"'),
    ]
    result = python_ast_mutation_catalog(source)
    kinds = ["constant", "return", "constant", "compare", "not", "return", "constant"]
    assert result["schema"] == "xprobe.python-ast-mutations/1"
    assert result["kinds"] == kinds and result["equivalent"] == 0
    assert [row["name"] for row in result["mutants"]] == [
        f"{kind}-{i}" for i, kind in enumerate(kinds)]
    assert [row["index"] for row in result["mutants"]] == list(range(len(kinds)))
    for row, (before, after) in zip(result["mutants"], replacements):
        compile(row["source"], "<positive>", "exec", dont_inherit=True)
        assert ast.dump(ast.parse(row["source"])) == ast.dump(ast.parse(source.replace(before, after, 1)))
    assert result == python_ast_mutation_catalog(source)


def test_ast_mutation_catalog_folds_guard_exclusion_into_postorder(monkeypatch):
    import ast
    from types import SimpleNamespace

    import xprobe

    # The protected literal is reached through both scalar and list fields.
    # Unprotected siblings and descendants must still generate their faults.
    source = ("if " + "not " * 128 + '(a == "__main__"):\n    pass\n'
              'if not (a == ["__main__", b == "inside"]):\n    pass\n'
              'if not (b == "ok"):\n    pass\n')
    expected = python_ast_mutation_catalog(source)
    assert expected["kinds"] == ["constant", "compare", "constant", "compare", "not"]
    assert expected["equivalent"] == 0

    def repeated_walk(node):
        pytest.fail("guard discovery must reuse the postorder traversal")

    # Replace only the provider's ast binding, not stdlib AST internals.
    monkeypatch.setattr(xprobe, "ast", SimpleNamespace(**{**vars(ast), "walk": repeated_walk}))
    assert python_ast_mutation_catalog(source) == expected


def test_ast_mutation_catalog_exact_fault_rules_and_limits():
    import ast

    source = "def f(a, b):\n    return a is b\n"
    result = python_ast_mutation_catalog(source)
    assert result["kinds"] == ["compare"]
    assert ast.dump(ast.parse(result["mutants"][0]["source"])) == ast.dump(
        ast.parse(source.replace(" is ", " is not ")))
    assert python_ast_mutation_catalog('"""only module doc"""\n')["mutants"] == []
    assert python_ast_mutation_catalog("def f():\n    return True\n")["mutants"][0]["source"].endswith("return 2\n")
    assert python_ast_mutation_catalog("if not __name__ == '__main__':\n    pass\n")["kinds"] == []
    for kwargs in ({"max_bytes": 1}, {"max_candidates": 1}, {"max_output_bytes": 1}):
        with pytest.raises(ValueError, match="limit"):
            python_ast_mutation_catalog('a = "X"\nb = "Y"\n', **kwargs)
    with pytest.raises(SyntaxError):
        python_ast_mutation_catalog("def :")


@pytest.mark.parametrize("source", [
    "return 1\n",
    "def f(a, a):\n    return 1\n",
    "def f():\n    nonlocal missing\n    return 1\n",
    "break\n",
])
def test_ast_mutation_catalog_rejects_compiler_invalid_source(source):
    import ast

    ast.parse(source)
    with pytest.raises(SyntaxError):
        python_ast_mutation_catalog(source)


def test_ast_mutation_catalog_rejects_compiler_invalid_candidate():
    source = 'match value:\n    case {"a": _, "X": _}:\n        pass\n'
    compile(source, "<source>", "exec", dont_inherit=True)
    with pytest.raises(ValueError, match="constant-0 does not compile"):
        python_ast_mutation_catalog(source)


@pytest.mark.parametrize("value", [1, 3], ids=["lost-mutation", "different-mutation"])
def test_ast_mutation_catalog_rejects_compilable_unparser_drift(monkeypatch, value):
    import ast

    source = "def f():\n    return 1\n"
    # The intended candidate returns 2. Both replacement texts compile, but
    # neither represents that candidate (1 loses it, 3 introduces another).
    drift = f"def f():\n    return {value}\n"
    compile(drift, "<drift>", "exec", dont_inherit=True)
    monkeypatch.setattr(ast, "unparse", lambda tree: drift)
    with pytest.raises(ValueError, match="return-0 changed AST during unparsing"):
        python_ast_mutation_catalog(source)


@pytest.mark.parametrize("source_available", [True, False], ids=["source-cache", "bytecode-only"])
def test_remove_declared_bytecode_cache_from_real_xprobe(tmp_path, cli, source_available):
    import importlib.util
    import py_compile
    import sys

    # Compile the actual single-file provider, not a synthetic substitute.
    # A source-backed cache is optional; an adjacent sourceless .pyc is a
    # required distribution input and must not be mistaken for dead cache.
    provider = tmp_path / "provider.py"
    source_bytes = Path(__file__).resolve().parents[1].joinpath("xprobe.py").read_bytes()
    provider.write_bytes(source_bytes)
    entry = tmp_path / "entry.py"
    entry.write_bytes(
        b"from provider import rename_python_names\n"
        b"assert rename_python_names(b'old = 42\\n', {'old': 'new'}) == b'new = 42\\n'\n"
        b"print(42)\n"
    )
    cache = (Path(importlib.util.cache_from_source(str(provider)))
             if source_available else tmp_path / "provider.pyc")
    cache.parent.mkdir(parents=True, exist_ok=True)
    py_compile.compile(str(provider), cfile=str(cache), doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    cache_name = cache.relative_to(tmp_path).as_posix()
    files = {name: name for name in ("entry.py", cache_name)}
    if source_available:
        files["provider.py"] = "provider.py"
    original_cache = cache.read_bytes()
    original_entry = entry.read_bytes()
    roots, observations = [], []

    def observe(workspace, placements):
        roots.append(workspace)
        present = cache_name in placements
        assert (workspace / cache_name).is_file() == present
        assert (workspace / "provider.py").is_file() == source_available
        assert sorted(path.relative_to(workspace).as_posix()
                      for path in workspace.rglob("*.pyc")) == ([cache_name] if present else [])
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B", str(placements["entry.py"]))),
            cwd=workspace, env=_isolated_environment(cli, workspace, PYTHONPATH=str(tmp_path)),
            stdin=b"", timeout=20, max_output_bytes=16384, allowed_codes=(0, 1),
        )
        observations.append((present, result.returncode, result.stdout, result.stderr))
        # -B prohibits regeneration; the removed input must stay absent.
        assert sorted(path.relative_to(workspace).as_posix()
                      for path in workspace.rglob("*.pyc")) == ([cache_name] if present else [])
        if result.returncode:
            raise RuntimeError("child import failed")
        return result.stdout

    report = relocation_probe(tmp_path, files, observe=observe, delete_files=[cache_name])
    assert report["schema"] == "xprobe-deletion/1"
    assert report["candidate_attempted"] is True
    assert report["mutation_plan"]["files_removed"] == 1
    assert report["mutation_plan"]["relative_paths_changed"] == 0
    assert report["mutation_plan"]["contents_changed"] == 0
    assert report["baseline_snapshot_sha256"] != report["candidate_snapshot_sha256"]
    assert report["deleted_files"] == [cache_name]
    assert len(observations) == len(roots) == 2
    baseline = observations[0][2]
    assert baseline in (b"42\n", b"42\r\n")
    assert observations[0] == (True, 0, baseline, b"")
    if source_available:
        assert report["status"] == "pass"
        assert report["baseline_sha256"] == report["candidate_sha256"]
        assert observations[1] == (False, 0, baseline, b"")
    else:
        assert report["status"] == "deletion_failed"
        assert report["candidate_sha256"] is None
        assert observations[1][:3] == (False, 1, b"")
        assert b"ModuleNotFoundError" in observations[1][3]
        assert b"provider" in observations[1][3]
    assert all(not root.exists() for root in roots)
    assert provider.read_bytes() == source_bytes
    assert cache.read_bytes() == original_cache
    assert entry.read_bytes() == original_entry


@pytest.mark.parametrize(
    "invalidation_mode, check_policy, expected_origin, expected_status",
    [
        ("CHECKED_HASH", "default", b"source", "pass"),
        ("CHECKED_HASH", "always", b"source", "pass"),
        ("CHECKED_HASH", "never", b"stale", "output_changed"),
        ("UNCHECKED_HASH", "default", b"stale", "output_changed"),
        ("UNCHECKED_HASH", "always", b"source", "pass"),
        ("UNCHECKED_HASH", "never", b"stale", "output_changed"),
    ],
)
def test_remove_stale_bytecode_cache_observes_output_change(
    tmp_path, cli, invalidation_mode, check_policy, expected_origin, expected_status,
):
    import importlib.util
    import py_compile
    import sys
    from hashlib import sha256

    # Compile a deliberately stale test-only copy of the actual provider.
    # -B prevents writes, not reads of unchecked-hash bytecode.
    canonical = Path(__file__).resolve().parents[1] / "xprobe.py"
    source_bytes = canonical.read_bytes()
    provider = tmp_path / "provider.py"
    provider.write_bytes(source_bytes + b"\nCACHE_ORIGIN = 'stale'\n")
    cache = Path(importlib.util.cache_from_source(str(provider)))
    cache.parent.mkdir(parents=True, exist_ok=True)
    py_compile.compile(
        str(provider), cfile=str(cache), doraise=True,
        invalidation_mode=getattr(py_compile.PycInvalidationMode, invalidation_mode),
    )
    provider.write_bytes(source_bytes + b"\nCACHE_ORIGIN = 'source'\n")
    entry = tmp_path / "entry.py"
    entry.write_bytes(
        b"from provider import CACHE_ORIGIN, rename_python_names\n"
        b"assert rename_python_names(b'old = 42\\n', {'old': 'new'}) == b'new = 42\\n'\n"
        b"print(CACHE_ORIGIN)\n"
    )
    cache_name = cache.relative_to(tmp_path).as_posix()
    originals = {name: (tmp_path / name).read_bytes()
                 for name in ("entry.py", "provider.py", cache_name)}
    observations, roots = [], []

    def observe(workspace, placements):
        roots.append(workspace)
        staged = {path.relative_to(workspace).as_posix()
                  for path in workspace.rglob("*") if path.is_file()}
        assert staged == set(placements)
        assert (workspace / "provider.py").read_bytes() == originals["provider.py"]
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-B",
                         "--check-hash-based-pycs", check_policy, str(placements["entry.py"]))),
            cwd=workspace, env=_isolated_environment(cli, workspace),
            stdin=b"", timeout=20, max_output_bytes=16384,
        )
        observations.append((result.returncode, result.stdout, result.stderr))
        # The interpreter must not repair or recreate the cache.
        assert {path.relative_to(workspace).as_posix()
                for path in workspace.rglob("*") if path.is_file()} == staged
        assert all(path.read_bytes() == originals[name] for name, path in placements.items())
        return result.stdout

    report = relocation_probe(
        tmp_path, {name: name for name in originals},
        observe=observe, delete_files=[cache_name],
    )
    assert report["schema"] == "xprobe-deletion/1"
    assert report["candidate_attempted"] is True
    assert report["status"] == expected_status
    assert report["error_type"] is None
    assert report["mutation_plan"]["files_removed"] == 1
    assert report["mutation_plan"]["relative_paths_changed"] == 0
    assert report["mutation_plan"]["contents_changed"] == 0
    assert report["baseline_snapshot_sha256"] != report["candidate_snapshot_sha256"]
    assert len(observations) == len(roots) == 2
    baseline = observations[0][1]
    assert baseline in (expected_origin + b"\n", expected_origin + b"\r\n")
    newline = baseline[len(expected_origin):]
    assert observations == [(0, baseline, b""), (0, b"source" + newline, b"")]
    assert report["baseline_sha256"] == sha256(observations[0][1]).hexdigest()
    assert report["candidate_sha256"] == sha256(observations[1][1]).hexdigest()
    assert (report["baseline_sha256"] == report["candidate_sha256"]) == (expected_status == "pass")
    assert all(not root.exists() for root in roots)
    assert all((tmp_path / name).read_bytes() == data for name, data in originals.items())
    assert canonical.read_bytes() == source_bytes
