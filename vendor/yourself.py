"""Read-only environment facts, using the standard library only.

No network requests (except the opt-in ``reach`` / ``--reach`` TLS handshake),
package installation or project-file content reads.
Fixed version commands are available only through explicit opt-in diagnostics.
Import is inert. Directory observations are explicitly requested and bounded.
"""

import hashlib, json, os, platform, re, shutil, stat, subprocess, sys
from bisect import insort; from pathlib import Path

__version__ = "0.6.0"
__all__ = ["collect", "directory_summary", "directory_inventory", "to_json", "to_markdown", "to_text",
           "command_inventory", "workspace_facts", "listener_ports", "diagnose",
           "network_facts", "container_facts", "probe", "probe_all", "hosts_facts", "no_proxy_covers",
           "resource_facts", "cgroup_v2_facts", "clock_facts", "session_facts", "process_facts", "process_usage", "process_peak_rss", "process_resident_rss", "process_rss_snapshot", "runner_fingerprint", "runner_fingerprint_summary",
           "reach", "runtime_facts", "python_packages",
           "main"]


def directory_summary(path, *, sample_size=10):
    """Count immediate entry types and return a sorted, bounded name sample.

    No recursion or file-content reads. Symlinks are counted without following
    them. Invalid roots raise; individual entry errors are reported. Paths and
    names can be sensitive; callers choose whether to include this observation.
    """
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 0:
        raise ValueError("sample_size must be a non-negative integer")
    path = Path(path)
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise ValueError("path must be a directory, not a symlink")
    counts = {"files": 0, "directories": 0, "symlinks": 0, "other": 0}
    names = []
    errors = []
    with os.scandir(path) as entries:
        for entry in entries:
            # Keep only the lexicographically smallest sample, not all names.
            if sample_size and (len(names) < sample_size or entry.name < names[-1]):
                insort(names, entry.name)
                if len(names) > sample_size:
                    names.pop()
            try:
                if entry.is_symlink():
                    kind = "symlinks"
                elif entry.is_dir(follow_symlinks=False):
                    kind = "directories"
                elif entry.is_file(follow_symlinks=False):
                    kind = "files"
                else:
                    kind = "other"
                counts[kind] += 1
            except OSError as error:
                errors.append({"name": entry.name, "reason": type(error).__name__})
    return {"path": str(path.absolute()), "counts": counts, "sample": names,
            "errors": sorted(errors, key=lambda item: item["name"])}


def directory_inventory(path, *, max_entries=4096, max_depth=12):
    """Observe bounded relative-path metadata, including ignored/generated files.

    This is an opt-in inventory of a caller-selected, trusted, quiescent
    directory, not a filesystem sandbox or an atomic snapshot. No file contents,
    link targets or absolute paths are returned. Links and Windows reparse
    points are recorded but not followed below the root. File size and mtime_ns
    are observations, not content identity or proof of access.
    Incomplete scans (entry/depth limits or I/O errors) must not be used to
    assert absence. A directory at the depth limit is conservatively unobserved.
    """
    for name, value in (("max_entries", max_entries), ("max_depth", max_depth)):
        if type(value) is not int or value < 1:
            raise ValueError(name + " must be a positive integer")
    root = Path(path)

    def reparse(info):
        return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)

    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or reparse(info):
        raise ValueError("path must be a directory, not a symlink or reparse point")
    rows, errors, pending = [], [], [(root, 0)]
    visited = 0
    limits = set()
    while pending:
        directory, depth = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if visited == max_entries:
                        limits.add("max_entries")
                        break
                    visited += 1
                    child = directory / entry.name
                    relative = child.relative_to(root).as_posix()
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError as error:
                        errors.append({"path": relative, "reason": type(error).__name__})
                        continue
                    row = {"path": relative}
                    if stat.S_ISLNK(info.st_mode):
                        row["kind"] = "symlink"
                    elif reparse(info):
                        row["kind"] = "reparse_point"
                    elif stat.S_ISDIR(info.st_mode):
                        row["kind"] = "directory"
                        if depth + 1 < max_depth:
                            pending.append((child, depth + 1))
                        else:
                            limits.add("max_depth")
                    elif stat.S_ISREG(info.st_mode):
                        row.update(kind="file", size=info.st_size, mtime_ns=info.st_mtime_ns)
                    else:
                        row["kind"] = "other"
                    rows.append(row)
        except OSError as error:
            errors.append({"path": directory.relative_to(root).as_posix(),
                           "reason": type(error).__name__})
        if "max_entries" in limits:
            break
    return {"schema_version": 1, "complete": not errors and not limits,
            "visited": visited, "limits": sorted(limits),
            "entries": sorted(rows, key=lambda row: row["path"]),
            "errors": sorted(errors, key=lambda row: (row["path"], row["reason"]))}


def collect(*, directory=None, sample_size=10, include_host=False):
    """Observe OS/runtime facts; optional host name and shallow directory data.

    No environment variable dump, username, IP, Git identity or inferred project
    facts. Host name is opt-in to keep the default report easy to share.
    Stable key order; values reflect the current environment, not a fixed fixture.
    """
    facts = {"schema_version": 1,
             "os": {"system": platform.system(), "release": platform.release(),
                    "machine": platform.machine()},
             "runtime": {"implementation": platform.python_implementation(),
                         "version": platform.python_version(),
                         "bits": 64 if sys.maxsize > 2 ** 32 else 32},
             "host": {"name": platform.node()} if include_host else None,
             "directory": None}
    if directory is not None:
        facts["directory"] = directory_summary(directory, sample_size=sample_size)
    return facts


def to_json(facts):
    """Serialize facts as deterministic Unicode JSON; reject non-finite numbers."""
    return json.dumps(facts, ensure_ascii=False, sort_keys=True, indent=2,
                      allow_nan=False) + "\n"


def _cell(value):
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return "".join("\\u%04x" % ord(c) if ord(c) < 32 or ord(c) == 127 else c
                   for c in text).replace("|", "&#124;").replace("`", "&#96;")


def to_markdown(facts):
    """Render collect() facts as a concise Markdown report without raw controls."""
    rows = ["# Environment", "", "| Fact | Observed value |", "| --- | --- |"]
    for section in ("os", "runtime", "host"):
        for key, value in (facts.get(section) or {}).items():
            rows.append("| " + _cell(section + "." + key) + " | " + _cell(value) + " |")
    directory = facts.get("directory")
    if directory is not None:
        rows.extend(["", "## Directory (immediate entries only)", "",
                     "Path: " + _cell(directory["path"]), "",
                     "Counts: " + _cell(directory["counts"]), "",
                     "Sample: " + _cell(directory["sample"]), "",
                     "Errors: " + _cell(directory["errors"])])
    if "commands" in facts:
        rows.extend(["", "## Tools", "", "| Tool | Observation |", "| --- | --- |"])
        for tool in facts["commands"]:
            observed = tool["version"] or ("available; " + tool["status"] if tool["available"] else "not found")
            rows.append("| " + _cell(tool["name"]) + " | " + _cell(observed) + " |")
    for key in ("os_release", "workspace", "listeners"):
        if facts.get(key) is not None:
            rows.extend(["", key + ": " + _cell(facts[key])])
    packages = facts.get("python_packages")
    if packages is not None:
        rows.extend(["", "## Python packages", "", "| Fact | Observed value |", "| --- | --- |"])
        for key in ("count", "installers", "complete", "errors"):
            rows.append("| " + key + " | " + _cell(packages[key]) + " |")
    return "\n".join(rows) + "\n"


# Fixed observation-only commands: no shell, arbitrary argv, service startup,
# builds, package installation, Docker daemon access, or compiler invocation.
_COMMANDS = {
    'python': ('--version',), 'git': ('--version',), 'docker': ('--version',),
    'node': ('--version',), 'cmake': ('--version',), 'ninja': ('--version',),
    'gcc': ('--version',), 'g++': ('--version',), 'clang': ('--version',), 'rg': ('--version',),
    'flutter': None, 'dart': None, 'npm': None, 'pytest': None, 'goma': None, 'gomacc': None,
    'gh': None, 'uv': None, 'pip': None, 'pipx': None, 'npx': None, 'pnpm': None, 'yarn': None,
    'playwright': None, 'actionlint': None, 'jq': None, 'curl': None, 'ffmpeg': None,
    'magick': None, 'tsc': None, 'nvidia-smi': None, 'make': None, 'java': None, 'go': None,
    'rustc': None, 'cargo': None, 'deno': None, 'bun': None, 'chromium': None,
    'google-chrome': None, 'firefox': None, 'xclip': None, 'xsel': None, 'wl-copy': None,
    'pbcopy': None, 'sqlite3': None, 'psql': None, 'kubectl': None, 'terraform': None,
    'aws': None, 'gcloud': None, 'podman': None, 'nerdctl': None, 'helm': None, 'kind': None,
    'minikube': None, 'mise': None, 'asdf': None, 'just': None, 'ssh': None, 'wget': None,
    'zip': None, 'unzip': None, 'tar': None, 'ruff': ('--version',), 'poetry': None,
    'pdm': None, 'pixi': None, 'task': None, 'brew': None, 'bash': None, 'zsh': None,
    'fish': None, 'git-lfs': None, 'mvn': None, 'gradle': None, 'ruby': None, 'bundle': None,
    'mix': None, 'nix': None, 'rye': None, 'conda': None, 'winget': None, 'apt': None,
    'dnf': None, 'yum': None, 'pacman': None, 'scoop': None, 'choco': None, 'gem': None,
    'swift': None, 'bazel': None, 'meson': None, 'mypy': None, 'grep': None, 'sed': None,
    'awk': None, 'find': None, 'fd': None, 'ag': None, 'ack': None, 'tree': None, 'fzf': None,
    'pipenv': None, 'mamba': None, 'virtualenv': None, 'black': None, 'corepack': None,
    'javac': None, 'php': None, 'composer': None, 'elixir': None, 'gzip': None, 'bzip2': None,
    'xz': None, 'zstd': None, '7z': None, 'patch': None, 'diff': None, 'rsync': None,
    'docker-compose': None, 'podman-compose': None, 'yq': None,
}
_MARKERS = (
    'pyproject.toml', 'requirements.txt', 'package.json', 'pubspec.yaml', 'Dockerfile',
    'compose.yaml', 'docker-compose.yml', 'CMakeLists.txt', 'BUILD.gn', 'WORKSPACE', '.goma',
    'Makefile', 'Cargo.toml', 'go.mod', 'tsconfig.json', 'pnpm-workspace.yaml', 'deno.json',
    'tox.ini', 'noxfile.py', 'justfile', 'Taskfile.yml', 'flake.nix', 'pixi.toml', 'Brewfile',
    '.python-version', '.node-version', '.tool-versions', '.mise.toml', 'poetry.lock',
    'pdm.lock', 'uv.lock', 'Pipfile', '.venv', 'pom.xml', 'build.gradle', 'build.gradle.kts',
    'Gemfile', 'mix.exs', 'default.nix', 'Taskfile.yaml', 'bun.lockb', 'bunfig.toml',
    'Rakefile', 'build.sbt', '.pre-commit-config.yaml', 'mise.toml', 'ruff.toml', '.ruff.toml',
)
_MARKER_ALIASES = {'justfile': ('justfile', 'Justfile')}
_DIRECTORY_MARKERS = frozenset(('.goma', '.venv'))


