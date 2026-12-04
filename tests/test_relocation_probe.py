"""Relocation probes compare real, separately staged file layouts."""
from pathlib import Path

import pytest

from xprobe import relocation_probe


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


def test_byte_limit_and_non_directory_root(tmp_path):
    original = source(tmp_path)
    files = {"scripts/tool.py": "tool.py"}
    with pytest.raises(ValueError, match="max_bytes"):
        relocation_probe(tmp_path, files, observe=lambda *_: b"", max_bytes=1)
    with pytest.raises(ValueError, match="directory"):
        relocation_probe(original, files, observe=lambda *_: b"")


def test_symlink_is_not_copied(tmp_path):
    original = source(tmp_path)
    link = tmp_path / "link.py"
    try:
        link.symlink_to(original)
    except (NotImplementedError, OSError):
        pytest.skip("symlinks unavailable")
    with pytest.raises(ValueError, match="symlink"):
        relocation_probe(tmp_path, {"link.py": "tool.py"}, observe=lambda *_: b"")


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


def test_relocation_renames_file_function_class_and_instance(tmp_path):
    import sys
    from scripts.xprobe_support import load_vendored

    cli = load_vendored("xprobe_cli_args", "vendor/cli_args.py")
    original = b"def calculate():\n    return 42\nclass Worker:\n    pass\ninstance = Worker()\n"
    caller = b"from provider import calculate, Worker, instance\nprint(calculate(), isinstance(instance, Worker))\n"
    (tmp_path / "provider.py").write_bytes(original)
    (tmp_path / "caller.py").write_bytes(caller)

    def observe(workspace, placements):
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", str(placements["caller.py"]))),
            cwd=workspace, stdin=b"", timeout=10, max_output_bytes=4096,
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
