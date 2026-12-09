"""Stdlib-only CPython branch measurement for tests and their CLI subprocesses."""
import argparse, dis, inspect, json, os, runpy, sys
from collections import Counter
from functools import cache
from pathlib import Path
from types import CodeType


def blocks(code):
    yield code
    for const in code.co_consts:
        if isinstance(const, CodeType):
            yield from blocks(const)


def executable_lines(code):
    return {line for block in blocks(code) for _, _, line in block.co_lines() if line}


def conditional(name):
    return name == "FOR_ITER" or name.startswith(
        ("POP_JUMP_IF_", "POP_JUMP_FORWARD_IF_", "POP_JUMP_BACKWARD_IF_", "JUMP_IF_")
    )


def identity(code):
    return f"{code.co_firstlineno}:{code.co_qualname}"


def static_arcs(code):
    arcs = set()
    for block in blocks(code):
        insns = list(dis.get_instructions(block))
        by_offset = {ins.offset: i for i, ins in enumerate(insns)}

        def successor(index):
            while insns[index].opname in {"CACHE", "EXTENDED_ARG", "RESUME", "END_FOR"}:
                index += 1
            return insns[index].offset

        for i, ins in enumerate(insns):
            if conditional(ins.opname):
                target = by_offset[ins.argval]
                # 3.13's exhausted FOR_ITER skips both END_FOR and its POP_TOP.
                if (ins.opname == "FOR_ITER" and insns[target].opname == "END_FOR"
                        and insns[target + 1].opname == "POP_TOP"
                        and sys.version_info[:2] == (3, 13)):
                    target += 2
                for dst in (successor(i + 1), successor(target)):
                    arcs.add((identity(block), ins.offset, dst))
    return arcs


_realpath = cache(os.path.realpath)


class BranchTrace:
    def __init__(self, targets, *, count_entries=False):
        self.lines = {_realpath(path): set() for path in targets}
        self.arcs = {path: set() for path in self.lines}
        # A set of lines proves presence, not multiplicity. Count only when
        # requested, in the same trace pass. A resumed generator/coroutine
        # raises a CPython "call" trace event too; never count it as a new call.
        self.entries = ({path: {"function": Counter(), "resumable": Counter()}
                         for path in self.lines} if count_entries else None)

    def start(self):
        self.previous = sys.gettrace()
        # CPython 3.12 enables opcode events only if a live frame requests
        # them at settrace time. This short-lived frame suffices.
        if sys.version_info[:2] == (3, 12):
            sys._getframe().f_trace_opcodes = True
        sys.settrace(self._call)

    def stop(self):
        sys.settrace(self.previous)

    def _call(self, frame, event, arg):
        path = _realpath(frame.f_code.co_filename)
        if path not in self.lines:
            if self.previous is not None:
                return self.previous(frame, event, arg)
            return None
        frame.f_trace_opcodes = True
        code = frame.f_code
        ident = identity(code)
        if self.entries is not None and event == "call" and code.co_flags & inspect.CO_OPTIMIZED:
            resumable = code.co_flags & (inspect.CO_GENERATOR | inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR)
            self.entries[path]["resumable" if resumable else "function"][ident] += 1
        pending = None

        def record(frame, event, arg):
            nonlocal pending
            if event == "line":
                # Re-arm after CPython attaches the local trace to the frame.
                frame.f_trace_opcodes = True
                self.lines[path].add(frame.f_lineno)
            elif event == "opcode":
                offset = frame.f_lasti
                # Tracers may report the prefix instead of the instruction.
                while code.co_code[offset] == dis.EXTENDED_ARG:
                    offset += 2
                if pending is not None and pending != offset:
                    self.arcs[path].add((ident, pending, offset))
                pending = offset if conditional(dis.opname[code.co_code[offset]]) else None
            elif event == "exception":
                pending = None
            return record

        return record


def trace_command(script, dest, targets, *args, entry_counts=None):
    options = [] if entry_counts is None else [f"--entry-counts={entry_counts}"]
    return [sys.executable, "-S", __file__, *options, str(dest), json.dumps(targets), str(script), *args]


def read_trace(dest):
    data = json.loads(Path(dest).read_text(encoding="utf-8"))
    return {path: (set(lines), set(map(tuple, arcs))) for path, (lines, arcs) in data.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry-counts", type=Path, help="optional local JSON receipt of Python frame entries")
    parser.add_argument("dest", type=Path, help="trace receipt JSON path")
    parser.add_argument("targets", type=json.loads, help="JSON array of target source paths")
    parser.add_argument("script", help="Python script to execute")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="arguments forwarded to the script")
    args = parser.parse_args(argv)
    if not isinstance(args.targets, list) or not all(isinstance(path, str) for path in args.targets):
        parser.error("targets must be a JSON array of paths")
    if args.entry_counts is not None and args.entry_counts.resolve() == args.dest.resolve():
        parser.error("entry-counts and branch trace destinations must be distinct")
    sys.argv = [args.script, *args.args]
    sys.path[0] = os.getcwd()
    trace = BranchTrace(args.targets, count_entries=args.entry_counts is not None)
    trace.start()
    try:
        runpy.run_path(args.script, run_name="__main__")
    finally:
        trace.stop()
        data = {p: (sorted(trace.lines[p]), sorted(trace.arcs[p])) for p in trace.lines}
        args.dest.write_text(json.dumps(data), encoding="utf-8")
        if args.entry_counts is not None:
            # Scope is explicit: no C functions, module/class bodies, other
            # threads, child processes, or activity outside this trace.
            # A raised exception (including SystemExit) is not a normal return.
            receipt = {"basis": "cpython_trace_call_events", "scope": "current_thread",
                       "outcome": "returned" if sys.exc_info()[0] is None else "raised",
                       "entries": trace.entries}
            args.entry_counts.write_text(json.dumps(receipt, sort_keys=True), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