def command_inventory(names=None, *, versions=False, timeout=2, environ=None):
    """Find fixed tool names; version execution is explicit opt-in.

    Runs only fixed version argv with shell=False, stdin disabled, no cwd
    override and a timeout. Reports numeric versions, never command output,
    paths, environment values, stdout or stderr. PATH executables must be trusted;
    a malicious/replaced binary cannot be made read-only by its argv.
    An explicit environ supplies PATH for discovery and the child environment;
    Python itself still refers to the interpreter running this observation.
    """
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 30:
        raise ValueError('timeout must be a finite number in (0, 30]')
    if isinstance(names, str):
        raise TypeError('names must be a sequence, not a string')
    names = tuple(_COMMANDS) if names is None else tuple(names)
    if any(not isinstance(n, str) or n not in _COMMANDS for n in names):
        raise ValueError('unsupported command name')
    rows = []
    lookup = {} if environ is None else {'path': environ.get('PATH', os.defpath)}
    for name in sorted(set(names)):
        executable = sys.executable if name == 'python' else shutil.which(name, **lookup)
        item = {'name': name, 'available': bool(executable), 'version': None,
                'status': 'not_found' if not executable else 'not_requested'}
        args = _COMMANDS[name]
        if executable and versions:
            if args is None:
                item['status'] = 'presence_only'
            else:
                try:
                    observed = subprocess.run([executable, *args], shell=False,
                                              stdin=subprocess.DEVNULL,
                                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                              timeout=timeout, check=False, env=environ)
                    # Only a numeric version escapes the observation boundary.
                    if name == 'node':
                        # Node's fixed version command emits a single v-prefixed
                        # version on stdout; diagnostic numbers are not evidence.
                        version = (re.fullmatch(rb'v(\d+(?:\.\d+){1,3})', observed.stdout.strip())
                                   if len(observed.stdout) <= 8192 else None)
                    elif name == 'git':
                        # Git's first stdout line is the version record; ignore
                        # diagnostics and normalize known Windows/Apple suffixes.
                        version = (re.fullmatch(
                            rb'git version ([0-9]{1,10}(?:\.[0-9]{1,10}){1,3})'
                            rb'(?:\.windows\.[0-9]{1,10}| \(Apple Git-[0-9]{1,10}(?:\.[0-9]{1,10})*\))?',
                            observed.stdout.split(b'\n', 1)[0].strip())
                            if len(observed.stdout) <= 8192 else None)
                    else:
                        output = (observed.stdout + b'\n' + observed.stderr)[:8192]
                        version = re.search(rb'(?<![\w.])v?(\d+(?:\.\d+){1,3})(?![\w.])', output)
                    if observed.returncode:
                        item['status'] = 'nonzero_exit'
                    elif version:
                        item['version'] = version.group(1).decode('ascii')
                        item['status'] = 'measured'
                    else:
                        item['status'] = 'unrecognized_version'
                except subprocess.TimeoutExpired:
                    item['status'] = 'timeout'
                except OSError:
                    item['status'] = 'execution_error'
        rows.append(item)
    return rows


def workspace_facts(path):
    """Observe project marker presence and disk capacity without content reads.

    No Git identity, dependency parsing or recursive inventory. Marker files are
    lstat-ed only; symlinks do not count as files. Disk facts are byte counts.
    Match actual directory-entry spellings on every filesystem. Only registered
    aliases are accepted; justfile/Justfile yield one canonical 'justfile'.
    """
    root = Path(path)
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError('workspace must be a directory, not a symlink')
    markers, errors = [], []
    try:
        entries = {entry.name for entry in root.iterdir()}
    except OSError as error:
        entries = set()
        errors.append({'marker': 'workspace', 'reason': type(error).__name__})
    for name in _MARKERS:
        for spelling in _MARKER_ALIASES.get(name, (name,)):
            if spelling not in entries:
                continue
            try:
                mode = (root / spelling).lstat().st_mode
                if stat.S_ISREG(mode) or (name in _DIRECTORY_MARKERS and stat.S_ISDIR(mode)):
                    markers.append(name)
                    break
            except FileNotFoundError:
                continue  # Entry disappeared after listing.
            except OSError as error:
                errors.append({'marker': spelling, 'reason': type(error).__name__})
    try:
        disk = shutil.disk_usage(root)
        storage = {'total_bytes': disk.total, 'used_bytes': disk.used,
                   'free_bytes': disk.free}
    except OSError as error:
        storage = None
        errors.append({'marker': 'storage', 'reason': type(error).__name__})
    return {'markers': markers, 'storage': storage, 'errors': errors}


def _proc_address(text, family):
    """Decode a /proc/net/tcp{,6} local address (host byte order per 32-bit word)."""
    import ipaddress
    raw = bytes.fromhex(text)
    if family == 'tcp':
        return str(ipaddress.IPv4Address(raw[::-1]))
    words = b''.join(raw[i:i + 4][::-1] for i in range(0, 16, 4))
    if words[:12] == b'\x00' * 10 + b'\xff\xff':
        return '::ffff:' + str(ipaddress.IPv4Address(words[12:]))
    return str(ipaddress.IPv6Address(words))


def listener_ports(*, proc_root='/proc', addresses=False):
    """Read Linux proc TCP LISTEN ports; never connect, scan or name processes.

    With addresses=True also return each local bind address, so "listens on
    127.0.0.1 only" versus "all interfaces" is visible (a frequent localhost /
    container port-mapping problem). Bind addresses are local facts.

    Unsupported platforms return measured=False. No port scan, PID ownership,
    UDP inference, remote connections or network commands. Restricted proc data
    is represented as an error; an empty observed table is distinct.
    """
    if platform.system() != 'Linux':
        result = {'measured': False, 'tcp_ports': [], 'errors': ['unsupported_platform']}
        if addresses:
            result['bindings'] = []
        return result
    ports, errors, observed, bindings = set(), [], 0, set()
    for name in ('tcp', 'tcp6'):
        try:
            with (Path(proc_root) / 'net' / name).open('r', encoding='ascii') as stream:
                next(stream, None)
                for line in stream:
                    fields = line.split()
                    if len(fields) < 4 or fields[3] != '0A':
                        continue
                    try:
                        port = int(fields[1].rsplit(':', 1)[1], 16)
                    except (ValueError, IndexError):
                        errors.append('malformed_' + name)
                        continue
                    if 0 <= port <= 65535:
                        ports.add(port)
                        if addresses:
                            try:
                                bindings.add((port, _proc_address(fields[1].rsplit(':', 1)[0], name)))
                            except ValueError:
                                errors.append('malformed_' + name)
                    else:
                        errors.append('malformed_' + name)
            observed += 1
        except (OSError, UnicodeError) as error:
            errors.append(name + ':' + type(error).__name__)
    result = {'measured': observed > 0, 'tcp_ports': sorted(ports),
              'errors': sorted(set(errors))}
    if addresses:
        result['bindings'] = [{'port': port, 'address': address} for port, address in sorted(bindings)]
    return result


def diagnose(*, directory=None, include_host=False, versions=False,
             ports=False, commands=None, timeout=2):
    """Compact AI environment context; no environment changes or repairs.

    Defaults to tool presence only. Version commands and proc listener reads
    each require their own opt-in. Workspace inspection requires a directory.
    Does not import project code, read configs, inspect Git or contact a daemon.
    """
    facts = collect(include_host=include_host)
    facts['commands'] = command_inventory(commands, versions=versions, timeout=timeout)
    facts['workspace'] = workspace_facts(directory) if directory is not None else None
    facts['listeners'] = listener_ports() if ports else None
    facts['os_release'] = None
    if facts['os']['system'] == 'Linux':
        try:
            release = platform.freedesktop_os_release()
            facts['os_release'] = {k: release[k] for k in ('ID', 'VERSION_ID') if k in release}
        except (OSError, UnicodeError):
            pass
    return facts


def _hex_ipv4(value):
    """/proc/net/route stores IPv4 little-endian hex."""
    raw = int(value, 16)
    return ".".join(str((raw >> shift) & 255) for shift in (0, 8, 16, 24))


_LOOPBACK_NAMES = ("localhost", "127.0.0.1", "::1")


def no_proxy_covers(value=None):
    """Whether NO_PROXY exempts each loopback name (the value itself is never returned).

    With HTTPS_PROXY set and localhost missing from NO_PROXY, a local dev
    server is reached through the proxy and fails. Accepts "*", exact names,
    leading-dot/wildcard forms of localhost and CIDR ranges such as 127.0.0.0/8.
    """
    import ipaddress
    if value is None:
        value = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    tokens = {t.strip().lower().strip("[]") for t in value.replace(" ", ",").split(",") if t.strip()}
    covers = {}
    for name in _LOOPBACK_NAMES:
        hit = "*" in tokens or name in tokens
        if not hit and name == "localhost":
            hit = bool(tokens & {".localhost", "*.localhost"})
        if not hit and name != "localhost":
            for token in tokens:
                try:
                    hit = ipaddress.ip_address(name) in ipaddress.ip_network(token, strict=False)
                except ValueError:
                    continue
                if hit:
                    break
        covers[name] = hit
    return covers


