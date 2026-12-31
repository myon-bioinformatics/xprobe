"""Convention-driven discovery: discover_files / discover_python with caller-injected conventions, and the
in-memory python_symbols they share, checked against real unittest name collection."""
import json, sys, unittest
from pathlib import Path

import pytest

import xprobe


from scripts.xprobe_support import load_vendored


run_cli = load_vendored("xprobe_cli_args", "vendor/cli_args.py").run_cli

ROOT = Path(__file__).resolve().parents[1]


def test_production_conventions_are_ored_once_and_kinds_intersect():
    source = '''class ReaderAdapter:
    def read_json(self): pass
    async def fetch_records(self): pass
def load_pack(): pass
def validate_input(): pass
def unrelated(): pass
'''
    rows = xprobe.python_symbols(source, pattern=("read_*", "*Adapter.*", "load_*", "validate_*"),
                                  kinds=("function",))
    assert [r["qualname"] for r in rows] == ["ReaderAdapter.read_json", "load_pack", "validate_input"]
    assert len({r["qualname"] for r in rows}) == len(rows)
    assert xprobe.python_symbols(source, pattern=()) == []


def test_file_conventions_are_not_python_or_tests_only(tmp_path):
    for name in ("a.yml", "b.toml", "c.py", "d.txt", ".env.local"):
        (tmp_path / name).write_text("configuration", encoding="utf-8")
    nested = tmp_path / "production"
    nested.mkdir()
    (nested / "settings.json").write_text("{}", encoding="utf-8")
    hidden = tmp_path / ".github"
    hidden.mkdir()
    (hidden / "ci.yml").write_text("{}", encoding="utf-8")
    report = xprobe.discover_files(tmp_path, include=("*.yml", "production/*.json", ".env*"))
    assert report["files"] == ["a.yml", "production/settings.json"]
    hidden_report = xprobe.discover_files(tmp_path, include=("*.yml", ".env*"), include_hidden=True)
    assert hidden_report["files"] == [".env.local", "a.yml", ".github/ci.yml"]
    assert xprobe.discover_files(tmp_path, include=())['files'] == []


def test_directory_filters_and_global_limits(tmp_path):
    for name in ("a.py", "b.py", "a.PY"):
        (tmp_path / name).write_text("def load_data(): pass\ndef save_data(): pass\n", encoding="utf-8")
    for directory in ("node_modules", "generated", "pkg/skip", "pkg/keep"):
        folder = tmp_path / directory
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "source.py").write_text("def load_extra(): pass\n", encoding="utf-8")
    excluded = ("node_modules", "generated", "pkg/skip")
    report = xprobe.discover_python(tmp_path, patterns=("load_*",), exclude_dirs=excluded)
    assert [(r["path"], r["name"]) for r in report["symbols"]] == [
        ("a.py", "load_data"), ("b.py", "load_data"), ("pkg/keep/source.py", "load_extra")]
    assert report["scanned"] == 3 and not report["truncated"]
    assert not xprobe.discover_python(tmp_path, exclude_dirs=excluded, max_symbols=6)["truncated"]
    assert xprobe.discover_python(tmp_path, exclude_dirs=excluded, max_symbols=2)["truncated"]
    assert not xprobe.discover_files(tmp_path, include=("*.py",), exclude_dirs=excluded, max_files=3)["truncated"]
    assert xprobe.discover_files(tmp_path, include=("*.py",), exclude_dirs=excluded, max_files=2)["truncated"]


def test_per_file_errors_and_size_skips_survive(tmp_path):
    (tmp_path / "bad.py").write_text("def secret(\n", encoding="utf-8")
    (tmp_path / "big.py").write_bytes(b"#" * 100)
    (tmp_path / "good.py").write_text("def load_a(): pass\n", encoding="utf-8")
    report = xprobe.discover_python(tmp_path, max_bytes=50)
    assert report["errors"] == [{"path": "bad.py", "reason": "SyntaxError"}]
    assert report["skipped"] == [{"path": "big.py", "reason": "too_large"}]
    assert report["scanned"] == 1 and report["symbols"][0]["name"] == "load_a"
    assert "secret" not in json.dumps(report)


def test_single_file_root_and_parse_encoding(tmp_path):
    path = tmp_path / "source.py"
    path.write_bytes(b"# coding: latin-1\n# caf\xe9\ndef read_a(): pass\n")
    assert xprobe.discover_files(path)["files"] == ["source.py"]
    report = xprobe.discover_python(path, patterns=("read_*",))
    assert report["symbols"] == [{"path": "source.py", "name": "read_a", "qualname": "read_a",
                                   "kind": "function", "line": 3}]


def test_permission_errors_and_walk_errors_are_visible(tmp_path, monkeypatch):
    path = tmp_path / "source.py"
    path.write_text("def read_a(): pass\n", encoding="utf-8")
    original = Path.open
    def denied(self, *args, **kwargs):
        if self == path:
            raise PermissionError("secret")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, "open", denied)
    report = xprobe.discover_python(tmp_path)
    assert report["errors"] == [{"path": "source.py", "reason": "PermissionError"}]
    def bad_walk(root, **kwargs):
        kwargs["onerror"](PermissionError(13, "secret", str(root / "blocked")))
        return iter(())
    monkeypatch.setattr(xprobe.os, "walk", bad_walk)
    report = xprobe.discover_files(tmp_path)
    assert report["errors"] == [{"path": str(tmp_path / "blocked"), "reason": "PermissionError"}]


