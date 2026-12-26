"""Direct `python xprobe.py` use: the default config scan, --search, --corpus, exit codes and a standalone copy."""
import json, sys
from pathlib import Path

import pytest
import xprobe


from scripts.xprobe_support import load_vendored


run_cli = load_vendored("xprobe_cli_args", "vendor/cli_args.py").run_cli


def test_no_default_mode(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("SECRET_TOKEN=private\n")
    with pytest.raises(SystemExit) as stopped:
        xprobe.main([])
    assert stopped.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "private" not in captured.err and "nvd_nist_known_vulns" in captured.err
    assert not (tmp_path / "reports").exists()


@pytest.mark.parametrize("pattern,code", [("TODO", 0), ("absent", 1)])
def test_search(tmp_path, capsys, pattern, code):
    (tmp_path / "a.txt").write_text("TODO example")
    assert xprobe.main(["--root", str(tmp_path), "--search", pattern]) == code
    report = json.loads(capsys.readouterr().out)
    assert bool(report["matches"]) == (code == 0)


def test_existing_corpus(capsys):
    assert xprobe.main(["--corpus"]) == 0
    assert capsys.readouterr().out == xprobe.corpus_to_json(xprobe.known_bad_cases())


@pytest.mark.parametrize("field", ["errors", "skipped", "truncated"])
def test_partial(monkeypatch, capsys, field):
    report = {"matches": [], "errors": [], "skipped": [], "truncated": False}
    report[field] = True if field == "truncated" else [{"path": "p", "reason": "partial"}]
    monkeypatch.setattr(xprobe, "search_files", lambda *a, **k: report)
    assert xprobe.main(["--search", "x"]) == 2


def test_invalid_limit(capsys):
    assert xprobe.main(["--search", "x", "--max-bytes", "0"]) == 2
    assert capsys.readouterr().err == "ValueError\n"


def test_standalone_copy(tmp_path):
    script = tmp_path / "tool.py"
    script.write_bytes((Path(__file__).parents[1] / "xprobe.py").read_bytes())
    # Search a fixed input: scanning the copied tool itself couples this smoke
    # check to its source size and can legitimately hit the match limit.
    fixture = tmp_path / "config.env"
    fixture.write_text("PORT=8080\n", encoding="utf-8")
    result = run_cli(script, "--root", fixture, "--search", "PORT", python_options=("-S",), cwd=tmp_path, timeout=10)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert [(row["line"], row["match"]) for row in report["matches"]] == [(1, "PORT")]
    assert not report["truncated"]