def network_facts(*, proc_root="/proc", sys_root="/sys", etc_root="/etc", _ipv6=None):
    """Local network configuration from files only: no packets, DNS or commands.

    Host name, interfaces with state, IPv4/IPv6 addresses, default route and
    DNS servers. Proxy settings are reported as set/unset only, because their
    values can carry credentials. Unreadable sources are listed in errors.
    """
    proc, sysfs, etc = Path(proc_root), Path(sys_root), Path(etc_root)
    facts = {"hostname": platform.node(), "interfaces": [], "ipv4": [], "ipv6": [],
             "default_route": None, "dns": {"nameservers": [], "search": []},
             "proxy_set": {name: bool(os.environ.get(name) or os.environ.get(name.lower()))
                           for name in ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY")},
             "no_proxy_covers": no_proxy_covers(), "errors": []}
    try:
        for entry in sorted((sysfs / "class" / "net").iterdir()):
            try:
                state = (entry / "operstate").read_text(encoding="ascii").strip()
            except OSError:
                state = "unknown"
            facts["interfaces"].append({"name": entry.name, "state": state})
    except OSError as error:
        facts["errors"].append("interfaces:" + type(error).__name__)
    try:
        # fib_trie lists every address; "/32 host LOCAL" marks one of ours.
        previous = None
        for line in (proc / "net" / "fib_trie").read_text(encoding="ascii").splitlines():
            match = re.search(r"\|-- (\d+\.\d+\.\d+\.\d+)$", line)
            if match:
                previous = match.group(1)
            elif "/32 host LOCAL" in line and previous and previous not in facts["ipv4"]:
                facts["ipv4"].append(previous)
    except OSError as error:
        facts["errors"].append("ipv4:" + type(error).__name__)
    rows, reason = _ipv6_observation(proc) if _ipv6 is None else _ipv6
    facts["ipv6"] = [row.copy() for row in rows]
    if reason not in (None, "FileNotFoundError"):
        facts["errors"].append("ipv6:" + reason)
    try:
        for line in (proc / "net" / "route").read_text(encoding="ascii").splitlines()[1:]:
            fields = line.split()
            if len(fields) >= 3 and fields[1] == "00000000":
                facts["default_route"] = {"interface": fields[0], "gateway": _hex_ipv4(fields[2])}
                break
    except (OSError, ValueError) as error:
        facts["errors"].append("route:" + type(error).__name__)
    try:
        for line in (etc / "resolv.conf").read_text(encoding="utf-8", errors="replace").splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[0] == "nameserver":
                facts["dns"]["nameservers"].append(fields[1])
            elif fields and fields[0] in ("search", "domain"):
                facts["dns"]["search"].extend(fields[1:])
    except OSError as error:
        facts["errors"].append("dns:" + type(error).__name__)
    return facts


def container_facts(*, proc_root="/proc", root="/"):
    """Container / VM hints from marker files, cgroups and CPU flags only."""
    proc, base = Path(proc_root), Path(root)
    kinds = []
    if (base / ".dockerenv").exists():
        kinds.append("docker")
    if (base / "run" / ".containerenv").exists():
        kinds.append("podman")
    try:
        cgroup = (proc / "1" / "cgroup").read_text(encoding="utf-8", errors="replace")
        for marker, kind in (("docker", "docker"), ("kubepods", "kubernetes"),
                             ("containerd", "containerd"), ("lxc", "lxc")):
            if marker in cgroup and kind not in kinds:
                kinds.append(kind)
    except OSError:
        pass
    declared = os.environ.get("container")  # systemd convention (podman, lxc, ...)
    if declared and re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", declared) and declared not in kinds:
        kinds.append(declared)
    if os.environ.get("KUBERNETES_SERVICE_HOST") and "kubernetes" not in kinds:
        kinds.append("kubernetes")
    try:
        virtualized = " hypervisor" in (proc / "cpuinfo").read_text(encoding="ascii", errors="replace")
    except OSError:
        virtualized = None
    return {"in_container": bool(kinds), "kinds": kinds, "virtualized": virtualized, "wsl": _wsl_kind(proc)}


def _wsl_kind(proc):
    """'wsl2' / 'wsl1' from the kernel release, else None. WSL is a VM or a
    compatibility layer, not a container, so it never sets in_container."""
    for path in (proc / "sys" / "kernel" / "osrelease", proc / "version"):
        try:
            text = path.read_text(encoding="ascii", errors="replace").lower()
        except OSError:
            continue
        if "wsl2" in text or "microsoft-standard" in text:
            return "wsl2"
        if "microsoft" in text or "wsl" in text:
            return "wsl1"
        return None
    return None


# Fixed probes run by default (shell=False, bounded time and output). Their
# point is "does this work here?", so a failure is a result, not an error.
_PROBES = {
    "docker.context": ("docker", "context", "show"),
    "docker.server": ("docker", "version", "--format", "{{.Server.Version}}"),
    "docker.networks": ("docker", "network", "ls", "--format", "{{.Name}} {{.Driver}} {{.Scope}}"),
    "docker.bridge": ("docker", "network", "inspect", "bridge", "--format",
                      "{{range .IPAM.Config}}{{.Subnet}} gw={{.Gateway}} {{end}}"),
    "docker.containers": ("docker", "ps", "-a", "--format", "{{.Names}} {{.Image}} {{.State}} {{.Ports}}"),
    "docker.images": ("docker", "images", "--format", "{{.Repository}}:{{.Tag}} {{.Size}}"),
    # The address the system resolver (nsswitch, not only /etc/hosts) gives first.
    "localhost.resolves_to": ("getent", "hosts", "localhost"),
    "gpu": ("nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"),
}


def probe(argv, *, timeout=3, max_lines=20):
    """Run one fixed argv; ok is True only for exit 0. Output is bounded."""
    return _run_probe(argv, bool(shutil.which(argv[0])), timeout, max_lines)


def _run_probe(argv, available, timeout, max_lines=20):
    if not available:
        return {"ok": False, "lines": [], "error": "not_installed"}
    try:
        done = subprocess.run(list(argv), shell=False, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "lines": [], "error": "timeout"}
    except OSError as error:
        return {"ok": False, "lines": [], "error": type(error).__name__}
    text = done.stdout[:65536].decode("utf-8", "replace")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    result = {"ok": done.returncode == 0, "lines": lines[:max_lines], "truncated": len(lines) > max_lines}
    if done.returncode:
        first = next((l.strip() for l in done.stderr[:4096].decode("utf-8", "replace").splitlines() if l.strip()), "")
        result["error"] = first[:200] or "exit %d" % done.returncode
    return result


def probe_all(names=None, *, timeout=3, inventory=()):
    """Reuse presence from this invocation's command_inventory, never prior probe output."""
    names = tuple(_PROBES) if names is None else tuple(names)
    if any(n not in _PROBES for n in names):
        raise ValueError("unsupported probe name")
    present = {row["name"]: row["available"] for row in inventory}
    results = {}
    for name in dict.fromkeys(names):
        argv = _PROBES[name]
        tool = argv[0]
        if tool not in present:
            present[tool] = bool(shutil.which(tool))
        results[name] = _run_probe(argv, present[tool], timeout)
    return results


def hosts_facts(*, etc_root="/etc", proc_root="/proc", _ipv6=None):
    """What /etc/hosts maps localhost-like names to (no DNS lookup).

    'localhost' can mean 127.0.0.1 or ::1; a server bound to only one of them
    is unreachable through the other, so both mappings are shown.
    """
    wanted = ("localhost", "host.docker.internal", "gateway.docker.internal")
    found = {name: [] for name in wanted}
    is_default_etc = (Path(etc_root) == Path("/etc"))
    hosts_path = Path(etc_root) / "hosts"
    if is_default_etc and not hosts_path.exists() and platform.system() == "Windows":
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        win_path = Path(system_root) / "System32" / "drivers" / "etc" / "hosts"
        if win_path.exists():
            hosts_path = win_path
    try:
        for line in hosts_path.read_text(encoding="utf-8", errors="replace").splitlines():
            fields = line.split("#", 1)[0].split()
            for name in fields[1:]:
                if name in found and fields[0] not in found[name]:
                    found[name].append(fields[0])
    except OSError as error:
        return {"measured": False, "error": type(error).__name__, "names": found,
                "ipv6_loopback": _ipv6_loopback(proc_root, observation=_ipv6)}
    return {"measured": True, "names": found, "ipv6_loopback": _ipv6_loopback(proc_root, observation=_ipv6)}


def _ipv6_observation(proc_root):
    """Read one local IPv6 table; preserve missing, denied and malformed evidence."""
    try:
        text = (Path(proc_root) / "net" / "if_inet6").read_text(encoding="ascii")
    except (OSError, UnicodeError) as error:
        return [], type(error).__name__
    rows, reason = [], None
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 6 or not re.fullmatch(r"[0-9a-fA-F]{32}", fields[0]):
            reason = "invalid_record"
            continue
        raw = fields[0].lower()
        rows.append({"address": ":".join(raw[i:i + 4] for i in range(0, 32, 4)),
                     "interface": fields[5]})
    return rows, reason


def _ipv6_loopback(proc_root, *, observation=None):
    """True when ::1 is observed; missing Linux table is false, unknown is None."""
    if platform.system() != "Linux":
        return None
    rows, reason = _ipv6_observation(proc_root) if observation is None else observation
    if any(row["address"] == "0000:0000:0000:0000:0000:0000:0000:0001" for row in rows):
        return True
    return False if reason in (None, "FileNotFoundError") else None


def _read(path):
    try:
        return Path(path).read_text(encoding='utf-8', errors='replace').strip()
    except OSError:
        return None


_CGROUP_V2_FIELDS = ("cpu.stat", "cpu.max", "memory.current", "memory.peak",
                     "memory.max", "memory.events")


def cgroup_v2_facts(root, *, fields=_CGROUP_V2_FIELDS):
    """Read only requested cgroup v2 counters in an explicitly supplied scope.

    Each selected file is read at most once, without discovering a host path.
    Explicit roots also support offline fixtures on any OS. Values are sequential
    observations, not an atomic snapshot, host RAM, or proof of cgroup identity.
    A missing scope, denied read or malformed counter is not a measured zero.
    """
    names = tuple(dict.fromkeys(fields))
    if any(name not in _CGROUP_V2_FIELDS for name in names):
        raise ValueError("unknown cgroup v2 field")
    if root is None:
        reason = "not_observed" if sys.platform == "linux" else "unsupported_platform"
        return {name: _soft_err(reason) for name in names}
    root = Path(root)
    result = {}
    for name in names:
        try:
            with (root / name).open("rb") as stream:
                data = stream.read(65537)
            if len(data) > 65536:
                result[name] = _soft_err("observation_limit")
                continue
            value = _parse_cgroup_v2(name, data.decode("ascii").strip())
            result[name] = _soft_ok(value)
        except OSError as error:
            result[name] = _soft_err(type(error).__name__)
        except ValueError:
            result[name] = _soft_err("invalid_counter")
    return result


def _parse_cgroup_v2(name, text):
    def nonnegative(value):
        if not re.fullmatch(r"[0-9]+", value):
            raise ValueError("invalid counter")
        return int(value)

    if name in ("cpu.stat", "memory.events"):
        result = {}
        for line in text.splitlines():
            key, number = line.split()
            if not re.fullmatch(r"[a-z][a-z0-9_]*", key) or key in result:
                raise ValueError("invalid counter key")
            result[key] = nonnegative(number)
        if not result:
            raise ValueError("empty counter")
        return result
    if name == "cpu.max":
        quota, period = text.split()
        quota = None if quota == "max" else nonnegative(quota)
        period = nonnegative(period)
        if period == 0 or quota == 0:
            raise ValueError("invalid quota")
        return {"quota_usec": quota, "period_usec": period}
    return "max" if name == "memory.max" and text == "max" else nonnegative(text)



def resource_facts(*, proc_root="/proc", cgroup_root="/sys/fs/cgroup"):
    """CPU, memory, load, uptime, container (cgroup v1/v2) limits, open-file limit."""
    proc, cg = Path(proc_root), Path(cgroup_root)
    facts = {"cpus": os.cpu_count(), "usable_cpus": None, "cpu_limit": None,
             "memory_total_bytes": None, "memory_available_bytes": None, "swap_total_bytes": None,
             "memory_limit_bytes": None, "load": None, "uptime_seconds": None, "open_files_limit": None}
    if hasattr(os, "sched_getaffinity"):
        try:
            facts["usable_cpus"] = len(os.sched_getaffinity(0))
        except OSError:
            pass
    for line in (_read(proc / "meminfo") or "").splitlines():
        key, _, rest = line.partition(":")
        target = {"MemTotal": "memory_total_bytes", "MemAvailable": "memory_available_bytes",
                  "SwapTotal": "swap_total_bytes"}.get(key)
        value = rest.split()
        # proc meminfo reports ASCII decimal kB; reject values outside uint64 bytes.
        if target and len(value) == 2 and value[1] == "kB" and re.fullmatch(r"[0-9]{1,17}", value[0]):
            number = int(value[0]) * 1024
            if number < 2 ** 64:
                facts[target] = number
    loadavg = (_read(proc / "loadavg") or "").split()
    # Preserve the observed decimal strings; a malformed triplet is not load data.
    if len(loadavg) >= 3 and all(re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,20})?", token)
                                 for token in loadavg[:3]):
        facts["load"] = loadavg[:3]
    uptime = (_read(proc / "uptime") or "").split()
    if uptime:
        try:
            seconds = float(uptime[0])
            if seconds >= 0:
                facts["uptime_seconds"] = int(seconds)
        except (ValueError, OverflowError):
            pass
    # Reuse the bounded v2 observer; v1 fallback only when the v2 file is absent.
    # A malformed, denied or unlimited v2 counter is not evidence of a v1 limit.
    limits = cgroup_v2_facts(cg, fields=("memory.max", "cpu.max"))
    memory, cpu = limits["memory.max"], limits["cpu.max"]
    memory_value = memory.get("value")
    cpu_value = cpu.get("value")
    if memory.get("reason") == "FileNotFoundError":
        try:
            memory_value = _parse_cgroup_v2("memory.max", _read(cg / "memory" / "memory.limit_in_bytes") or "")
        except ValueError:
            pass
    if cpu.get("reason") == "FileNotFoundError":
        quota = _read(cg / "cpu" / "cpu.cfs_quota_us")
        period = _read(cg / "cpu" / "cpu.cfs_period_us")
        try:
            cpu_value = _parse_cgroup_v2("cpu.max", f"{quota} {period}")
        except ValueError:
            pass
    if type(memory_value) is int and memory_value < 2 ** 60:
        facts["memory_limit_bytes"] = memory_value
    if cpu_value is not None and cpu_value["quota_usec"] is not None:
        try:
            facts["cpu_limit"] = round(cpu_value["quota_usec"] / cpu_value["period_usec"], 2)
        except OverflowError:
            pass
    try:
        import resource
        soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        facts["open_files_limit"] = None if soft == resource.RLIM_INFINITY else soft
    except (ImportError, OSError, ValueError):
        pass
    return facts