def test_symlinks_do_not_supply_candidates(tmp_path):
    source = tmp_path / "source.py"
    source.write_text("def read_a(): pass\n", encoding="utf-8")
    link = tmp_path / "link.py"
    try:
        link.symlink_to(source)
        (tmp_path / "loop").symlink_to(tmp_path, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable")
    report = xprobe.discover_python(tmp_path)
    assert len(report["symbols"]) == 1
    assert report["skipped"] == [{"path": "link.py", "reason": "non_regular"}]
    with pytest.raises(ValueError):
        xprobe.discover_files(link)


@pytest.mark.parametrize("kwargs,error", [
    ({"patterns": "load_*"}, TypeError), ({"patterns": [1]}, ValueError),
    ({"kinds": ("unknown",)}, ValueError), ({"kinds": "class"}, TypeError),
    ({"include": "*.py"}, TypeError), ({"max_files": 0}, ValueError),
    ({"max_bytes": True}, ValueError), ({"max_symbols": -1}, ValueError),
])
def test_validate_even_on_empty_roots(tmp_path, kwargs, error):
    with pytest.raises(error):
        xprobe.discover_python(tmp_path, **kwargs)


def test_cli_directory_and_multiple_conventions(tmp_path, capsys):
    (tmp_path / "tool.py").write_text("class Adapter: pass\ndef read_a(): pass\ndef write_b(): pass\n", encoding="utf-8")
    args = ["--symbols", str(tmp_path), "--symbol-pattern", "read_*", "--symbol-pattern", "write_*",
            "--symbol-kind", "function"]
    assert xprobe.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert [r["name"] for r in report["symbols"]] == ["read_a", "write_b"]
    assert xprobe.main(args + ["--brief", "--max-matches", "1"]) == 2
    output = capsys.readouterr()
    assert "tool.py:2: function read_a" in output.out and "truncated" in output.err
    assert xprobe.main(["--symbols", str(tmp_path), "--symbol-pattern", "missing"]) == 1
    assert json.loads(capsys.readouterr().out)["symbols"] == []


def test_cli_arbitrary_files_and_empty_or_incomplete_roots(tmp_path, capsys):
    (tmp_path / "app.yml").write_text("{}", encoding="utf-8")
    (tmp_path / "bad.py").write_text("def bad(\n", encoding="utf-8")
    assert xprobe.main(["--discover", "--root", str(tmp_path), "--include", "*.yml", "--brief"]) == 0
    assert capsys.readouterr().out == "app.yml\n"
    assert xprobe.main(["--discover", "--root", str(tmp_path), "--max-files", "1"]) == 2
    assert json.loads(capsys.readouterr().out)["truncated"]
    assert xprobe.main(["--symbols", str(tmp_path), "--brief"]) == 2
    assert "SyntaxError" in capsys.readouterr().err
    assert xprobe.main(["--discover", "--root", str(tmp_path), "--include", "*.txt"]) == 1
    assert not json.loads(capsys.readouterr().out)["files"]
    assert xprobe.main(["--discover", "--root", str(tmp_path), "--root", str(tmp_path)]) == 2
    assert capsys.readouterr().err == "ValueError\n"


# ──── python_symbols: static names, checked against unittest's loader ────

def test_short_names_match_unittest_loader_without_running_tests():
    # Only this controlled in-memory class is inspected by unittest.
    class TestProbe(unittest.TestCase):
        def test_alpha(self):
            raise AssertionError("must never run")

        def test_beta(self):
            raise AssertionError("must never run")

        def helper(self):
            pass

    source = "class TestProbe:\n def test_beta(self): pass\n def helper(self): pass\n def test_alpha(self): pass\n"
    assert [r["name"] for r in xprobe.python_symbols(source, pattern="test_*")] == (
        unittest.TestLoader().getTestCaseNames(TestProbe))


def test_nested_async_conditional_definitions_and_no_execution(tmp_path):
    marker = tmp_path / "executed"
    source = f'''from pathlib import Path
Path({str(marker)!r}).touch()
raise RuntimeError("import must not run")
import nonexistent_dependency
fake = "def test_fake(): pass"
# def test_comment(): pass
class TestOuter:
    @unknown_decorator()
    async def test_async(self):
        def helper(): pass
    class Inner:
        def test_sync(self): pass
if False:
    def test_conditional(): pass
'''
    rows = xprobe.python_symbols(source, pattern="TestOuter.*")
    assert [(r["qualname"], r["kind"], r["line"]) for r in rows] == [
        ("TestOuter.Inner", "class", 11),
        ("TestOuter.Inner.test_sync", "function", 12),
        ("TestOuter.test_async", "async_function", 9),
        ("TestOuter.test_async.helper", "function", 10),
    ]
    assert [r["name"] for r in xprobe.python_symbols(source, pattern="test_*")] == [
        "test_sync", "test_async", "test_conditional"]
    assert not marker.exists()


def test_case_patterns_duplicates_and_source_encodings():
    source = b"# coding: latin-1\n# caf\xe9\ndef Test_A(): pass\ndef test_b(): pass\ndef test_b(): pass\n"
    assert xprobe.python_symbols(source, pattern="test_[ab]") == [
        {"name": "test_b", "qualname": "test_b", "kind": "function", "line": 4},
        {"name": "test_b", "qualname": "test_b", "kind": "function", "line": 5},
    ]
    assert xprobe.python_symbols(b"\xef\xbb\xbfdef work(): pass")[0]["name"] == "work"
    assert xprobe.python_symbols("# only a comment") == []
    assert xprobe.python_symbols("def work(): pass", pattern="missing*") == []


def test_definition_collisions_detect_same_scope_without_conflating_distinct_bodies(monkeypatch):
    source = """def _judge(observed, concept, rule): pass
def _judge(args): pass
class First:
    def work(self): pass
    async def work(self): pass
class First:
    def work(self): pass
class Other:
    def work(self): pass
if choose:
    def fallback(): pass
else:
    def fallback(): pass
class Property:
    @property
    def value(self): pass
    @value.setter
    def value(self, item): pass
"""
    parse = xprobe.ast.parse
    observations = []

    def observe(*args, **kwargs):
        observations.append(args[0])
        return parse(*args, **kwargs)

    monkeypatch.setattr(xprobe.ast, "parse", observe)
    found = xprobe.python_definition_collisions(source)
    assert observations == [source]
    assert [(r["qualname"], r["scope_line"], r["direct_undecorated"],
             [d["line"] for d in r["definitions"]]) for r in found] == [
        ("First", 0, True, [3, 6]),
        ("_judge", 0, True, [1, 2]),
        ("fallback", 0, False, [11, 13]),
        ("First.work", 3, True, [4, 5]),
        ("Property.value", 14, False, [16, 18]),
    ]
    assert not xprobe.python_definition_collisions("def a(): pass\ndef b(): pass")
    assert not xprobe.python_definition_collisions(source, pattern="Other.*")
    assert xprobe.python_definition_collisions(source, pattern="_judge")[0]["definitions"][0]["kind"] == "function"
    with pytest.raises(SyntaxError):
        xprobe.python_definition_collisions("def broken(")
    with pytest.raises(TypeError):
        xprobe.python_symbols(source, binding_context=1)


@pytest.mark.parametrize("source,options,error", [
    (None, {}, TypeError), ([], {}, TypeError),
    ("", {"pattern": None}, TypeError), ("", {"pattern": ""}, ValueError),
    ("def bad(", {}, SyntaxError), (b"\xff", {}, SyntaxError),
])
def test_invalid_source_and_options(source, options, error):
    with pytest.raises(error):
        xprobe.python_symbols(source, **options)


def test_cli_json_brief_empty_exact_limit_and_truncation(tmp_path, capsys):
    path = tmp_path / "sample.py"
    path.write_text("def beta(): pass\ndef alpha(): pass\n", encoding="utf-8")
    args = ["--symbols", str(path)]
    assert xprobe.main(args + ["--max-matches", "2"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert not report["truncated"]
    assert [r["name"] for r in report["symbols"]] == ["alpha", "beta"]
    assert xprobe.main(args + ["--max-matches", "1"]) == 2
    assert json.loads(capsys.readouterr().out)["truncated"]
    assert xprobe.main(args + ["--brief", "--max-matches", "1"]) == 2
    assert "truncated: raise --max-matches" in capsys.readouterr().out
    assert xprobe.main(args + ["--brief", "--symbol-pattern", "beta"]) == 0
    assert capsys.readouterr().out == f"{path}:1: function beta\n"
    assert xprobe.main(args + ["--symbol-pattern", "missing"]) == 1
    assert json.loads(capsys.readouterr().out)["symbols"] == []


def test_cli_rejects_bad_missing_and_oversized_inputs(tmp_path, capsys):
    path = tmp_path / "bad.py"
    path.write_text("def sentinel_secret(\n", encoding="utf-8")
    for args, reason in [
        (["--symbols", str(path)], "SyntaxError"),
        (["--symbols", str(path), "--max-bytes", "1"], "ValueError"),
        (["--symbols", str(path), "--max-matches", "0"], "ValueError"),
        (["--symbols", str(tmp_path / "missing.py")], "FileNotFoundError"),
    ]:
        assert xprobe.main(args) == 2
        output = capsys.readouterr()
        assert output.out == "" and output.err == reason + "\n"


def test_cli_rejects_symbolic_link(tmp_path, capsys):
    target = tmp_path / "target.py"
    target.write_text("def probe(): pass\n", encoding="utf-8")
    link = tmp_path / "link.py"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation unavailable")
    assert xprobe.main(["--symbols", str(link)]) == 2
    assert capsys.readouterr().err == "ValueError\n"


def test_single_file_works_without_site_packages(tmp_path):
    # A vendored xprobe.py and target with a top-level failure: no imports/run.
    (tmp_path / "xprobe.py").write_bytes((ROOT / "xprobe.py").read_bytes())
    (tmp_path / "target.py").write_text("raise RuntimeError('do not execute')\ndef probe(): pass\n", encoding="utf-8")
    result = run_cli("xprobe.py", "--symbols", "target.py", python_options=("-S",), cwd=tmp_path, timeout=20)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["symbols"][0]["name"] == "probe"


# ---- Explicit old import names: migration checks, not an import resolver ----

def test_retired_import_references_distinguish_code_and_text():
    source = """import legacy as alias, legacy_helpers
from legacy.child import api
from pkg import removed, kept
from . import legacy
from .legacy import api
importlib.import_module("legacy.dynamic")
importlib.import_module(name="legacy")
__import__("legacy", level=1)
__import__("legacy.child")
sys.modules["legacy"] = module
sys.modules.setdefault("legacy.alias", module)
_ = sys.modules["legacy"]
assert "legacy" not in sys.modules
text = "import legacy"
# import legacy
importlib.import_module(name)
raise RuntimeError("must not execute")
"""
    got = xprobe.python_import_references(source, names=("legacy", "pkg.removed"))
    assert [(r["line"], r["kind"], r["name"]) for r in got] == [
        (1, "import", "legacy"),
        (2, "from", "legacy.child"),
        (3, "from_member", "pkg.removed"),
        (6, "dynamic", "legacy.dynamic"),
        (7, "dynamic", "legacy"),
        (9, "dynamic", "legacy.child"),
        (10, "module_registry", "legacy"),
        (11, "module_registry", "legacy.alias"),
    ]
    assert xprobe.python_import_references(b"# old name only\n", names="legacy") == []


@pytest.mark.parametrize("names", [(), ("",), ("old..name",), (".relative",), ("old-name",), (1,)])
def test_retired_import_names_validated_before_scan(tmp_path, names):
    with pytest.raises(ValueError):
        xprobe.discover_import_references(tmp_path, names=names)


def test_retired_import_scan_limits_exclusions_and_incomplete_receipts(tmp_path):
    (tmp_path / "caller.py").write_text("import legacy\nfrom legacy import f\n", encoding="utf-8")
    (tmp_path / "new.py").write_text("from current import f\n", encoding="utf-8")
    old = tmp_path / "history"
    old.mkdir()
    (old / "saved.py").write_text("import legacy\n", encoding="utf-8")
    options = {"names": "legacy", "exclude_dirs": ("history",)}
    result = xprobe.discover_import_references(tmp_path, **options, max_references=2)
    assert not result["truncated"] and result["scanned"] == 2
    assert [(r["path"], r["line"]) for r in result["references"]] == [
        ("caller.py", 1), ("caller.py", 2)]
    assert xprobe.discover_import_references(tmp_path, **options, max_references=1)["truncated"]
    assert xprobe.discover_import_references(tmp_path, **options, max_files=1)["truncated"]
    (tmp_path / "bad.py").write_text("def broken(\n", encoding="utf-8")
    (tmp_path / "big.py").write_bytes(b"#" * 100)
    report = xprobe.discover_import_references(tmp_path, **options, max_bytes=60)
    assert report["errors"] == [{"path": "bad.py", "reason": "SyntaxError"}]
    assert report["skipped"] == [{"path": "big.py", "reason": "too_large"}]


def test_retired_import_cli_standalone_fails_before_execution(tmp_path):
    source = tmp_path / "caller.py"
    source.write_text("import old.api\nraise RuntimeError('do not execute')\n", encoding="utf-8")
    script = tmp_path / "xprobe.py"
    script.write_bytes((ROOT / "xprobe.py").read_bytes())
    args = ("--root", source, "--retired-import", "old")
    result = run_cli(script, *args, python_options=("-I", "-S"), cwd=tmp_path, timeout=20)
    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["references"] == [{"path": "caller.py", "line": 1, "name": "old.api", "kind": "import"}]
    source.write_text("import current.api\n", encoding="utf-8")
    assert run_cli(script, *args, python_options=("-I", "-S"), cwd=tmp_path, timeout=20).returncode == 0
    source.write_text("def invalid(\n", encoding="utf-8")
    assert run_cli(script, *args, python_options=("-I", "-S"), cwd=tmp_path, timeout=20).returncode == 2


def test_retired_import_cli_multiple_roots_and_empty_scope(tmp_path, capsys):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "caller.py").write_text("from pkg import old\n", encoding="utf-8")
    (b / "caller.py").write_text("from pkg import new\n", encoding="utf-8")
    args = ["--root", str(a), "--root", str(b), "--retired-import", "pkg.old"]
    assert xprobe.main(args + ["--brief"]) == 1
    assert capsys.readouterr().out == f"{a}/caller.py:1: from_member pkg.old\n"
    assert xprobe.main(args + ["--include", "*.toml"]) == 2
    reports = json.loads(capsys.readouterr().out)
    assert len(reports) == 2 and all(r["scanned"] == 0 for r in reports)


def test_retired_import_inside_explicit_python_command_literal():
    source = (
        'note = "import retired.module"\n'
        'self.run_python("-c", "import retired.module\\nfrom pkg import old")\n'
        'cli_args.run_cli("-c", "import retired.child")\n'
        'unrelated("-c", "import retired.other")\n'
        '# self.run_python("-c", "import retired.comment")\n'
    )
    assert xprobe.python_import_references(source, names=("retired", "pkg.old")) == []
    rows = xprobe.python_import_references(source, names=("retired", "pkg.old"),
                                          python_code_calls=("self.run_python", "cli_args.run_cli"))
    assert rows == [
        {"name": "pkg.old", "kind": "embedded_from_member", "line": 2, "code_line": 2},
        {"name": "retired.module", "kind": "embedded_import", "line": 2, "code_line": 1},
        {"name": "retired.child", "kind": "embedded_import", "line": 3, "code_line": 1},
    ]


def test_retired_import_literal_python_command_cli_and_incomplete(tmp_path):
    target = tmp_path / "source.py"
    target.write_text('run_cli("-c", "import retired.module")\n', encoding="utf-8")
    argv = ["--root", str(target), "--retired-import", "retired",
            "--python-code-call", "run_cli"]
    result = run_cli(ROOT / "xprobe.py", *argv, python_options=("-S",), timeout=20)
    assert result.returncode == 1, result.stderr
    assert result.json()["references"][0]["kind"] == "embedded_import"
    target.write_text('run_cli("-c", code)\n', encoding="utf-8")
    incomplete = run_cli(ROOT / "xprobe.py", *argv, python_options=("-S",), timeout=20)
    assert incomplete.returncode == 2
    assert incomplete.json()["errors"][0]["reason"] == "ValueError"
    target.write_text('run_cli("-c", "def invalid(")\n', encoding="utf-8")
    broken = run_cli(ROOT / "xprobe.py", *argv, python_options=("-S",), timeout=20)
    assert broken.returncode == 2
    assert broken.json()["errors"][0]["reason"] == "SyntaxError"

# ---- Exact definition duplication: candidates, never automatic deletion ----

def test_definition_fingerprint_retains_signature_name_body_and_decorators():
    plain = "def load(x=1):\n    return x + 1\n"
    same = "# comment\ndef load( x = 1 ):\n    return x+1 # inline\n"
    expected = xprobe.python_symbols(plain, fingerprint=True)[0]["ast_sha256"]
    assert len(expected) == 64
    assert xprobe.python_symbols(same, fingerprint=True)[0]["ast_sha256"] == expected
    for other in (plain.replace("load", "save"), plain.replace("x=1", "x=2"),
                  plain.replace("x + 1", "x + 2"), "@decorator\n" + plain,
                  plain.replace("    return", '    """documentation"""\n    return'),
                  "async " + plain):
        assert xprobe.python_symbols(other, fingerprint=True)[0]["ast_sha256"] != expected
    assert "ast_sha256" not in xprobe.python_symbols(plain)[0]
    with pytest.raises(TypeError):
        xprobe.python_symbols(plain, fingerprint="yes")


def test_duplicate_symbols_across_roots_without_execution(tmp_path):
    a, b = tmp_path / "first", tmp_path / "second"
    a.mkdir()
    b.mkdir()
    marker = tmp_path / "executed"
    common = "def load(x=1):\n    return x + 1\n"
    (a / "a.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n" + common,
                            encoding="utf-8")
    (b / "b.py").write_text("raise RuntimeError('do not execute')\n" + common, encoding="utf-8")
    (b / "different.py").write_text(common.replace("x + 1", "x + 2"), encoding="utf-8")
    vendor = b / "vendor"
    vendor.mkdir()
    (vendor / "copy.py").write_text(common, encoding="utf-8")
    result = xprobe.duplicate_python_symbols([a, b], patterns=("load",), exclude_dirs=("vendor",))
    assert result["complete"] and len(result["groups"]) == 1
    assert [r["scanned"] for r in result["scans"]] == [1, 2]
    assert [r["symbol_count"] for r in result["scans"]] == [1, 2]
    rows = result["groups"][0]["definitions"]
    assert [(r["root"], r["path"], r["line"]) for r in rows] == [
        (str(a), "a.py", 3), (str(b), "b.py", 2)]
    assert not marker.exists()
    assert "return x" not in json.dumps(result)
    assert xprobe.duplicate_python_symbols([a, b], patterns=("absent",))["groups"] == []
    assert len(xprobe.duplicate_python_symbols([a, b])["groups"][0]["definitions"]) == 3


def test_duplicate_symbols_same_file_and_nonoverlapping_root_requirement(tmp_path):
    path = tmp_path / "same.py"
    path.write_text("def load(): pass\ndef load(): pass\n"
                    "class Box: pass\nclass Box: pass\n", encoding="utf-8")
    report = xprobe.duplicate_python_symbols([path])
    assert [r["line"] for r in report["groups"][0]["definitions"]] == [1, 2]
    classes = xprobe.duplicate_python_symbols([path], kinds=("class",))
    assert [r["line"] for r in classes["groups"][0]["definitions"]] == [3, 4]
    for roots in ([], [path, path], [tmp_path, path]):
        with pytest.raises(ValueError):
            xprobe.duplicate_python_symbols(roots)
    with pytest.raises(TypeError):
        xprobe.duplicate_python_symbols(str(tmp_path))


def test_duplicate_symbols_cli_status_and_incomplete_scan(tmp_path, capsys):
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text("def load(): pass\n", encoding="utf-8")
    b.write_text("def load(): pass\n", encoding="utf-8")
    args = ["--duplicate-symbols", "--root", str(tmp_path), "--symbol-pattern", "load"]
    assert xprobe.main(args) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["complete"] and len(report["groups"]) == 1
    assert xprobe.main(args + ["--brief"]) == 1
    output = capsys.readouterr()
    assert "a.py:1: load" in output.out and "b.py:1: load" in output.out
    assert xprobe.main(args + ["--max-matches", "1"]) == 2
    assert not json.loads(capsys.readouterr().out)["complete"]
    b.write_text("def other(): pass\n", encoding="utf-8")
    assert xprobe.main(args) == 0
    assert json.loads(capsys.readouterr().out)["groups"] == []
    b.write_text("def broken(\n", encoding="utf-8")
    assert xprobe.main(args + ["--brief"]) == 2
    assert "SyntaxError" in capsys.readouterr().err
    b.write_bytes(b"#" * 100)
    assert xprobe.main(args + ["--max-bytes", "40", "--brief"]) == 2
    assert "too_large" in capsys.readouterr().err
    assert xprobe.main(args + ["--include", "*.toml", "--brief"]) == 2
    assert "no Python sources scanned" in capsys.readouterr().err
    assert xprobe.main(args + ["--max-files", "1", "--brief"]) == 2
    assert "truncated" in capsys.readouterr().err


def test_duplicate_symbols_standalone_cli(tmp_path):
    (tmp_path / "a.py").write_text("def probe(): pass\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("raise RuntimeError('not executed')\ndef probe(): pass\n", encoding="utf-8")
    result = run_cli(ROOT / "xprobe.py", "--duplicate-symbols", "--root", tmp_path,
                     python_options=("-I", "-S"), cwd=tmp_path, timeout=20)
    assert result.returncode == 1, result.stderr
    assert len(result.json()["groups"][0]["definitions"]) == 2


def test_renamed_fingerprint_finds_reintroduced_copies_without_matching_different_operations(tmp_path):
    first = "def compute(values):\n    result = [value * 2 for value in values]\n    return sum(result)\n"
    renamed = ('def calculate(items):\n    """copied implementation"""\n'
               '    terms = [item * 2 for item in items]\n    return sum(terms)\n')
    (tmp_path / "canonical.py").write_text(first, encoding="utf-8")
    (tmp_path / "rogue.py").write_text(renamed, encoding="utf-8")
    (tmp_path / "different.py").write_text(renamed.replace("sum(terms)", "max(terms)"), encoding="utf-8")
    (tmp_path / "different_constant.py").write_text(renamed.replace("item * 2", "item * 3"), encoding="utf-8")
    (tmp_path / "different_reference.py").write_text(renamed.replace("sum(terms)", "sum(items)"), encoding="utf-8")
    exact = xprobe.duplicate_python_symbols([tmp_path])
    assert exact["fingerprint_mode"] == "exact" and exact["groups"] == []
    report = xprobe.duplicate_python_symbols([tmp_path], fingerprint_mode="renamed")
    assert report["complete"] and report["fingerprint_mode"] == "renamed"
    assert len(report["groups"]) == 1
    assert {r["path"] for r in report["groups"][0]["definitions"]} == {"canonical.py", "rogue.py"}
    assert {r["name"] for r in report["groups"][0]["definitions"]} == {"compute", "calculate"}
    assert "copied implementation" not in json.dumps(report)
    with pytest.raises(ValueError, match="unknown fingerprint mode"):
        xprobe.python_symbols(first, fingerprint=True, fingerprint_mode="invalid")


def test_renamed_fingerprint_preserves_attributes_and_distinct_identifiers():
    def digest(source):
        return xprobe.python_symbols(source, fingerprint=True, fingerprint_mode="renamed")[0]["ast_sha256"]
    first = "def read(a, b): return a.get(b)"
    assert digest(first) == digest("def fetch(x, y): return x.get(y)")
    assert digest(first) != digest("def fetch(x, y): return x.put(y)")
    assert digest(first) != digest("def fetch(x, y): return x.get(x)")
    assert digest(first) != digest("async def fetch(x, y): return x.get(y)")


def test_renamed_fingerprint_cli_reports_mode_and_candidates(tmp_path, capsys):
    (tmp_path / "a.py").write_text("def first(x): return x + 1\n")
    (tmp_path / "b.py").write_text("def second(y): return y + 1\n")
    args = ["--duplicate-symbols", "--root", str(tmp_path)]
    assert xprobe.main(args) == 0
    assert json.loads(capsys.readouterr().out)["groups"] == []
    assert xprobe.main(args + ["--duplicate-fingerprint", "renamed"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["complete"] and report["fingerprint_mode"] == "renamed"
    assert len(report["groups"]) == 1



def test_call_inventory_finds_shared_literal_despite_different_loader_bodies(tmp_path):
    a, b = tmp_path / "launcher.py", tmp_path / "checker.py"
    a.write_text(
        'from runpy import run_path\n'
        'def launcher():\n'
        '    return run_path(str(Path(__file__).parent / "vendor" / "provider.py"))\n',
        encoding="utf-8",
    )
    b.write_text(
        'import runpy\n'
        'shared = runpy.run_path(\n'
        '    str(ROOT / "vendor" / "provider.py"))\n'
        '# run_path("comment.py")\n'
        'text = \'run_path("string.py")\'\n'
        'other.run_path("unselected.py")\n'
        'runpy.run_path(computed_name)\n',
        encoding="utf-8",
    )
    for mode in ("exact", "renamed"):
        assert xprobe.duplicate_python_symbols([tmp_path], fingerprint_mode=mode)["groups"] == []
    report = xprobe.discover_call_references(
        tmp_path, names=("run_path", "runpy.run_path"), argument_patterns=("*.py",),
    )
    assert report["scanned"] == 2 and not report["errors"] and not report["truncated"]
    assert [(r["path"], r["line"], r["name"], r["matched_literals"])
            for r in report["references"]] == [
        ("checker.py", 2, "runpy.run_path", ["provider.py"]),
        ("launcher.py", 3, "run_path", ["provider.py"]),
    ]
    assert len(xprobe.discover_call_references(
        tmp_path, names=("run_path", "runpy.run_path"),
    )["references"]) == 3
    assert xprobe.python_call_references(
        'invoke(path="p.py", secret="private-value")', names="invoke",
        argument_patterns=("*.py",),
    ) == [{"name": "invoke", "kind": "call", "line": 1, "column": 1,
           "matched_literals": ["p.py"]}]


@pytest.mark.parametrize("resolve_imports,full_walks", [(False, 1), (True, 0)])
def test_call_inventory_reuses_observation_and_skips_unrequested_arguments(monkeypatch, resolve_imports, full_walks):
    source = ('from runpy import run_path\n'
              'run_path(str("one.py"), nested=wrap("two.py"))\n'
              'run_path("other.txt")\n')
    observed = []
    walk = xprobe.ast.walk

    def observe(node):
        observed.append(type(node).__name__)
        return walk(node)

    monkeypatch.setattr(xprobe.ast, "walk", observe)
    name = "runpy.run_path" if resolve_imports else "run_path"
    rows = xprobe.python_call_references(source, names=name, resolve_imports=resolve_imports)
    assert [(row["line"], row["matched_literals"]) for row in rows] == [(2, []), (3, [])]
    assert observed == ["Module"] * full_walks
    observed.clear()
    rows = xprobe.python_call_references(source, names=name, argument_patterns=("*.py",),
                                        resolve_imports=resolve_imports)
    assert [(row["line"], row["matched_literals"]) for row in rows] == [(2, ["one.py", "two.py"])]
    assert observed.count("Module") == full_walks
    assert len(observed) == full_walks + 3


def test_call_reference_guard_rejects_reintroduced_loader_mutants():
    source = (
        'provider = approved_loader(str(ROOT / "vendor" / "provider.py"))\n'
        'other = approved_loader(str(Path(__file__).parent / "provider.py"))\n'
    )
    def check(text):
        return not xprobe.python_call_references(
            text, names=("run_path", "runpy.run_path"), argument_patterns=("*.py",),
        )
    report = xprobe.probe_reference_mutations(
        source, replacements=[("approved_loader", "run_path"),
                              ("approved_loader", "runpy.run_path")],
        check=check, seed=42, count=32,
    )
    assert report["passed"] and report["all_candidates_selected"]


def test_call_reference_cli_reuses_bounded_discovery(tmp_path, capsys):
    a = tmp_path / "source.py"
    a.write_text('run_path("first.py")\nrun_path("second.py")\n', encoding="utf-8")
    args = ["--root", str(tmp_path), "--call-reference", "run_path", "--argument-pattern", "*.py"]
    assert xprobe.main(args) == 1
    assert len(json.loads(capsys.readouterr().out)["references"]) == 2
    assert xprobe.main(args + ["--brief"]) == 1
    assert "source.py:1: call run_path" in capsys.readouterr().out
    assert xprobe.main(args + ["--max-matches", "1"]) == 2
    assert json.loads(capsys.readouterr().out)["truncated"]
    a.write_text('approved_loader("first.py")\n', encoding="utf-8")
    assert xprobe.main(args) == 0
    assert json.loads(capsys.readouterr().out)["references"] == []
    a.write_text("def broken(\n", encoding="utf-8")
    assert xprobe.main(args) == 2
    assert json.loads(capsys.readouterr().out)["errors"][0]["reason"] == "SyntaxError"
    with pytest.raises(ValueError):
        xprobe.discover_call_references(tmp_path, names=())
    with pytest.raises(TypeError):
        xprobe.discover_call_references(tmp_path, names="run_path", argument_patterns="*.py")


def test_call_context_flags_discarded_validation_with_nested_argument_in_outer_loop():
    source = """def build(pages):
    def drawn(match):
        try:
            render_fragment(match[0], build_time={})
            return match[0]
        except ValueError:
            return "fallback"
    results = []
    for page in pages:
        results.append(FENCE.sub(drawn, page))
    return results
"""
    # The old inventory has no context. The opt-in report adds coordinates and
    # lexical evidence only, not arguments, source excerpts or inferred counts.
    old = xprobe.python_call_references(source, names="render_fragment")
    row, = xprobe.python_call_references(source, names="render_fragment", include_context=True)
    context = row.pop("context")
    assert [row] == old
    assert context == {
        "discarded_result": True, "try_body_with_handler": True,
        "scope": {"kind": "FunctionDef", "name": "drawn", "line": 2, "column": 5},
        "lexical_loops": [],
        "lexical_function_argument_sites": [{"call": "FENCE.sub", "line": 10, "column": 24,
            "loops": [{"kind": "For", "line": 9, "column": 5}]}],
        "lexical_function_argument_site_count": 1,
    }


def test_call_context_distinguishes_used_values_once_iterables_and_nested_definitions():
    source = """for item in probe("once"):
    result = probe(item)
    probe(item)
    def later():
        probe(item)
else:
    probe("else")
while probe("condition"):
    probe("body")
mapping = {item: probe(item) for item in probe("first") if probe(item)}
mapping2 = [probe(item) for row in rows for item in probe(row)]
"""
    rows = xprobe.python_call_references(source, names="probe", include_context=True)
    context = [row["context"] for row in rows]
    assert [(row["line"], c["discarded_result"], [loop["kind"] for loop in c["lexical_loops"]])
            for row,c in zip(rows,context,strict=True)] == [
        (1, False, []), (2, False, ["For"]), (3, True, ["For"]),
        (5, True, []), (7, True, []), (8, False, ["While"]), (9, True, ["While"]),
        (10, False, ["DictComp"]), (10, False, []), (10, False, ["DictComp"]),
        (11, False, ["ListComp"]), (11, False, ["ListComp"]),
    ]
    assert all(not c["lexical_function_argument_sites"] for c in context)

    # Neither a literal repeated syntax nor changing lexical input proves that
    # the runtime sees equal values or that ignoring the result is redundant.
    for supplied in ('"fixed"', 'item'):
        source = f'for item in values:\n    probe({supplied})'
        info = xprobe.python_call_references(source, names="probe", include_context=True)[0]["context"]
        assert info["discarded_result"] and info["lexical_loops"][0]["kind"] == "For"
        assert not {"input", "input_hash", "repeat_count", "pure", "redundant"} & info.keys()


def test_call_context_includes_for_and_async_for_assignment_targets():
    source = """def outer(items, rows):
    def callback(value):
        probe(value)
    for rows[probe("target")], rows[enqueue(callback)] in probe("once"):
        probe("body")
    else:
        probe("else")
async def outer_async(items, rows):
    async for rows[probe("async-target")] in probe("async-once"):
        probe("async-body")
    else:
        probe("async-else")
"""
    plain = xprobe.python_call_references(source, names="probe")
    rows = xprobe.python_call_references(source, names="probe", include_context=True)
    contexts = [row.pop("context") for row in rows]
    assert rows == plain
    assert [[loop["kind"] for loop in c["lexical_loops"]] for c in contexts] == [
        [], ["For"], [], ["For"], [], ["AsyncFor"], [], ["AsyncFor"], [],
    ]
    site, = contexts[0]["lexical_function_argument_sites"]
    assert site["call"] == "enqueue" and site["line"] == 4
    assert contexts[0]["lexical_function_argument_site_count"] == 1


def test_call_context_bounds_lexical_argument_observations(monkeypatch):
    source = """def outer(values):
    def drawn(value):
        probe(value)
        probe(value)
    for value in values:
        if value:
            enqueue(drawn, value)
"""
    source += "        enqueue(drawn, value)\n" * 40
    source += """def other(values):
    def drawn(value):
        probe(value)
    for value in values:
        register(drawn)
"""
    sort_sizes = []

    def counted_sort(values, *, key=None, reverse=False):
        if (isinstance(values, (tuple, list)) and values
                and isinstance(values[0], dict) and "loops" in values[0]):
            sort_sizes.append(len(values))
        return sorted(values, key=key, reverse=reverse)

    monkeypatch.setattr(xprobe, "sorted", counted_sort, raising=False)
    first, second, other = xprobe.python_call_references(source, names="probe", include_context=True)
    a, b, c = (row["context"] for row in (first, second, other))
    assert a == b
    assert a["lexical_function_argument_site_count"] == 41
    assert len(a["lexical_function_argument_sites"]) == 32
    assert [site["line"] for site in a["lexical_function_argument_sites"]] == list(range(7, 39))
    assert a["lexical_function_argument_sites"] is not b["lexical_function_argument_sites"]
    assert c["lexical_function_argument_site_count"] == 1
    site, = c["lexical_function_argument_sites"]
    assert site["call"] == "register"
    assert sorted(sort_sizes) == [1, 41]


def test_call_context_indexes_body_edges_without_repeated_membership():
    import ast

    class NoMembership(list):
        def __contains__(self, value):
            raise AssertionError("repeated statement-list scan")

    source = """def outer():
    def callback():
        probe("nested")
    for value in probe("once"):
        try:
            probe("guarded")
            enqueue(callback)
        except ValueError:
            probe("handler")
    else:
        probe("else")
    while probe("condition"):
        probe("body")
"""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list):
            node.body = NoMembership(body)
    observe = xprobe._python_call_context(tree)
    contexts = {node.args[0].value: observe(node) for node in ast.walk(tree)
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "probe"}
    assert set(contexts) == {"nested", "once", "guarded", "handler", "else",
                             "condition", "body"}
    assert contexts["nested"]["lexical_function_argument_site_count"] == 1
    site, = contexts["nested"]["lexical_function_argument_sites"]
    assert site["call"] == "enqueue"
    assert contexts["guarded"]["try_body_with_handler"]
    assert not contexts["handler"]["try_body_with_handler"]
    assert {key: [loop["kind"] for loop in value["lexical_loops"]]
            for key, value in contexts.items()} == {
        "nested": [], "once": [], "guarded": ["For"], "handler": ["For"],
        "else": [], "condition": ["While"], "body": ["While"],
    }


def test_call_context_preserves_resolved_import_selection():
    source = "from runpy import run_path as load\nfor path in paths:\n    load(path)\n"
    plain, = xprobe.python_call_references(source, names="runpy.run_path", resolve_imports=True)
    row, = xprobe.python_call_references(source, names="runpy.run_path",
                                        resolve_imports=True, include_context=True)
    assert row.pop("context")["discarded_result"] and row == plain


def test_call_context_is_lexical_not_binding_effects_or_purity(tmp_path, capsys):
    source = """def outer(values):
    def callback(value):
        probe(value, secret="synthetic-private-value")
    replacement = callback
    callback = another
    for value in values:
        enqueue(callback, callback, value)
    callback(value)
"""
    row, = xprobe.python_call_references(source, names="probe", include_context=True)
    assert row["context"]["discarded_result"]
    # The name may be rebound and enqueue may not invoke it. Exactly one
    # same-spelling argument site is noted, NOT a resolved call or repeat count.
    site, = row["context"]["lexical_function_argument_sites"]
    assert site["call"] == "enqueue" and site["line"] == 7
    assert not row["context"]["try_body_with_handler"]
    assert "synthetic-private-value" not in json.dumps(row)
    path = tmp_path / "call.py"
    path.write_text(source, encoding="utf-8")
    args = ["--root", str(tmp_path), "--call-reference", "probe", "--call-context"]
    assert xprobe.main(args) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["references"][0]["context"] == row["context"]
    assert xprobe.main(args + ["--brief"]) == 1
    assert "[discarded] [lexical repetition clue]" in capsys.readouterr().out
    with pytest.raises(TypeError):
        xprobe.python_call_references(source, names="probe", include_context=1)
    with pytest.raises(TypeError):
        xprobe.discover_call_references(tmp_path, names="probe", include_context=1)
    with pytest.raises(SystemExit) as failure:
        xprobe.main(["--call-context"])
    assert failure.value.code == 2


@pytest.mark.parametrize("source,spelling", [
    ('import runpy as rp\nrp.run_path("provider.py")', "rp.run_path"),
    ('from runpy import run_path as load\nload("provider.py")', "load"),
    ('from runpy import run_path\nrun_path("provider.py")', "run_path"),
    ('def f():\n import runpy as rp\n return rp.run_path("provider.py")', "rp.run_path"),
    ('import runpy as rp\ndef outer():\n def inner():\n  return rp.run_path("provider.py")', "rp.run_path"),
    ('def outer():\n from runpy import run_path as load\n class C:\n  def f(self):\n   return load("provider.py")', "load"),
    ('import runpy as rp\n[rp.run_path("provider.py") for value in values]', "rp.run_path"),
    ('import runpy as rp\n(rp.run_path("provider.py") for value in values)', "rp.run_path"),
    ('import runpy as rp\n{key: rp.run_path("provider.py") for key in values}', "rp.run_path"),
    ('class C:\n import runpy as __rp\n __rp.run_path("provider.py")', "__rp.run_path"),
    ('class C:\n from runpy import run_path as __load\n __load("provider.py")', "__load"),
    ('class C:\n def f(self):\n  import runpy as __rp\n  return __rp.run_path("provider.py")', "__rp.run_path"),
])
def test_resolved_calls_include_stable_import_aliases(source, spelling):
    rows = xprobe.python_call_references(
        source, names=("runpy.run_path",), argument_patterns=("*.py",), resolve_imports=True,
    )
    assert len(rows) == 1
    assert rows[0]["name"] == "runpy.run_path" and rows[0]["spelling"] == spelling
    assert rows[0]["matched_literals"] == ["provider.py"]


@pytest.mark.parametrize("source", [
    'import runpy as rp\ndef f(rp):\n return rp.run_path("provider.py")',
    'import runpy as rp\ndef f():\n rp.run_path("provider.py")\n rp = other',
    'import runpy as rp\nrp = other\nrp.run_path("provider.py")',
    'import runpy as rp\ndef rp(): pass\nrp.run_path("provider.py")',
    'import runpy as rp\n(lambda rp: rp.run_path("provider.py"))(other)',
    'import runpy as rp\n[rp.run_path("provider.py") for rp in values]',
    'import runpy as rp\n{rp.run_path("provider.py") for rp in values}',
    'import runpy as rp\n(rp.run_path("provider.py") for rp in values)',
    'import runpy as rp\nimport other as rp\nrp.run_path("provider.py")',
    'from .runpy import run_path as load\nload("provider.py")',
    'import runpy as rp\nfrom other import *\nrp.run_path("provider.py")',
    'from other import run_path\nrun_path("provider.py")',
    'import runpy as rp\ndef f():\n global rp\n rp = other\n rp.run_path("provider.py")',
    'import runpy as rp\ndef f():\n global rp\n import other as rp\n rp.run_path("provider.py")',
    'def outer():\n import runpy as rp\n def f():\n  nonlocal rp\n  rp = other\n  rp.run_path("provider.py")',
    'def outer():\n import runpy as rp\n def f():\n  nonlocal rp\n  import other as rp\n  rp.run_path("provider.py")',
])
def test_resolved_calls_do_not_attribute_shadowed_or_ambiguous_imports(source):
    assert xprobe.python_call_references(
        source, names=("runpy.run_path",), resolve_imports=True,
    ) == []


def test_resolved_calls_keep_default_class_and_comprehension_scopes_separate():
    source = '''from runpy import run_path as load
def f(load=load("default.py")):
    return load("parameter.py")
class C:
    from other import run_path as load
    load("class.py")
    values = [load("body.py") for item in load("first_iterable.py")]
    def method(self): return load("method.py")
values = [load("shadowed.py") for load in load("iterable.py")]
pair = (lambda: load("lambda.py"), lambda load: load("local.py"))
next(load("nested.py") for item in (value for value in values))
'''
    rows = xprobe.python_call_references(
        source, names=("runpy.run_path",), argument_patterns=("*.py",), resolve_imports=True,
    )
    assert [row["matched_literals"] for row in rows] == [
        ["default.py"], ["body.py"], ["method.py"], ["iterable.py"], ["lambda.py"], ["nested.py"],
    ]


@pytest.mark.parametrize("flip", [False, True])
@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("multiline", [False, True])
def test_resolved_calls_match_dict_comprehension_compiler_scope_order(flip, wrapped, multiline):
    good = '(lambda: rp.run_path("provider.py"))'
    shadowed = '(lambda rp: rp.run_path("shadowed.py"))'
    key, value = (shadowed, good) if flip else (good, shadowed)
    separator = "\n" if multiline else " "
    expression = "{" + key + ":" + separator + value + " for item in values}"
    if wrapped:
        expression = "(" + expression + " for outer in values)"
    rows = xprobe.python_call_references(
        "import runpy as rp\n" + expression, names="runpy.run_path",
        argument_patterns=("*.py",), resolve_imports=True,
    )
    assert [row["matched_literals"] for row in rows] == [["provider.py"]]


def test_resolved_calls_have_explicit_unsupported_scope_and_annotation_limits(tmp_path):
    source = 'import runpy as rp\ndef f(value: rp.run_path("annotation.py")): pass\n'
    assert xprobe.python_call_references(source, names="rp.run_path")
    assert not xprobe.python_call_references(source, names="runpy.run_path", resolve_imports=True)
    with pytest.raises(TypeError, match="resolve_imports"):
        xprobe.python_call_references(source, names="runpy.run_path", resolve_imports=1)
    with pytest.raises(TypeError, match="resolve_imports"):
        xprobe.discover_call_references(tmp_path, names="runpy.run_path", resolve_imports=1)
    (tmp_path / "generic.py").write_text('def f[T](): return 1\n', encoding="utf-8")
    report = xprobe.discover_call_references(tmp_path, names="runpy.run_path", resolve_imports=True)
    assert report["errors"] == [{"path": "generic.py", "reason": "ValueError"}]
    assert report["scanned"] == 0


@pytest.mark.parametrize("future", [
    "",
    "from __future__ import annotations\n",
    "from .__future__ import annotations\n",
    "from ..__future__ import annotations\n",
    "from .__future__ import annotations as postponed\n",
    "from ..__future__ import annotations as postponed\n",
])
@pytest.mark.parametrize("local", [False, True])
def test_resolved_call_scope_mapping_consumes_eager_annotation_lambdas(future, local):
    body = ('x: (lambda: rp.run_path("skip.py")) = (lambda rp: rp.run_path("shadowed.py"))\n'
            'y: (lambda rp: rp.run_path("skip.py")) = (lambda: rp.run_path("included.py"))\n')
    if local:
        body = 'def f():\n' + ''.join('    ' + line for line in body.splitlines(keepends=True))
    rows = xprobe.python_call_references(
        future + 'import runpy as rp\n' + body,
        names="runpy.run_path", argument_patterns=("*.py",), resolve_imports=True,
    )
    assert [row["matched_literals"] for row in rows] == [["included.py"]]


def test_resolved_call_discovery_and_reintroduced_alias_mutants(tmp_path, capsys):
    source = ('import runpy as rp\nfrom runpy import run_path as load\n'
              'approved_loader("provider.py")\n')
    options = {"names": ("runpy.run_path",), "argument_patterns": ("*.py",), "resolve_imports": True}
    report = xprobe.probe_reference_mutations(
        source, replacements=[("approved_loader", "rp.run_path"), ("approved_loader", "load")],
        check=lambda value: not xprobe.python_call_references(value, **options), seed=42, count=32,
    )
    assert report["detected"] == 2 and report["all_candidates_selected"] and not report["errors"]
    path = tmp_path / "loader.py"
    path.write_text(source.replace("approved_loader", "load"), encoding="utf-8")
    args = ["--root", str(tmp_path), "--call-reference", "runpy.run_path", "--resolve-call-imports"]
    assert xprobe.main(args) == 1
    inventory = json.loads(capsys.readouterr().out)
    assert inventory["scanned"] == 1 and not inventory["errors"]
    assert inventory["references"][0]["spelling"] == "load"
    path.write_text(source, encoding="utf-8")
    assert xprobe.main(args) == 0
    assert json.loads(capsys.readouterr().out)["references"] == []
    with pytest.raises(SystemExit):
        xprobe.main(["--resolve-call-imports"])


def test_deliberate_duplicate_injection_and_retirement(tmp_path, capsys):
    """Prove detection after real NAME-token mutation and safe retirement by observation."""
    cli = load_vendored("xprobe_cli_args", "vendor/cli_args.py")
    provider, consumer = tmp_path / "provider", tmp_path / "consumer"
    provider.mkdir()
    consumer.mkdir()
    source = b"def compute(values, scale):\n    result = [value * scale for value in values]\n    return sum(result)\n"
    (provider / "canonical.py").write_bytes(source)
    (consumer / "entry.py").write_text(
        "from provider.canonical import compute\nprint(compute([2, 3], 4))\n", encoding="utf-8")
    vendor = consumer / "vendor"
    vendor.mkdir()
    (vendor / "canonical.py").write_bytes(source)
    args = ["--duplicate-symbols", "--root", str(provider), "--root", str(consumer),
            "--exclude-dir", "vendor", "--duplicate-fingerprint", "renamed"]

    def scan(status):
        assert xprobe.main(args) == status
        result = json.loads(capsys.readouterr().out)
        assert result["complete"]
        return result["groups"]

    assert scan(0) == []
    renamed = xprobe.rename_python_names(source, {
        "compute": "measure", "values": "samples", "scale": "factor",
        "result": "terms", "value": "sample",
    })
    rogue = consumer / "rogue.py"
    rogue.write_bytes(renamed)
    (consumer / "different.py").write_bytes(renamed.replace(b"sum(terms)", b"max(terms)"))
    exact = xprobe.duplicate_python_symbols([provider, consumer], exclude_dirs=("vendor",))
    assert exact["complete"] and exact["groups"] == []
    group, = scan(1)
    assert {(r["path"], r["name"]) for r in group["definitions"]} == {
        ("canonical.py", "compute"), ("rogue.py", "measure"),
    }

    files = {name: name for name in ("provider/canonical.py", "consumer/rogue.py",
                                      "consumer/entry.py", "consumer/different.py")}

    def observe(workspace, placements):
        result = cli.run_command_bytes(
            cli.Command((sys.executable, "-E", "-s", "-S", "-m", "consumer.entry")),
            cwd=workspace, stdin=b"", timeout=10, max_output_bytes=4096,
        )
        assert result.stdout.strip() == b"20"
        return result.stdout

    # The same numeric result does not imply the old provider can be removed yet.
    entry = consumer / "entry.py"
    entry.write_text("from consumer.rogue import measure\nprint(measure([2, 3], 4))\n",
                     encoding="utf-8")
    blocked = xprobe.relocation_probe(tmp_path, files, observe=observe,
                                     delete_files=["consumer/rogue.py"])
    assert blocked["status"] == "deletion_failed"
    assert blocked["error_type"] == "CalledProcessError"
    assert rogue.read_bytes() == renamed
    entry.write_text("from provider.canonical import compute\nprint(compute([2, 3], 4))\n",
                     encoding="utf-8")
    verified = xprobe.relocation_probe(tmp_path, files, observe=observe,
                                      delete_files=["consumer/rogue.py"])
    assert verified["status"] == "pass"
    assert verified["baseline_sha256"] == verified["candidate_sha256"]
    assert rogue.read_bytes() == renamed
    rogue.unlink()
    assert scan(0) == []
    assert (vendor / "canonical.py").read_bytes() == source



def _reference_mutation_evidence():
    """Produce a real import-reference receipt with two distinct rules at one site."""
    context = {"source": "from current import run\n",
               "replacements": [("current", "retired"), ("current", "obsolete")],
               "seed": 42, "count": 32}
    report = xprobe.probe_reference_mutations(
        **context, check=lambda text: not xprobe.python_import_references(
            text, names=("retired", "obsolete")))
    return report, context


def test_reference_mutation_receipt_records_actual_observations_in_existing_junit(record_testsuite_property):
    report, context = _reference_mutation_evidence()
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None
    record_testsuite_property("xprobe_reference_mutation_receipt", json.dumps(report, sort_keys=True))
    record_testsuite_property("xprobe_reference_mutation_context", json.dumps(context, sort_keys=True))
    assert report["schema"] == "xprobe.reference-mutations/2"
    assert report["candidate_total"] == report["selected_count"] == report["detected"] == 2
    assert report["survived"] == report["errors"] == 0
    assert report["all_candidates_selected"] and report["passed"]


def test_cli_rejects_unknown_option(capsys):
    with pytest.raises(SystemExit) as error:
        xprobe.main(["--unknown-probe-option"])
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unrecognized arguments: --unknown-probe-option" in captured.err


def test_reference_mutation_receipt_preserves_execution_errors():
    _, context = _reference_mutation_evidence()
    def broken(text):
        if "from retired " in text:
            raise RuntimeError("detector did not produce a verdict")
        return text == context["source"]
    report = xprobe.probe_reference_mutations(**context, check=broken)
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None
    assert report["errors"] == report["detected"] == 1
    assert report["survived"] == 0
    assert report["status"] == "incomplete" and not report["passed"]


def test_reference_mutation_receipt_rejects_inconsistent_counts():
    _, context = _reference_mutation_evidence()
    context["count"] = 1
    report = xprobe.probe_reference_mutations(
        **context, check=lambda text: text == context["source"])
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None
    assert report["candidate_total"] == 2
    assert report["selected_count"] == report["detected"] == 1
    assert not report["all_candidates_selected"] and not report["passed"]
    report["detected"] += 1
    with pytest.raises(ValueError, match="inconsistent mutation"):
        xprobe.verify_reference_mutation_receipt(report, context=context)


@pytest.mark.parametrize("damage, message", [
    ("duplicate_site", "duplicate mutation site"),
    ("invalid_rule", "invalid or duplicate mutation site"),
    ("invalid_offset", "invalid or duplicate mutation site"),
    ("error_on_success", "inconsistent mutation error evidence"),
    ("missing_error_evidence", "inconsistent mutation error evidence"),
    ("false_complete", "inconsistent mutation selection completeness"),
])
def test_reference_mutation_receipt_rejects_corrupted_evidence(damage, message):
    report, context = _reference_mutation_evidence()
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None
    rows = report["mutations"]
    assert len(rows) == 2
    # Both rules target the same position, but are distinct valid trials.
    assert rows[0]["offset"] == rows[1]["offset"]
    assert rows[0]["rule"] != rows[1]["rule"]
    if damage == "duplicate_site":
        rows[1] = dict(rows[0])
    elif damage == "invalid_rule":
        rows[1]["rule"] = True
    elif damage == "invalid_offset":
        rows[1]["offset"] = -1
    elif damage == "error_on_success":
        rows[1]["error_type"] = "RuntimeError"
    elif damage == "missing_error_evidence":
        rows[1].pop("error_type")
    elif damage == "false_complete":
        report["candidate_total"] += 1
    # Counts still agree, but the receipt no longer establishes distinct,
    # consistent observations of the expected mutation sites.
    with pytest.raises(ValueError, match=message):
        xprobe.verify_reference_mutation_receipt(report, context=context)


def test_reference_mutation_receipt_rejects_omitted_survivor_with_repaired_counts():
    context = {"source": "current current", "replacements": [("current", "retired")],
               "seed": 7, "count": 32}
    report = xprobe.probe_reference_mutations(
        **context, check=lambda text: text != "retired current")
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None
    assert report["detected"] == report["survived"] == 1
    assert report["all_candidates_selected"] and not report["passed"]

    # All submitted counters agree after hiding the missed fault. Only the
    # independently supplied source and plan establish the missing trial.
    report["mutations"] = [row for row in report["mutations"] if row["status"] == "detected"]
    report.update(candidate_total=1, selected_count=1, detected=1, survived=0,
                  status="detected", passed=True)
    with pytest.raises(ValueError, match="candidate plan"):
        xprobe.verify_reference_mutation_receipt(report, context=context)


@pytest.mark.parametrize("field,value", [
    ("source_sha256", "0" * 64),
    ("source_sha256", "not-a-digest"),
    ("plan_sha256", "0" * 64),
    ("plan_sha256", "not-a-digest"),
    ("seed", 43),
    ("seed", True),
    ("status", "incomplete"),
    ("passed", False),
    ("passed", 1),
])
def test_reference_mutation_receipt_rejects_rewritten_metadata(field, value):
    report, context = _reference_mutation_evidence()
    report[field] = value
    with pytest.raises(ValueError):
        xprobe.verify_reference_mutation_receipt(report, context=context)


@pytest.mark.parametrize("field,value", [
    ("mutant_sha256", "0" * 64),
    ("mutant_sha256", "not-a-digest"),
    ("rule", 10**30),
    ("offset", 10**30),
    ("line", 2),
    ("line", 0),
    ("column", 2),
    ("column", False),
])
def test_reference_mutation_receipt_rejects_forged_distinct_sites(field, value):
    report, context = _reference_mutation_evidence()
    report["mutations"][0][field] = value
    with pytest.raises(ValueError):
        xprobe.verify_reference_mutation_receipt(report, context=context)


@pytest.mark.parametrize("damage", ["source", "replacement", "seed", "count", "missing_count", "null"])
def test_reference_mutation_receipt_requires_the_declared_source_and_trial_plan(damage):
    report, context = _reference_mutation_evidence()
    if damage == "source":
        context["source"] += "\n# changed checkout"
    elif damage == "replacement":
        context["replacements"][0] = ("current", "different_retired")
    elif damage == "seed":
        context["seed"] += 1
    elif damage == "count":
        context["count"] = 1
    elif damage == "missing_count":
        del context["count"]
    else:
        context = None
    with pytest.raises(ValueError):
        xprobe.verify_reference_mutation_receipt(report, context=context)


@pytest.mark.parametrize("damage", ["reordered", "different_sample"])
def test_reference_mutation_receipt_reconstructs_seeded_trial_selection(damage):
    context = {"source": "current " * 10, "replacements": [("current", "retired")],
               "seed": 42, "count": 2}
    check = lambda text: "retired" not in text
    report = xprobe.probe_reference_mutations(**context, check=check)
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None
    assert report["detected"] == report["selected_count"] == 2
    assert report["candidate_total"] == 10
    assert not report["all_candidates_selected"] and not report["passed"]
    if damage == "reordered":
        report["mutations"].reverse()
    else:
        other = xprobe.probe_reference_mutations(**(context | {"seed": 43}), check=check)
        assert other["mutations"] != report["mutations"]
        # Seed and counters agree while the observed sites belong to a
        # different reproducible sample.
        report["mutations"] = other["mutations"]
    with pytest.raises(ValueError):
        xprobe.verify_reference_mutation_receipt(report, context=context)


@pytest.mark.parametrize("mode", ["unselected", "missing_reference", "baseline_rejected",
                                 "excess_count", "limit"])
def test_reference_mutation_receipt_binds_unobserved_plan(mode):
    source = "from current import run\n"
    context = {"source": source, "replacements": [("current", "retired"), ("current", "obsolete")],
               "seed": 42, "count": 1 if mode == "unselected" else 32}
    if mode == "missing_reference":
        context["replacements"].append(("absent", "retired"))
    calls = []

    def check(text):
        calls.append(text)
        return mode != "baseline_rejected" and not xprobe.python_import_references(
            text, names=("retired", "obsolete"))

    report = xprobe.probe_reference_mutations(**context, check=check)
    call_count = len(calls)
    canonical = json.loads(json.dumps(context))
    canonical.update(max_bytes=1_000_000, max_candidates=10000)
    assert xprobe.verify_reference_mutation_receipt(report, context=canonical) is None
    changed = {**context, "replacements": list(context["replacements"])}
    if mode == "unselected":
        index = 1 - report["mutations"][0]["rule"]
        changed["replacements"][index] = ("current", "different")
    elif mode == "missing_reference":
        changed["replacements"][-1] = ("different_absent", "retired")
    elif mode == "baseline_rejected":
        changed["replacements"][0] = ("current", "different")
    elif mode == "excess_count":
        changed["count"] += 1
    else:
        changed["max_candidates"] = 10001
    with pytest.raises(ValueError, match="declared plan digest"):
        xprobe.verify_reference_mutation_receipt(report, context=changed)
    assert len(calls) == call_count


def test_reference_mutation_receipt_accepts_shared_hashes_without_rerunning_detector():
    context = {"source": "先頭🙂\r\naaa\n", "replacements": [("a", "b"), ("aa", "ba")],
               "seed": 42, "count": 32}
    calls = []
    def check(text):
        calls.append(text)
        return text == context["source"]
    report = xprobe.probe_reference_mutations(**context, check=check)
    assert report["candidate_total"] == 5
    assert len({row["mutant_sha256"] for row in report["mutations"]}) == 3
    assert {(row["line"], row["column"]) for row in report["mutations"]} == {(2, 1), (2, 2), (2, 3)}
    assert len(calls) == 6
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None
    assert report["all_candidates_selected"] and report["passed"]
    assert len(calls) == 6


@pytest.mark.parametrize("damage", ["missing_error_type", "nonboolean_acceptance", "contradictory_error"])
def test_reference_mutation_receipt_rejects_malformed_baseline_evidence(damage):
    report, context = _reference_mutation_evidence()
    baseline = report["baseline"]
    if damage == "missing_error_type":
        del baseline["error_type"]
    elif damage == "nonboolean_acceptance":
        baseline["accepted"] = 1
    else:
        baseline["error_type"] = "RuntimeError"
    with pytest.raises(ValueError):
        xprobe.verify_reference_mutation_receipt(report, context=context)


@pytest.mark.parametrize("mode", ["detected", "survived", "sample", "baseline_rejected",
                                 "baseline_error", "missing_reference", "some_missing", "trial_error"])
def test_reference_mutation_receipt_accepts_observed_outcomes_without_rerunning(mode):
    context = {"source": "current current", "replacements": [("current", "retired")],
               "seed": 7, "count": 32}
    if mode == "sample":
        context["count"] = 1
    if mode == "missing_reference":
        context["replacements"] = [("absent", "retired")]
    elif mode == "some_missing":
        context["replacements"].append(("absent", "retired"))
    calls = []

    def check(text):
        calls.append(text)
        if mode == "baseline_error" or (mode == "trial_error" and text != context["source"]):
            raise RuntimeError("observed execution failure")
        return mode != "baseline_rejected" and (mode == "survived" or text == context["source"])

    report = xprobe.probe_reference_mutations(**context, check=check)
    before = json.dumps([context, report], sort_keys=True)
    call_count = len(calls)
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None
    assert len(calls) == call_count
    assert json.dumps([context, report], sort_keys=True) == before
    assert report["passed"] is (mode == "detected")
    if mode in ("baseline_rejected", "baseline_error", "missing_reference", "some_missing"):
        assert report["selected_count"] == 0
    if mode == "trial_error":
        assert report["errors"] == 2 and report["detected"] == 0
    with pytest.raises(ValueError):
        xprobe.verify_reference_mutation_receipt(report, context=None)
    with pytest.raises(ValueError):
        xprobe.verify_reference_mutation_receipt(report, context=context | {"seed": 8})


def test_scope_normalized_fingerprint_distinguishes_outer_and_comprehension_names():
    def digest(source):
        row, = xprobe.python_symbols(source, fingerprint=True, fingerprint_mode="renamed")
        assert row["fingerprint_kind"] == "scope_normalized"
        return row["ast_sha256"]

    # Same local spelling in two different scopes can be independently renamed.
    assert digest("def f(x): return [x for x in x], x") == digest(
        "def g(items): return [element for element in items], items")
    # A comprehension target cannot bind the outer reference.
    assert digest("def f(items): return [x for x in items], x") != digest(
        "def g(items): return [y for y in items], y")
    assert digest("def f(items): return [x for x in items if x]") != digest(
        "def g(items): return [x for x in items if items]")
    assert digest("def f(x): return [(x, y) for x in x for y in x]") == digest(
        "def g(items): return [(a, b) for a in items for b in a]")
    assert digest("def f(x): return {x: y for x in x for y in x}") == digest(
        "def g(items): return {a: b for a in items for b in a}")
    assert digest("def f(x): return (x for x in x)") == digest(
        "def g(items): return (a for a in items)")
    assert digest("def f(x): return {x for x in x}") == digest(
        "def g(items): return {a for a in items}")


def test_scope_normalized_fingerprint_preserves_external_signature_and_imports():
    def digest(source):
        row, = xprobe.python_symbols(source, fingerprint=True, fingerprint_mode="renamed")
        assert row["fingerprint_kind"] == "scope_normalized"
        return row["ast_sha256"]

    assert digest("def f(x=external):\n external = 1\n return x + external") != digest(
        "def g(x=other):\n other = 1\n return x + other")
    assert digest("@decorate\ndef f(x: External): return x") != digest(
        "@decorate\ndef g(y: Other): return y")
    assert digest("def f():\n import os as m\n return m.name") != digest(
        "def g():\n import sys as m\n return m.name")
    assert digest("def f():\n global value\n value = 1\n return value") != digest(
        "def g():\n global other\n other = 1\n return other")


@pytest.mark.parametrize("source", [
    "def f():\n def inner(): return 1\n return inner()",
    "def f(): return lambda x: x",
    "def f(x): return (y := x)",
    "def f():\n x: int = 1\n return x",
    "def f(x):\n match x:\n  case {'value': y}: return y",
    "class C:\n def method(self): return 1",
    "def f():\n try: pass\n except Exception as e: return e",
    "def f(x): return [1 for x.value in x]",
])
def test_scope_fingerprint_discloses_unsupported_definitions(source, tmp_path, capsys):
    rows = xprobe.python_symbols(source, fingerprint=True, fingerprint_mode="renamed")
    assert rows and all(row["fingerprint_kind"] == "exact_only" for row in rows)
    (tmp_path / "a.py").write_text(source, encoding="utf-8")
    args = ["--duplicate-symbols", "--root", str(tmp_path), "--duplicate-fingerprint", "renamed",
            "--symbol-kind", "function", "--symbol-kind", "class"]
    assert xprobe.main(args) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["complete"] and not report["normalization_complete"]
    assert report["scans"][0]["exact_only"] == len(rows)
    assert xprobe.main(args + ["--brief"]) == 2
    assert "exact-only definitions" in capsys.readouterr().err



def test_overlapping_reference_sites_cannot_hide_a_survivor():
    context = {"source": "aaa", "replacements": [("aa", "X")],
               "seed": 7, "count": 2}
    report = xprobe.probe_reference_mutations(
        **context, check=lambda text: text != "Xa")
    assert report["candidate_total"] == 2
    assert report["selected_count"] == 2
    assert {row["offset"]: row["status"] for row in report["mutations"]} == {
        0: "detected", 1: "survived"}
    assert report["status"] == "survived" and not report["passed"]
    assert xprobe.verify_reference_mutation_receipt(report, context=context) is None

    # A non-overlapping scan would report a fully detected single site.
    report["mutations"] = [row for row in report["mutations"] if row["offset"] == 0]
    report.update(candidate_total=1, selected_count=1, detected=1,
                  survived=0, status="detected", passed=True)
    with pytest.raises(ValueError, match="candidate plan"):
        xprobe.verify_reference_mutation_receipt(report, context=context)


def test_overlapping_reference_sites_respect_sampling_and_candidate_limit():
    context = {"source": "aaa", "replacements": [("aa", "X")],
               "seed": 7, "count": 1}
    check = lambda text: text == "aaa"
    report = xprobe.probe_reference_mutations(**context, check=check)
    assert report["candidate_total"] == 2
    assert report["selected_count"] == 1
    assert report["status"] == "incomplete" and not report["passed"]
    assert report == xprobe.probe_reference_mutations(**context, check=check)
    with pytest.raises(ValueError, match="candidate limit"):
        xprobe.probe_reference_mutations(**context, check=check, max_candidates=1)
