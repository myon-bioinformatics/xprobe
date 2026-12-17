"""Branch-trace provider contracts: actual CPython opcodes and CLI receipts."""
import dis, json, subprocess
from pathlib import Path

from scripts.branch_trace import BranchTrace, read_trace, static_arcs, trace_command


def test_large_conditional_in_loop_keeps_all_four_arcs(tmp_path):
    source = ("def visit(values):\n    total = 0\n    for value in values:\n"
              "        if value:\n" + "            total += 1\n" * 300
              + "    return total\n")
    path = str(tmp_path / "sample.py")
    code = compile(source, path, "exec")
    scope = {}
    exec(code, scope)
    visit = scope["visit"]
    assert any(i.opname == "EXTENDED_ARG" for i in dis.get_instructions(visit))
    expected = static_arcs(code)
    assert len(expected) == 4
    trace = BranchTrace([path])
    trace.start()
    try:
        assert visit([]) == 0
        assert len(trace.arcs[path]) == 1
        assert visit([False]) == 0
        assert len(trace.arcs[path]) == 3
        assert visit([True]) == 300
    finally:
        trace.stop()
    assert trace.arcs[path] == expected

    Path(path).write_text(source + "visit([False, True])\n", encoding="utf-8")
    dest = tmp_path / "trace.json"
    result = subprocess.run(trace_command(path, dest, [path]), capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    lines, arcs = read_trace(dest)[path]
    assert 4 in lines
    assert arcs == expected


def test_trace_cli_declares_arguments_and_rejects_invalid_targets(tmp_path):
    import sys

    entry = Path(__file__).resolve().parents[1] / "scripts/branch_trace.py"
    help_result = subprocess.run([sys.executable, "-S", str(entry), "--help"], capture_output=True, text=True)
    assert help_result.returncode == 0 and "targets" in help_result.stdout
    dest = tmp_path / "receipt.json"
    invalid = subprocess.run([sys.executable, "-S", str(entry), str(dest), '{}', 'unused.py'],
                             capture_output=True, text=True)
    assert invalid.returncode == 2 and not dest.exists()


def test_frame_entries_distinguish_ordinary_calls_and_resumptions(tmp_path):
    path = str((tmp_path / "sample.py").resolve())
    source = (
        "def ordinary():\n    return 1\n"
        "def stream():\n    yield 1\n    yield 2\n"
        "class Sample:\n    value = ordinary()\n"
        "ordinary()\nordinary()\nlist(stream())\n"
    )
    code = compile(source, path, "exec")
    assert BranchTrace([path]).entries is None
    trace = BranchTrace([path], count_entries=True)
    trace.start()
    try:
        exec(code, {})
    finally:
        trace.stop()
    assert trace.entries[path] == {
        "function": {"1:ordinary": 3},
        "resumable": {"3:stream": 3},
    }
    assert trace.lines[path]


def test_entry_receipt_is_opt_in_and_separate_from_branch_receipt(tmp_path):
    path = tmp_path / "sample.py"
    path.write_text("def f():\n    return 2\nf()\nf()\n", encoding="utf-8")
    dest = tmp_path / "trace.json"
    entries = tmp_path / "entries.json"
    result = subprocess.run(
        trace_command(str(path), dest, [str(path)], entry_counts=entries),
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    lines, arcs = read_trace(dest)[str(path.resolve())]
    assert lines and not arcs
    receipt = json.loads(entries.read_text(encoding="utf-8"))
    assert receipt == {
        "basis": "cpython_trace_call_events",
        "scope": "current_thread",
        "outcome": "returned",
        "entries": {str(path.resolve()): {"function": {"1:f": 2}, "resumable": {}}},
    }
    invalid = subprocess.run(
        trace_command(str(path), dest, [str(path)], entry_counts=dest),
        capture_output=True, text=True, timeout=30,
    )
    assert invalid.returncode == 2
    assert read_trace(dest)[str(path.resolve())] == (lines, arcs)


def test_successful_command_without_target_entry_and_raised_command(tmp_path):
    target = tmp_path / "target.py"
    target.write_text("def required():\n    return 1\n", encoding="utf-8")
    script = tmp_path / "driver.py"
    dest, entries = tmp_path / "trace.json", tmp_path / "entries.json"
    for command, status, count, outcome in (
        ("exec(compile(source, path, 'exec'), ns)", 0, 0, "returned"),
        ("exec(compile(source, path, 'exec'), ns); ns['required'](); raise ValueError('bad')",
         1, 1, "raised"),
    ):
        script.write_text(
            f"path = {str(target)!r}\nsource = open(path).read()\nns = {{}}\n{command}\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            trace_command(str(script), dest, [str(target)], entry_counts=entries),
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == status
        receipt = json.loads(entries.read_text(encoding="utf-8"))
        assert receipt["outcome"] == outcome
        assert receipt["entries"][str(target.resolve())]["function"].get("1:required", 0) == count
        assert read_trace(dest)[str(target.resolve())][0]  # Import/definition alone hits a line.