def clock_facts():
    """One host clock observation, independent of rendering.

    The Unix instant, UTC and local ISO timestamps and offset all describe the
    same second. A missing system zone name is reported as None; the observed
    local UTC offset remains known. This function neither schedules nor waits.
    """
    from datetime import datetime, timezone

    instant = datetime.now(timezone.utc).replace(microsecond=0)
    local = instant.astimezone()
    zone = os.environ.get("TZ") or _read("/etc/timezone")
    if not zone:
        try:
            target = os.readlink("/etc/localtime")
            zone = target.split("zoneinfo/", 1)[1] if "zoneinfo/" in target else None
        except OSError:
            zone = None
    offset = local.utcoffset()
    return {"unix_seconds": int(instant.timestamp()),
            "observed_at_utc": instant.isoformat(timespec="seconds"),
            "local_time": local.isoformat(timespec="seconds"),
            "timezone": zone,
            "offset_minutes": int(offset.total_seconds() / 60) if offset is not None else None}


def session_facts():
    """Who/where/when this process runs: user, shell, locale, time zone,
    display (headless?), Python executable and virtualenv, CA bundle and CI
    variables (set/unset only)."""
    import getpass
    try:
        user = getpass.getuser()
    except Exception:  # no passwd entry in some containers
        user = None
    uid = os.getuid() if hasattr(os, "getuid") else None
    observed_clock = clock_facts()
    flags = lambda names: {name: bool(os.environ.get(name)) for name in names}
    is_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    return {"user": user, "uid": uid, "root": uid == 0 if uid is not None else None,
            "home": str(Path.home()) if os.environ.get("HOME") else None,
            "shell": Path(os.environ.get("SHELL", "")).name or None,
            "lang": os.environ.get("LC_ALL") or os.environ.get("LANG"),
            "timezone": observed_clock["timezone"], "local_time": observed_clock["local_time"],
            "display": flags(("DISPLAY", "WAYLAND_DISPLAY")),
            "python_executable": sys.executable, "virtualenv": is_venv,
            "virtualenv_name": Path(sys.prefix).name if is_venv else None,
            "ca_env": flags(("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "NODE_EXTRA_CA_CERTS", "CURL_CA_BUNDLE")),
            "ci": flags(("CI", "GITHUB_ACTIONS")), "writable_cwd": os.access(".", os.W_OK)}


def _duration(seconds):
    days, rest = divmod(int(seconds), 86400)
    hours, rest = divmod(rest, 3600)
    return ("%dd " % days if days else "") + "%dh%02dm" % (hours, rest // 60)


def _gib(value):
    return "%.1f GiB" % (value / 2 ** 30)


_RUNNER_ENV_KEYS = ("RUNNER_OS", "RUNNER_ARCH", "RUNNER_ENVIRONMENT", "ImageOS", "ImageVersion",
                    "RUNNER_TOOL_CACHE", "AGENT_TOOLSDIRECTORY")
_CI_OBSERVATION_KEYS = ("GITHUB_REPOSITORY", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT",
                        "GITHUB_JOB", "GITHUB_SHA")
_DMI_FILES = ("sys_vendor", "product_name", "chassis_asset_tag")


def _soft_ok(value):
    return {"ok": True, "value": value}


def _soft_err(reason, **extra):
    item = {"ok": False, "reason": reason}
    item.update(extra)
    return item


def process_facts(pid=None):
    """Observe one process identity without sending signals or running commands.

    None selects this process. A positive PID is a handle, not a stable identity:
    it may exit or be reused between observations. POSIX group/session queries
    fail independently; unsupported Windows observations remain explicit.
    """
    current = os.getpid()
    pid = current if pid is None else pid
    if type(pid) is not int or not 1 <= pid <= 2**31 - 1:
        raise ValueError("pid must be a positive signed 32-bit integer")
    facts = {"pid": pid, "self": pid == current,
             "ppid": _soft_ok(os.getppid()) if pid == current else _soft_err("not_observed")}
    for key, name in (("pgid", "getpgid"), ("sid", "getsid")):
        query = getattr(os, name, None)
        if query is None:
            facts[key] = _soft_err("unsupported")
            continue
        try:
            facts[key] = _soft_ok(query(pid))
        except OSError as error:
            facts[key] = _soft_err(type(error).__name__, errno=error.errno)
    return facts


def process_usage(*, scope="self"):
    """Observe CPU seconds and peak RSS from one OS getrusage snapshot.

    Self and waited_children are cumulative OS counters, not elapsed time,
    a concurrent tree sum, or an isolated invocation. Linux/WSL RSS uses
    KiB, macOS bytes; other RSS units stay unmeasured. CPU and RSS fail
    independently when a field is absent or malformed. No commands or
    environment reads are performed.
    """
    if scope not in ("self", "waited_children"):
        raise ValueError("scope must be self or waited_children")
    cpu = {"measured": False, "cpu_seconds": None, "reason": None}
    rss = {"measured": False, "peak_rss_bytes": None, "reason": None}
    result = {"scope": scope, "cpu": cpu, "peak_rss": rss}
    if sys.platform not in ("linux", "darwin"):
        rss["reason"] = "unsupported_platform"
    try:
        import resource
    except ImportError:
        cpu["reason"] = "unsupported_resource_module"
        rss["reason"] = rss["reason"] or cpu["reason"]
        return result
    try:
        who = resource.RUSAGE_SELF if scope == "self" else resource.RUSAGE_CHILDREN
        usage = resource.getrusage(who)
    except (OSError, ValueError, AttributeError) as error:
        cpu["reason"] = type(error).__name__
        rss["reason"] = rss["reason"] or cpu["reason"]
        return result

    import math
    try:
        parts = (usage.ru_utime, usage.ru_stime)
        if not all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in parts):
            cpu["reason"] = "invalid_counter"
        else:
            seconds = float(sum(parts))
            if math.isfinite(seconds):
                cpu.update(measured=True, cpu_seconds=seconds)
            else:
                cpu["reason"] = "invalid_counter"
    except AttributeError:
        cpu["reason"] = "AttributeError"
    except OverflowError:
        cpu["reason"] = "invalid_counter"
    if rss["reason"] is None:
        try:
            counter = usage.ru_maxrss
        except AttributeError:
            rss["reason"] = "AttributeError"
        else:
            if type(counter) is not int or counter < 0:
                rss["reason"] = "invalid_counter"
            else:
                rss.update(measured=True, peak_rss_bytes=counter * (1024 if sys.platform == "linux" else 1))
    return result


def process_peak_rss(*, scope="self"):
    """OS lifetime peak RSS in bytes; not current RSS or a process-tree sum.

    The peak-only projection retains the explicit unsupported-platform
    contract without attempting an OS read on unknown RSS units.
    """
    if scope not in ("self", "waited_children"):
        raise ValueError("scope must be self or waited_children")
    if sys.platform not in ("linux", "darwin"):
        return {"scope": scope, "measured": False, "peak_rss_bytes": None,
                "reason": "unsupported_platform"}
    return {"scope": scope, **process_usage(scope=scope)["peak_rss"]}


def process_resident_rss(pid=None, *, proc_root="/proc"):
    """Observe Linux/WSL VmRSS in bytes from one bounded proc status read.

    None selects this process; an explicit positive PID is a transient handle,
    not stable identity. The caller chooses a trusted proc root. No command,
    process signaling or project-file discovery. Current RSS is a kernel
    estimate, not peak RSS, PSS, or a simultaneous process-tree measurement.
    Non-Linux platforms and failed/incomplete observations remain unmeasured.
    """
    if pid is not None and (type(pid) is not int or not 1 <= pid <= 2**31 - 1):
        raise ValueError("pid must be a positive signed 32-bit integer or None")
    facts = {"pid": pid, "measured": False, "resident_rss_bytes": None,
             "reason": None}
    if sys.platform != "linux":
        return {**facts, "reason": "unsupported_platform"}
    path = Path(proc_root) / ("self" if pid is None else str(pid)) / "status"
    try:
        with path.open("rb") as stream:
            data = stream.read(65537)
    except OSError as error:
        return {**facts, "reason": type(error).__name__}
    if len(data) > 65536:
        return {**facts, "reason": "status_limit"}
    rows = [line for line in data.splitlines() if line.startswith(b"VmRSS:")]
    if not rows:
        return {**facts, "reason": "counter_missing"}
    if len(rows) != 1:
        return {**facts, "reason": "duplicate_counter"}
    match = re.fullmatch(rb"VmRSS:[ \t]+([0-9]{1,20})[ \t]+kB[ \t]*", rows[0])
    if match is None:
        return {**facts, "reason": "invalid_counter"}
    return {**facts, "measured": True, "resident_rss_bytes": int(match[1]) * 1024}


def process_rss_snapshot(*, proc_root="/proc", max_entries=32768):
    """One bounded Linux/WSL scan of visible PID, PPID and current RSS.

    Each numeric PID's stat file is read once; process names are neither
    returned nor included in errors. The caller chooses a trusted proc root.
    Rows are sequential observations, not an atomic snapshot or a process
    identity guarantee. Even a complete scan cannot establish that hidden
    processes are absent. RSS includes shared pages; summing or selecting
    trees, repeated sampling and interval/peak calculation belong to callers.
    """
    if type(max_entries) is not int or max_entries <= 0:
        raise ValueError("max_entries must be a positive integer")
    result = {"complete": False, "visited": 0, "rows": [], "errors": {},
              "reason": None}
    if sys.platform != "linux":
        result["reason"] = "unsupported_platform"
        return result
    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, OSError, ValueError) as error:
        result["reason"] = type(error).__name__
        return result
    if type(page_size) is not int or page_size <= 0:
        result["reason"] = "invalid_page_size"
        return result

    def record_error(reason):
        errors = result["errors"]
        errors[reason] = errors.get(reason, 0) + 1

    root = Path(proc_root)
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                if result["visited"] == max_entries:
                    result["reason"] = "max_entries"
                    break
                result["visited"] += 1
                if re.fullmatch(r"[1-9][0-9]{0,9}", entry.name) is None:
                    continue
                pid = int(entry.name)
                if pid > 2**31 - 1:
                    record_error("invalid_pid")
                    continue
                try:
                    with (root / entry.name / "stat").open("rb") as stream:
                        data = stream.read(65537)
                except OSError as error:
                    record_error(type(error).__name__)
                    continue
                if len(data) > 65536:
                    record_error("stat_limit")
                    continue
                # comm can itself contain spaces, ')' or newlines. Parse only
                # the PID prefix and numeric fields after its last ')'.
                prefix, sep, tail = data.rpartition(b")")
                fields = tail.split()
                if (not sep or not prefix.startswith(str(pid).encode() + b" (")
                        or not tail.startswith(b" ") or len(fields) < 22
                        or re.fullmatch(rb"[0-9]{1,10}", fields[1]) is None
                        or re.fullmatch(rb"[0-9]{1,20}", fields[21]) is None):
                    record_error("invalid_stat")
                    continue
                ppid = int(fields[1])
                if ppid > 2**31 - 1:
                    record_error("invalid_stat")
                    continue
                result["rows"].append({"pid": pid, "ppid": ppid,
                                       "resident_rss_bytes": int(fields[21]) * page_size})
    except OSError as error:
        result["reason"] = type(error).__name__
    result["rows"].sort(key=lambda row: row["pid"])
    if result["reason"] is None and result["errors"]:
        result["reason"] = "partial"
    result["complete"] = result["reason"] is None
    return result


def _read_soft(path):
    try:
        return _soft_ok(Path(path).read_text(encoding="utf-8", errors="replace").strip())
    except FileNotFoundError:
        return _soft_err("not_found")
    except OSError as error:
        return _soft_err(type(error).__name__)


def _env_soft(name, environ=None):
    environ = environ if environ is not None else os.environ
    if name not in environ:
        return _soft_err("unset")
    return _soft_ok(environ[name])


_IMAGEDATA_MAX_BYTES = 2 * 1024 * 1024


def _imagedata_paths(root="/"):
    base = Path(root)
    if platform.system() == "Windows":
        return [Path("C:/imagedata.json")]
    return [base / "imagegeneration" / "imagedata.json"]


def _json_load_soft(text):
    try:
        return _soft_ok(json.loads(text))
    except RecursionError:
        return _soft_err("recursion_depth")
    except json.JSONDecodeError as error:
        return _soft_err("invalid_json", detail=str(error))


def _normalize_imagedata_value(data, path):
    if isinstance(data, dict):
        safe = {key: data[key] for key in ("image", "ImageOS", "ImageVersion")
                if key in data and isinstance(data[key], str)}
        return _soft_ok({"path": str(path), "kind": "object", "keys": sorted(safe), "object": safe})
    if isinstance(data, list):
        entries = []
        for item in data:
            if isinstance(item, dict):
                entries.append({key: item[key] for key in ("group", "detail") if key in item})
            else:
                entries.append({"value_type": type(item).__name__})
        return _soft_ok({"path": str(path), "kind": "array", "length": len(data), "entries": entries})
    return _soft_err("unsupported_type", path=str(path))


def _parse_imagedata(paths):
    for path in paths:
        try:
            with Path(path).open("rb") as stream:
                raw = stream.read(_IMAGEDATA_MAX_BYTES + 1)
        except FileNotFoundError:
            continue
        except OSError as error:
            return _soft_err(type(error).__name__, path=str(path))
        if len(raw) > _IMAGEDATA_MAX_BYTES:
            return _soft_err("too_large", path=str(path), bytes=len(raw))
        loaded = _json_load_soft(raw.decode("utf-8", errors="replace"))
        if not loaded["ok"]:
            return {**loaded, "path": str(path)}
        return _normalize_imagedata_value(loaded["value"], path)
    return _soft_err("not_found", paths=[str(p) for p in paths])


def _os_identity(*, etc_root="/etc"):
    system = platform.system()
    if system == "Linux":
        release = _read_soft(Path(etc_root) / "os-release")
        if release["ok"]:
            parsed = {}
            for line in release["value"].splitlines():
                if "=" in line and not line.startswith("#"):
                    key, _, raw = line.partition("=")
                    parsed[key] = raw.strip().strip('"')
            release["value"] = parsed
        return {"platform": system, "os_release": release}
    if system == "Darwin":
        return {"platform": system, "mac_ver": _soft_ok(platform.mac_ver())}
    if system == "Windows":
        return {"platform": system, "win32_ver": _soft_ok(platform.win32_ver())}
    return {"platform": system, "detail": _soft_err("unsupported_platform")}


def _kernel_facts():
    return {"release": platform.release(), "version": platform.version()}


def _dmi_facts(*, sys_root="/sys", root="/"):
    base = Path(sys_root) / "class" / "dmi" / "id"
    fields = {name: _read_soft(base / name) for name in _DMI_FILES}
    waagent = Path(root) / "var/lib/waagent"
    try:
        waagent_present = waagent.exists()
    except OSError as error:
        waagent_present = None
        waagent_err = type(error).__name__
    else:
        waagent_err = None
    evidence = []
    for name, item in fields.items():
        if item.get("ok") and item.get("value"):
            value = item["value"].lower()
            matches = [provider for provider, tokens in (
                ("azure", ("microsoft", "azure")), ("aws", ("amazon", "ec2")),
                ("gcp", ("google",))) if any(token in value for token in tokens)]
            evidence.extend("dmi:" + name + ":" + provider for provider in matches)
    if waagent_present:
        evidence.append("path:/var/lib/waagent")
    guess = None
    blob = " ".join(item.get("value", "") for item in fields.values() if item.get("ok")).lower()
    if "microsoft" in blob or "azure" in blob or waagent_present:
        guess = "azure"
    elif "amazon" in blob or "ec2" in blob:
        guess = "aws"
    elif "google" in blob:
        guess = "gcp"
    safe_fields = {name: (_soft_ok([provider for provider in ("azure", "aws", "gcp")
                                  if "dmi:" + name + ":" + provider in evidence])
                          if item.get("ok") else item) for name, item in fields.items()}
    return {"dmi": safe_fields, "waagent": _soft_ok(waagent_present) if waagent_err is None
            else _soft_err(waagent_err), "guess": guess, "evidence": evidence}


def _dpkg_inventory(*, list_path=None, timeout=30):
    executable = shutil.which("dpkg-query")
    if not executable:
        return _soft_err("not_available")
    if platform.system() != "Linux":
        return _soft_err("unsupported_platform")
    try:
        done = subprocess.run([executable, "-W", "-f=${Package}\t${Version}\n"],
                              shell=False, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return _soft_err("timeout")
    except OSError as error:
        return _soft_err(type(error).__name__)
    if done.returncode:
        detail = done.stderr[:500].decode("utf-8", "replace").strip()
        return _soft_err("nonzero_exit", detail=detail or ("exit %d" % done.returncode))
    text = done.stdout.decode("utf-8", errors="replace")
    lines = [line for line in text.splitlines() if line.strip()]
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    written = None
    if list_path is not None:
        try:
            Path(list_path).write_text(text, encoding="utf-8")
            written = str(list_path)
        except OSError as error:
            return {"ok": True, "value": {"count": len(lines), "sha256": digest,
                                          "list_path": _soft_err(type(error).__name__)}}
    value = {"count": len(lines), "sha256": digest}
    if written is not None:
        value["list_path"] = _soft_ok(written)
    return _soft_ok(value)


def _tool_cache_inventory(path):
    root = Path(path)
    try:
        if not root.is_dir():
            return _soft_err("not_a_directory")
    except OSError as error:
        return _soft_err(type(error).__name__)
    tools = {}
    errors = []
    try:
        names = sorted(entry.name for entry in root.iterdir())
    except OSError as error:
        return _soft_err(type(error).__name__)
    for name in names:
        tool_dir = root / name
        try:
            if not tool_dir.is_dir():
                continue
            versions = sorted(child.name for child in tool_dir.iterdir() if child.is_dir())
            tools[name] = versions
        except OSError as error:
            errors.append({"tool": name, "reason": type(error).__name__})
    result = _soft_ok({"path": str(root.absolute()), "tools": tools})
    if errors:
        result["entry_errors"] = errors
    return result


_IMDS_COMPUTE_ALLOW = ("osType", "location", "vmSize", "sku", "offer", "version")
_IMDS_READ_BYTES = 65536
_IMDS_INSTANCE_URL = "http://169.254.169.254/metadata/instance?api-version=2021-02-01"


def _sanitize_imds_payload(data):
    if not isinstance(data, dict):
        return {"type": type(data).__name__}
    compute = data.get("compute")
    if not isinstance(compute, dict):
        return {}
    return {"compute": {key: compute[key] for key in _IMDS_COMPUTE_ALLOW if key in compute}}


def _build_imds_opener():
    """IMDS fetcher: no HTTP proxy, no redirects."""
    import urllib.request

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    return urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def _imds_facts(*, timeout=1.0):
    """Optional cloud metadata; only when caller opts in (stdlib urllib, no proxy)."""
    import urllib.error
    import urllib.request
    request = urllib.request.Request(_IMDS_INSTANCE_URL, headers={"Metadata": "true"})
    opener = _build_imds_opener()
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(_IMDS_READ_BYTES)
    except urllib.error.HTTPError as error:
        return _soft_err("http_error", status=error.code)
    except urllib.error.URLError as error:
        reason = error.reason
        name = type(reason).__name__ if reason is not None else "URLError"
        return _soft_err("url_error", detail=name)
    except TimeoutError:
        return _soft_err("timeout")
    except OSError as error:
        return _soft_err(type(error).__name__)
    loaded = _json_load_soft(raw.decode("utf-8", errors="replace"))
    if not loaded["ok"]:
        return loaded
    return _soft_ok(_sanitize_imds_payload(loaded["value"]))


def runner_fingerprint(*, environ=None, root="/", etc_root="/etc", sys_root="/sys",
                       dpkg_list_path=None, imds=False, imds_timeout=1.0):
    """Observe the executing runner now; never reuse a previous fingerprint.

    Event SHA and workflow identity are GitHub metadata, not proof of checkout
    HEAD or a unique matrix shard. Missing values stay explicit. No IMDS unless
    imds=True; individual probes fail soft.
    """
    from datetime import datetime, timezone

    observed_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    environ = environ if environ is not None else os.environ
    actions = {key: _env_soft(key, environ) for key in (*_RUNNER_ENV_KEYS, *_CI_OBSERVATION_KEYS)}
    tool_cache = actions["RUNNER_TOOL_CACHE"]
    if not tool_cache["ok"]:
        tool_cache = actions["AGENT_TOOLSDIRECTORY"]
    caches = []
    if tool_cache.get("ok"):
        caches.append(_tool_cache_inventory(tool_cache["value"]))
    fingerprint = {"schema": "runner-fingerprint/1",
                   "observed_at_utc": observed_at,
                   "github_actions_env": actions,
                   "imagedata": _parse_imagedata(_imagedata_paths(root)),
                   "os_identity": _os_identity(etc_root=etc_root),
                   "kernel": _kernel_facts(),
                   "python": {"implementation": platform.python_implementation(),
                              "version": platform.python_version(),
                              "bits": 64 if sys.maxsize > 2 ** 32 else 32},
                   "cloud": _dmi_facts(sys_root=sys_root, root=root),
                   "dpkg": _dpkg_inventory(list_path=dpkg_list_path),
                   "tool_cache": tool_cache.copy(),
                   "tool_cache_contents": caches,
                   "imds": None}
    if imds:
        fingerprint["imds"] = _imds_facts(timeout=imds_timeout)
    return fingerprint


def runner_fingerprint_summary(fingerprint):
    """Short human-readable summary for logs and GITHUB_STEP_SUMMARY."""
    lines = ["Runner fingerprint (schema runner-fingerprint/1)"]
    lines.append("observed_at_utc: %s" % (fingerprint.get("observed_at_utc") or "(missing)"))
    env = fingerprint.get("github_actions_env") or {}
    for key in _CI_OBSERVATION_KEYS:
        item = env.get(key) or {}
        value = item.get("value") if item.get("ok") else ("(" + item.get("reason", "missing") + ")")
        lines.append("%s: %s" % (key, value))
    for key in ("RUNNER_OS", "RUNNER_ARCH", "RUNNER_ENVIRONMENT", "ImageOS", "ImageVersion"):
        item = env.get(key) or {}
        value = item.get("value") if item.get("ok") else ("(" + item.get("reason", "missing") + ")")
        lines.append("%s: %s" % (key, value))
    os_id = fingerprint.get("os_identity") or {}
    if os_id.get("platform") == "Linux":
        rel = (os_id.get("os_release") or {})
        if rel.get("ok"):
            parsed = rel["value"]
            pretty = parsed.get("PRETTY_NAME") or "%s %s" % (parsed.get("ID", "?"), parsed.get("VERSION_ID", "?"))
            lines.append("os: %s" % pretty)
    cloud = fingerprint.get("cloud") or {}
    if cloud.get("guess"):
        lines.append("cloud_guess: %s (%s)" % (cloud["guess"], ", ".join(cloud.get("evidence") or []) or "no evidence"))
    else:
        lines.append("cloud_guess: (none)")
    dpkg = fingerprint.get("dpkg") or {}
    if dpkg.get("ok"):
        lines.append("dpkg_packages: %s sha256=%s" % (dpkg["value"]["count"], dpkg["value"]["sha256"][:16] + "..."))
    elif dpkg.get("reason"):
        lines.append("dpkg_packages: (%s)" % dpkg["reason"])
    cache = fingerprint.get("tool_cache_contents") or []
    if cache and cache[0].get("ok"):
        tools = cache[0]["value"]["tools"]
        lines.append("tool_cache_tools: %s" % (", ".join(sorted(tools)) if tools else "(empty)"))
    imds = fingerprint.get("imds")
    if imds is not None:
        if imds.get("ok"):
            compute = (imds.get("value") or {}).get("compute") or {}
            bits = ["%s=%s" % (key, compute[key]) for key in _IMDS_COMPUTE_ALLOW if key in compute]
            lines.append("imds: ok" + (" (" + ", ".join(bits) + ")" if bits else ""))
        else:
            lines.append("imds: (%s)" % imds.get("reason", "failed"))
    return "\n".join(lines) + "\n"


_HOST = re.compile(r"^([A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?)(?::(\d{1,5}))?$")


def _proxy_for(host, environ):
    """Proxy endpoint for an HTTPS request to host, or None when direct (no proxy or NO_PROXY)."""
    import urllib.parse
    import urllib.request
    value = environ.get("HTTPS_PROXY") or environ.get("https_proxy")
    no_proxy = environ.get("NO_PROXY") or environ.get("no_proxy") or ""
    if not value or (no_proxy and urllib.request.proxy_bypass_environment(host, {"no": no_proxy})):
        return None
    parts = urllib.parse.urlsplit(value if "://" in value else "http://" + value)
    if parts.scheme != "http" or not parts.hostname:
        return {"error": "unsupported_proxy"}
    unquote = urllib.parse.unquote
    return {"host": parts.hostname, "port": parts.port or 80,
            "user": None if parts.username is None else unquote(parts.username),
            "password": None if parts.password is None else unquote(parts.password)}


def _connect_via(sock, host, port, proxy):
    """Send CONNECT; return None when established, else the proxy's status and short reason."""
    import base64
    lines = ["CONNECT %s:%d HTTP/1.1" % (host, port), "Host: %s:%d" % (host, port)]
    if proxy["user"] is not None:
        token = base64.b64encode(("%s:%s" % (proxy["user"], proxy["password"] or "")).encode("utf-8")).decode("ascii")
        lines.append("Proxy-Authorization: Basic " + token)
    sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("ascii"))
    data = b""
    while b"\r\n\r\n" not in data and len(data) < 16384:
        chunk = sock.recv(4096)
        if not chunk:
            break
        data += chunk
    head, _, rest = data.partition(b"\r\n\r\n")
    status = re.match(rb"HTTP/1\.[01] (\d{3})", head)
    if not status:
        return "bad_proxy_reply"
    if status.group(1) == b"200":
        return None
    reason = " ".join(rest[:200].decode("utf-8", "replace").split())[:120]
    return status.group(1).decode() + (" " + reason if reason else "")


def _reach_one(host, port, *, timeout, environ, cafile):
    import socket
    import ssl
    proxy = _proxy_for(host, environ)
    row = {"via": "proxy" if proxy else "direct", "status": None, "detail": None}
    if proxy and proxy.get("error"):
        return dict(row, status="unreachable", detail=proxy["error"])
    try:
        sock = socket.create_connection((proxy["host"], proxy["port"]) if proxy else (host, port), timeout=timeout)
    except socket.gaierror:
        return dict(row, status="dns", detail="proxy" if proxy else "host")
    except ConnectionRefusedError:
        return dict(row, status="refused", detail="proxy" if proxy else "host")
    except (socket.timeout, TimeoutError):
        return dict(row, status="timeout")
    except OSError as error:
        return dict(row, status="unreachable", detail=type(error).__name__)
    try:
        if proxy:
            denied = _connect_via(sock, host, port, proxy)
            if denied:
                return dict(row, status="unreachable" if denied == "bad_proxy_reply" else "proxy_denied", detail=denied)
        context = ssl.create_default_context(cafile=cafile)
        with context.wrap_socket(sock, server_hostname=host) as tls:
            return dict(row, status="ok", detail=tls.version())
    except ssl.SSLError as error:
        return dict(row, status="tls_error", detail=getattr(error, "reason", None) or type(error).__name__)
    except (socket.timeout, TimeoutError):
        return dict(row, status="timeout")
    except OSError as error:
        return dict(row, status="unreachable", detail=type(error).__name__)
    finally:
        sock.close()


def reach(hosts, *, timeout=5, environ=None, cafile=None):
    """Opt-in HTTPS reachability: TCP (through HTTPS_PROXY with CONNECT unless NO_PROXY
    covers the host), then a TLS handshake. No HTTP request is sent to the site and
    nothing is read from it; the proxy URL and credentials are never reported.

    ``status`` per host: ``ok`` (``detail`` is the TLS version), ``proxy_denied``
    (``detail`` is the CONNECT status and the proxy's short reason), ``dns``,
    ``refused``, ``timeout``, ``tls_error`` (often a proxy CA missing from the trust
    store; ``SSL_CERT_FILE`` is used when set), ``unreachable`` or ``invalid_host``.
    Hosts are ``name`` or ``name:port`` (default 443).
    """
    import time
    if isinstance(hosts, str):
        raise TypeError("hosts must be a sequence, not a string")
    hosts = list(hosts)
    if not 1 <= len(hosts) <= 20:
        raise ValueError("give 1 to 20 hosts")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 30:
        raise ValueError("timeout must be a finite number in (0, 30]")
    environ = os.environ if environ is None else environ
    cafile = cafile or environ.get("SSL_CERT_FILE") or None
    rows = []
    for raw in hosts:
        match = _HOST.match(raw) if isinstance(raw, str) else None
        port = int(match.group(2) or 443) if match else 0
        if not match or ".." in raw or not 0 < port < 65536:
            rows.append({"host": str(raw)[:80], "via": None, "status": "invalid_host", "detail": None, "ms": None})
            continue
        started = time.monotonic()
        row = _reach_one(match.group(1), port, timeout=timeout, environ=environ, cafile=cafile)
        rows.append(dict({"host": raw}, **row, ms=int((time.monotonic() - started) * 1000)))
    return rows


def _playwright_dirs(environ):
    value = environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if value and value != "0":
        return [Path(value)]
    home = Path.home()
    if sys.platform == "win32":
        base = environ.get("LOCALAPPDATA")
        return [Path(base) / "ms-playwright"] if base else []
    if sys.platform == "darwin":
        return [home / "Library" / "Caches" / "ms-playwright"]
    return [Path(environ.get("XDG_CACHE_HOME") or home / ".cache") / "ms-playwright"]


def _uv_python_dirs(environ):
    value = environ.get("UV_PYTHON_INSTALL_DIR")
    if value:
        return [Path(value)]
    if sys.platform == "win32":
        base = environ.get("APPDATA")
        return [Path(base) / "uv" / "python"] if base else []
    return [Path(environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "uv" / "python"]


_VERSION_NAME = re.compile(r"v?(\d+\.\d+\.\d+)")
_PIN_TOKEN = r"(?:[<>=!~^]{0,2}\s*v?\d[\w.*+-]*|lts/[\w*-]+|latest|system|stable|[a-z][\w.-]*\d[\w.-]*)"
_PIN_VALUE = re.compile(_PIN_TOKEN + r"(?:(?:\s*,\s*|\s*\|\|\s*|\s+|:)" + _PIN_TOKEN + ")*")


def _pin_ok(value):
    """A version spec (3.12, >=3.10, lts/*, 3.12:3.11, ^20 || >=22), never free text."""
    return len(value) <= 64 and bool(_PIN_VALUE.fullmatch(value))
# Conventional parents of unpacked Node tarballs / versioned kegs (Windows uses fixed prefixes).
_NODE_PREFIX_PARENTS = {"linux": ("/opt", "/usr/local/lib/nodejs"),
                        "darwin": ("/opt/homebrew/opt", "/usr/local/opt", "/usr/local/lib/nodejs")}


def _node_manager_dirs(environ):
    """(manager, directory) pairs whose children are named after Node versions."""
    home, win, mac = Path.home(), sys.platform == "win32", sys.platform == "darwin"
    local = Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    data = Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    fnm = local / "fnm" if win else home / "Library" / "Application Support" / "fnm" if mac else data / "fnm"
    mise = local / "mise" if win else data / "mise"
    volta = local / "Volta" if win else home / ".volta"
    rows = [("nvm", Path(environ.get("NVM_DIR") or home / ".nvm") / "versions" / "node"),
            ("fnm", Path(environ.get("FNM_DIR") or fnm) / "node-versions"),
            ("volta", Path(environ.get("VOLTA_HOME") or volta) / "tools" / "image" / "node"),
            ("mise", Path(environ.get("MISE_DATA_DIR") or mise) / "installs" / "node"),
            ("asdf", Path(environ.get("ASDF_DATA_DIR") or home / ".asdf") / "installs" / "nodejs")]
    if environ.get("NVM_HOME"):
        rows.append(("nvm-windows", Path(environ["NVM_HOME"])))
    if not win:
        rows.append(("n", Path(environ.get("N_PREFIX") or "/usr/local") / "n" / "versions" / "node"))
    return rows


def _node_binary(prefix):
    for relative in ("bin/node", "node.exe"):
        candidate = prefix / relative
        if candidate.is_file():
            return candidate
    return None


def _node_prefixes(environ):
    """Directories that look like an unpacked Node install (``bin/node`` or ``node.exe`` inside)."""
    if sys.platform == "win32":
        bases = [Path(environ[k]) / rest for k, rest in (("ProgramFiles", "nodejs"), ("LOCALAPPDATA", "Programs/nodejs"))
                 if environ.get(k)]
        return [base for base in bases if _node_binary(base)]
    found = []
    for parent in _NODE_PREFIX_PARENTS.get(sys.platform, _NODE_PREFIX_PARENTS["linux"]):
        try:
            children = sorted(p for p in Path(parent).iterdir() if p.name.startswith("node") and p.is_dir())
        except OSError:
            continue
        found.extend(child for child in children if _node_binary(child))
    return found


def _read_runtime_text(path, limit, *, encoding="utf-8", errors="replace"):
    """Read at most limit bytes from a regular file, including after path races.

    Follow ordinary file symlinks (version-manager layouts use them). On POSIX,
    nonblocking open also prevents a file replaced by a FIFO from hanging.
    """
    if not stat.S_ISREG(os.stat(path).st_mode):
        raise OSError("not a regular file")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("not a regular file")
        with os.fdopen(fd, "rb", buffering=0, closefd=False) as stream:
            return stream.read(limit).decode(encoding, errors)
    finally:
        os.close(fd)


def _node_header_version(binary):
    """Version from the ``node_version.h`` shipped next to the binary; None without running node."""
    real = Path(os.path.realpath(binary))
    for prefix in (real.parent.parent, real.parent):
        try:
            text = _read_runtime_text(prefix / "include" / "node" / "node_version.h", 65536, encoding="ascii")
        except OSError:
            continue
        parts = dict(re.findall(r"#define\s+NODE_(MAJOR|MINOR|PATCH)_VERSION\s+(\d+)", text))
        if len(parts) == 3:
            return ".".join(parts[k] for k in ("MAJOR", "MINOR", "PATCH"))
    return None


def node_installs(environ):
    """Node installs found by directory names and headers only (node is never run).

    ``source`` is the version manager, ``prefix`` (an unpacked install such as /opt/node24) or
    ``path`` (a binary on PATH that no other source explains). ``version`` is None when it
    cannot be read without running node. ``active`` marks what ``node`` resolves to.
    """
    installs = []
    for source, root in _node_manager_dirs(environ):
        try:
            names = sorted(p.name for p in root.iterdir() if p.is_dir())
        except OSError:
            continue
        installs.extend({"source": source, "version": match.group(1), "path": str(root / name)}
                        for name in names for match in [_VERSION_NAME.fullmatch(name)] if match)
    for prefix in _node_prefixes(environ):
        installs.append({"source": "prefix", "version": _node_header_version(_node_binary(prefix)), "path": str(prefix)})
    on_path = []
    for part in (environ.get("PATH") or "").split(os.pathsep):
        candidate = Path(part) / ("node.exe" if sys.platform == "win32" else "node") if part else None
        try:
            if candidate and candidate.is_file() and os.access(candidate, os.X_OK):
                on_path.append(os.path.realpath(candidate))
        except OSError:
            continue
    for entry in installs:
        root = os.path.realpath(entry["path"])
        entry["on_path"] = any(real == root or real.startswith(root + os.sep) for real in on_path)
        entry["active"] = bool(on_path) and (on_path[0] == root or on_path[0].startswith(root + os.sep))
    known = [os.path.realpath(entry["path"]) for entry in installs]
    for index, real in enumerate(on_path):
        if not any(real == root or real.startswith(root + os.sep) for root in known):
            known.append(real)
            installs.append({"source": "path", "version": _node_header_version(real), "path": real,
                             "on_path": True, "active": index == 0})
    return installs


def _read_pin(path):
    """First meaningful line of a small version file; None when absent, "(unreadable)" when odd."""
    try:
        text = _read_runtime_text(path, 512)
    except OSError:
        return None
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            return line if _pin_ok(line) else "(unreadable)"
    return None


def _python_default_pins(environ):
    """Machine-wide Python choices: pyenv's global file and uv's user-level .python-version."""
    home = Path.home()
    pyenv = Path(environ.get("PYENV_ROOT") or home / ".pyenv" / ("pyenv-win" if sys.platform == "win32" else ""))
    base = environ.get("APPDATA") if sys.platform == "win32" else (environ.get("XDG_CONFIG_HOME") or home / ".config")
    rows = [("pyenv", _read_pin(pyenv / "version")),
            ("uv", _read_pin(Path(base) / "uv" / ".python-version") if base else None)]
    return [{"source": source, "value": value} for source, value in rows if value]


def _pyenv_pythons(environ):
    home = Path.home()
    root = Path(environ.get("PYENV_ROOT") or home / ".pyenv" / ("pyenv-win" if sys.platform == "win32" else ""))
    try:
        return sorted(p.name for p in (root / "versions").iterdir()
                      if p.is_dir() and re.fullmatch(r"[A-Za-z0-9._@+-]{1,64}", p.name))
    except OSError:
        return []


def version_pins(directory):
    """Versions the project near ``directory`` asks for, read from small files (nothing is run).

    ``.python-version``, ``.node-version`` and ``.nvmrc`` count from the nearest of six levels
    up (``up`` says how far); ``.venv/pyvenv.cfg``, ``pyproject.toml`` ``requires-python``,
    ``package.json`` ``engines.node`` and ``.tool-versions`` are read in ``directory`` only.
    """
    start = Path(directory).absolute()
    pins = {"python": [], "node": []}
    for name, runtime in ((".python-version", "python"), (".node-version", "node"), (".nvmrc", "node")):
        for up, folder in enumerate([start, *start.parents][:6]):
            value = _read_pin(folder / name)
            if value:
                pins[runtime].append({"source": name, "value": value, "up": up})
                break
    try:
        for line in _read_runtime_text(start / ".venv" / "pyvenv.cfg", 4096).splitlines():
            key, _, value = line.partition("=")
            match = re.match(r"\d+\.\d+(?:\.\d+)?", value.strip())
            if key.strip() in ("version", "version_info") and match:
                pins["python"].append({"source": ".venv/pyvenv.cfg", "value": match.group(0), "up": 0})
                break
    except OSError:
        pass
    try:
        section = None
        for line in _read_runtime_text(start / "pyproject.toml", 262144).splitlines():
            text = line.strip()
            if text.startswith("["):
                section = text
            match = re.fullmatch(r"requires-python\s*=\s*[\"']([^\"']{1,64})[\"']", text)
            if section == "[project]" and match and _pin_ok(match.group(1)):
                pins["python"].append({"source": "pyproject.toml requires-python", "value": match.group(1), "up": 0})
                break
    except OSError:
        pass
    try:
        package = start / "package.json"
        text = _read_runtime_text(package, 262144, errors="strict")
        engines = json.loads(text)["engines"] if len(text.encode("utf-8")) < 262144 else {}
        value = engines.get("node") if isinstance(engines, dict) else None
        if isinstance(value, str) and _pin_ok(value):
            pins["node"].append({"source": "package.json engines.node", "value": value, "up": 0})
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        for line in _read_runtime_text(start / ".tool-versions", 4096).splitlines():
            fields = line.split("#", 1)[0].split()
            runtime = {"python": "python", "nodejs": "node", "node": "node"}.get(fields[0]) if len(fields) >= 2 else None
            if runtime and _pin_ok(fields[1]):
                pins[runtime].append({"source": ".tool-versions", "value": fields[1], "up": 0})
    except OSError:
        pass
    return pins


def runtime_facts(*, environ=None, versions=False, timeout=2):
    """Installed runtimes from directory names only (nothing is run unless ``versions``).

    * Playwright browser builds (``PLAYWRIGHT_BROWSERS_PATH`` or the default cache):
      ``chromium`` (full) and ``chromium_headless_shell`` with revisions, so a job
      can tell whether ``--only-shell`` / ``--no-shell`` matches what is present;
    * uv-managed interpreters (``UV_PYTHON_INSTALL_DIR`` or uv's default);
    * ``python3.X`` executables on PATH (3.8-3.15);
    * pyenv's installed versions and the machine-wide Python choices (pyenv global, uv user pin);
    * Node installs (``node_installs``): version managers, unpacked installs such as /opt/node24,
      and PATH, with versions from directory names or ``node_version.h``;
    * with ``versions``: git's version and whether it has
      ``git merge-tree --write-tree`` (2.38+).

    PATH discovery and the optional git probe use the supplied environment,
    not a previous observation or an unrelated process PATH.
    """
    explicit_environ = environ
    environ = os.environ if environ is None else environ
    facts = {"playwright": {"path": None, "builds": []}, "uv_pythons": [], "path_pythons": [], "git": None,
             "pyenv_pythons": _pyenv_pythons(environ), "python_defaults": _python_default_pins(environ),
             "node_installs": node_installs(environ)}
    for directory in _playwright_dirs(environ):
        try:
            names = sorted(p.name for p in directory.iterdir() if p.is_dir())
        except OSError:
            continue
        facts["playwright"]["path"] = str(directory)
        for name in names:
            match = re.fullmatch(r"([a-z_]+?)(?:-(\d+))?", name)
            if match and match.group(2):
                facts["playwright"]["builds"].append({"name": match.group(1), "revision": int(match.group(2))})
        break
    for directory in _uv_python_dirs(environ):
        try:
            names = sorted(p.name for p in directory.iterdir() if p.is_dir())
        except OSError:
            continue
        for name in names:
            match = re.fullmatch(r"(cpython|pypy|graalpy)-(\d+\.\d+\.\d+[a-z0-9+]*)-(.+)", name)
            if match:
                facts["uv_pythons"].append({"implementation": match.group(1), "version": match.group(2),
                                            "platform": match.group(3)})
    lookup = {} if explicit_environ is None else {"path": environ.get("PATH", os.defpath)}
    facts["path_pythons"] = ["3.%d" % minor for minor in range(8, 16)
                             if shutil.which("python3.%d" % minor, **lookup)]
    if versions:
        facts["git"] = _git_runtime_fact(command_inventory(
            ["git"], versions=True, timeout=timeout, environ=explicit_environ)[0])
    return facts


def _git_runtime_fact(row):
    """Project the exact version observation; do not run another command."""
    parts = tuple(int(x) for x in (row["version"] or "0").split(".")[:2])
    return {"version": row["version"], "status": row["status"],
            "merge_tree_write_tree": parts >= (2, 38) if row["version"] else None}


def python_packages(*, distributions=None):
    """Packages installed for the running interpreter, counted by who installed them.

    Each ``*.dist-info/INSTALLER`` is the one-word file pip, uv, conda and others write
    (``unknown`` when missing or unreadable, e.g. OS-packaged). Nothing is imported or run, but
    Python's installed metadata finder hooks are consulted and must be trusted. A name seen
    twice on ``sys.path`` counts once (first wins, as for import). Errors are reported by
    kind, never by message, and mark the result incomplete; lookup errors are not absence.
    """
    from importlib import metadata
    seen, errors = {}, []
    try:
        for dist in (metadata.distributions() if distributions is None else distributions):
            try:
                name = dist.metadata["Name"]
                if not isinstance(name, str) or not name:
                    raise ValueError("missing package name")
                key = re.sub(r"[-_.]+", "-", name).lower()
                if key in seen:
                    continue
            except Exception as error:
                # Finder implementations may fail too; preserve partial observations.
                errors.append("metadata:" + type(error).__name__)
                continue
            try:
                raw = (dist.read_text("INSTALLER") or "").strip().lower()
                installer = (raw if re.fullmatch(r"[a-z0-9][a-z0-9._+-]{0,31}", raw)
                             else ("other" if raw else "unknown"))
            except Exception as error:
                errors.append("installer:" + type(error).__name__)
                installer = "unknown"
            seen[key] = installer
    except Exception as error:
        errors.append("discovery:" + type(error).__name__)
    installers = {}
    for installer in seen.values():
        installers[installer] = installers.get(installer, 0) + 1
    return {"count": len(seen), "installers": dict(sorted(installers.items())),
            "complete": not errors, "errors": sorted(set(errors))}


def to_text(facts):
    """One "key: value" line per fact; tools as true/false. Easy to grep and paste."""
    def clean(value):
        text = str(value).lower() if isinstance(value, bool) else str(value)
        return "".join("\\u%04x" % ord(c) if ord(c) < 32 or ord(c) == 127 else c for c in text)
    lines = []
    put = lambda key, value: lines.append(clean(key) + ": " + clean(value))
    if facts.get("cwd"):
        put("cwd", facts["cwd"])
    session = facts.get("session")
    if session is not None:
        put("user", "%s (uid %s, root=%s)" % (session["user"], session["uid"], str(session["root"]).lower()))
        put("writable_cwd", session["writable_cwd"])
        put("shell", session["shell"] or "(unset)")
        put("lang", session["lang"] or "(unset)")
        put("timezone", session["timezone"] or "(unknown)")
        put("local_time", session["local_time"])
        put("display", any(session["display"].values()) or "false (headless)")
        put("python_executable", session["python_executable"])
        venv_str = ("true (%s)" % session["virtualenv_name"]) if session.get("virtualenv_name") else str(session["virtualenv"]).lower()
        put("virtualenv", venv_str)
        for name, value in session["ca_env"].items():
            put("ca_env." + name, value)
        put("ci", " ".join("%s=%s" % (k, str(v).lower()) for k, v in session["ci"].items()))
    put("os", " ".join(str(facts["os"][k]) for k in ("system", "release", "machine")))
    if facts.get("os_release"):
        put("os_release", " ".join(facts["os_release"].values()))
    runtime = facts["runtime"]
    put("python", "%s %s %sbit" % (runtime["implementation"], runtime["version"], runtime["bits"]))
    if facts.get("host"):
        put("host", facts["host"]["name"])
    container = facts.get("container")
    if container is not None:
        put("in_container", container["in_container"])
        if container["kinds"]:
            put("container_kinds", ", ".join(container["kinds"]))
        put("virtualized", container["virtualized"])
        if container.get("wsl"):
            put("wsl", container["wsl"])
    network = facts.get("network")
    if network is not None:
        put("hostname", network["hostname"])
        put("ipv4", ", ".join(network["ipv4"]) or "(none)")
        if network["ipv6"]:
            put("ipv6", ", ".join(x["address"] + "%" + x["interface"] for x in network["ipv6"]))
        put("interfaces", ", ".join(x["name"] + "(" + x["state"] + ")" for x in network["interfaces"]) or "(none)")
        route = network["default_route"]
        put("default_gateway", route["gateway"] + " via " + route["interface"] if route else "(none)")
        put("dns", ", ".join(network["dns"]["nameservers"]) or "(none)")
        if network["dns"]["search"]:
            put("dns_search", ", ".join(network["dns"]["search"]))
        for name, value in network["proxy_set"].items():
            put("proxy." + name, value)
        for name, value in (network.get("no_proxy_covers") or {}).items():
            put("proxy.no_proxy_covers." + name, value)
        if network["errors"]:
            put("network_errors", ", ".join(network["errors"]))
    hosts = facts.get("hosts")
    if hosts is not None:
        for name, addresses in hosts["names"].items():
            if addresses or name == "localhost":
                put("hosts." + name, ", ".join(addresses) or "(not in /etc/hosts)")
        if hosts.get("ipv6_loopback") is not None:
            put("localhost.ipv6_loopback", hosts["ipv6_loopback"])
    for name, result in (facts.get("probes") or {}).items():
        if result["ok"]:
            value = "true"
            if result["lines"]:
                value += " " + ("; ".join(result["lines"]) if len(result["lines"]) <= 10
                                else "; ".join(result["lines"][:10]) + "; ... (%d)" % len(result["lines"]))
        else:
            value = "false (" + result.get("error", "failed") + ")"
        put(name, value)
    res = facts.get("resources")
    if res is not None:
        # None is not a measured zero; the existing limit fields also use
        # None for unlimited, so do not infer either state from that value.
        limit_unknown = "unobserved or unlimited"
        put("cpus", "%s (usable %s, cgroup limit %s)" % (
            res["cpus"], res["usable_cpus"],
            res["cpu_limit"] if res["cpu_limit"] is not None else limit_unknown))
        memory = lambda value: _gib(value) if value is not None else "unobserved"
        put("memory", "%s available of %s (cgroup limit %s, swap %s)" % (
            memory(res["memory_available_bytes"]), memory(res["memory_total_bytes"]),
            memory(res["memory_limit_bytes"]) if res["memory_limit_bytes"] is not None else limit_unknown,
            memory(res["swap_total_bytes"])))
        if res["load"]:
            put("load", " ".join(res["load"]))
        if res["uptime_seconds"] is not None:
            put("uptime", _duration(res["uptime_seconds"]))
        put("open_files_limit", res["open_files_limit"] if res["open_files_limit"] is not None else limit_unknown)
    workspace = facts.get("workspace")
    if workspace:
        storage = workspace.get("storage")
        if storage:
            put("disk_free", _gib(storage["free_bytes"]) + " of " + _gib(storage["total_bytes"]))
        put("markers", ", ".join(workspace.get("markers", [])) or "(none)")
    for tool in facts.get("commands", []):
        value = tool.get("available")
        if tool.get("version"):
            value = "true " + tool["version"]
        put("tool." + tool["name"], value)
    runtimes = facts.get("runtimes")
    if runtimes is not None:
        builds = runtimes["playwright"]["builds"]
        put("playwright_browsers", ", ".join("%s-%d" % (b["name"], b["revision"]) for b in builds)
            or ("(none in %s)" % runtimes["playwright"]["path"] if runtimes["playwright"]["path"] else "(no cache)"))
        if builds:
            names = {b["name"] for b in builds}
            put("playwright_chromium", "full+shell" if {"chromium", "chromium_headless_shell"} <= names
                else "full only (--no-shell)" if "chromium" in names
                else "shell only (--only-shell)" if "chromium_headless_shell" in names else "none")
        put("uv_pythons", ", ".join(p["version"] for p in runtimes["uv_pythons"]) or "(none)")
        put("path_pythons", ", ".join(runtimes["path_pythons"]) or "(none)")
        if runtimes.get("pyenv_pythons"):
            put("pyenv_pythons", ", ".join(runtimes["pyenv_pythons"]))
        if runtimes.get("python_defaults") is not None:
            put("python_defaults", ", ".join("%(source)s=%(value)s" % d for d in runtimes["python_defaults"]) or "(none)")
        if runtimes.get("node_installs") is not None:
            put("node_installs", ", ".join(
                "%s [%s%s]" % (n["version"] or "?", n["source"], ", active" if n["active"] else ", on PATH" if n["on_path"] else "")
                for n in runtimes["node_installs"]) or "(none)")
        if runtimes["git"]:
            put("git_merge_tree_write_tree", runtimes["git"]["merge_tree_write_tree"])
    for runtime, pins in sorted((facts.get("pins") or {}).items()):
        put("pin." + runtime, ", ".join("%s=%s%s" % (d["source"], d["value"], " (up %d)" % d["up"] if d["up"] else "")
                                         for d in pins) or "(none)")
    packages = facts.get("python_packages")
    if packages is not None:
        put("python_packages", "%d (%s)%s" % (packages["count"], ", ".join(
            "%s %d" % item for item in packages["installers"].items()) or "none",
            " [partial]" if packages["errors"] else ""))
        if packages["errors"]:
            put("python_packages_errors", ", ".join(packages["errors"]))
    listeners = facts.get("listeners")
    if listeners is not None:
        if not listeners.get("measured"):
            put("listening", "unmeasured (" + ", ".join(listeners.get("errors") or ["unknown"]) + ")")
        elif "bindings" in listeners:
            show = lambda b: ("[%s]" % b["address"] if ":" in b["address"] else b["address"]) + ":%d" % b["port"]
            put("listening", ", ".join(show(b) for b in listeners["bindings"]) or "(none)")
        else:
            put("listening_tcp_ports", ", ".join(map(str, listeners["tcp_ports"])) or "(none)")
    return "\n".join(lines) + "\n"


def main(argv=None):
    """Direct single-file entry point; no-argument use observes current workspace."""
    import argparse
    parser = argparse.ArgumentParser(description="Read-only AI environment introduction")
    parser.suggest_on_error = True  # 🤔 argparse 3.14+: "maybe you meant" for choices; older Pythons ignore it
    parser.add_argument("--directory", default=".",help="workspace to observe (default: .)")
    parser.add_argument("--format", choices=("text", "markdown", "json"), default="text",help="output format (default: %(default)s)")
    parser.add_argument("--versions", action="store_true",help="also run each found tool's fixed version command")
    parser.add_argument("--minimal", action="store_true",
                        help="OS/runtime only; omit workspace and tool observations")
    parser.add_argument("--no-network", action="store_true",
                        help="omit host name, addresses, routes, DNS, listeners, hosts mappings and container hints")
    parser.add_argument("--no-probes", action="store_true",
                        help="do not run the docker / getent / nvidia-smi probes")
    parser.add_argument("--reach", nargs="+", metavar="HOST",
                        help="opt-in: TCP + TLS handshake to each HOST[:PORT] (via HTTPS_PROXY unless NO_PROXY); "
                             "prints one line per host, or JSON with --format json, and exits 1 unless all are ok")
    parser.add_argument("--reach-timeout", type=float, default=5,help="seconds per --reach host (default: %(default)s)")
    parser.add_argument("--runner-env", action="store_true",
                        help="emit CI runner image fingerprint (offline by default)")
    parser.add_argument("--runner-env-json", action="store_true",
                        help="with --runner-env, print runner-fingerprint/1 JSON instead of summary")
    parser.add_argument("--runner-env-imds", action="store_true",
                        help="with --runner-env, also query cloud instance metadata (short timeout)")
    parser.add_argument("--runner-env-dpkg-list", metavar="PATH",
                        help="with --runner-env on Linux, write full dpkg-query list to PATH")
    parser.add_argument("--runner-env-github-summary", action="store_true",
                        help="with --runner-env, append summary to GITHUB_STEP_SUMMARY when set")
    args = parser.parse_args(argv)
    runner_flags = (args.runner_env_json or args.runner_env_imds or args.runner_env_dpkg_list
                    or args.runner_env_github_summary)
    if runner_flags and not args.runner_env:
        print("runner-env flags require --runner-env", file=sys.stderr)
        return 2
    if args.reach:
        try:
            rows = reach(args.reach, timeout=args.reach_timeout)
        except ValueError as error:
            print(str(error), file=sys.stderr)
            return 2
        if args.format == "json":
            print(to_json({"reach": rows}), end="")
        else:
            for row in rows:
                detail = " (%s)" % row["detail"] if row["detail"] else ""
                via = " via " + row["via"] if row["via"] else ""
                ms = " %dms" % row["ms"] if row["ms"] is not None else ""
                print("reach.%s: %s%s%s%s" % (row["host"], row["status"], detail, via, ms))
        return 0 if all(row["status"] == "ok" for row in rows) else 1
    if args.runner_env:
        fingerprint = runner_fingerprint(dpkg_list_path=args.runner_env_dpkg_list,
                                         imds=args.runner_env_imds)
        if args.runner_env_json:
            print(to_json(fingerprint), end="")
        else:
            print(runner_fingerprint_summary(fingerprint), end="")
        if args.runner_env_github_summary:
            summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
            if summary_path:
                try:
                    with open(summary_path, "a", encoding="utf-8") as stream:
                        stream.write("\n## Runner fingerprint\n\n")
                        stream.write(runner_fingerprint_summary(fingerprint))
                except OSError as error:
                    print("GITHUB_STEP_SUMMARY: " + type(error).__name__, file=sys.stderr)
        return 0
    try:
        facts = collect() if args.minimal else diagnose(
            directory=args.directory, versions=args.versions)
    except (OSError, ValueError) as error:
        print(type(error).__name__, file=sys.stderr)
        return 2
    if not args.minimal:
        facts["cwd"] = str(Path(args.directory).absolute())
        facts["session"] = session_facts()
        facts["resources"] = resource_facts()
        if not args.no_network:
            facts["listeners"] = listener_ports(addresses=True)
            facts["container"] = container_facts()
            ipv6 = _ipv6_observation("/proc")
            facts["network"] = network_facts(_ipv6=ipv6)
            facts["hosts"] = hosts_facts(_ipv6=ipv6)
        if not args.no_probes:
            facts["probes"] = probe_all(inventory=facts["commands"])
        facts["runtimes"] = runtime_facts(versions=False)
        if args.versions:
            git = next(row for row in facts["commands"] if row["name"] == "git")
            facts["runtimes"]["git"] = _git_runtime_fact(git)
        facts["pins"] = version_pins(args.directory)
        facts["python_packages"] = python_packages()
    render = {"json": to_json, "markdown": to_markdown, "text": to_text}[args.format]
    print(render(facts), end="")
    partial = bool(facts.get("workspace") and facts["workspace"]["errors"])
    partial |= bool(facts.get("python_packages", {}).get("errors"))
    partial |= any(row["status"] in ("timeout", "execution_error", "nonzero_exit",
                                    "unrecognized_version")
                   for row in facts.get("commands", []))
    return 2 if partial else 0


if __name__ == "__main__":
    raise SystemExit(main())

