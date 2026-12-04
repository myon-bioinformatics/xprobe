"""Branch-trace provider contracts: actual CPython opcodes and CLI receipts."""
import dis
import subprocess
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
