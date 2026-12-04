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
