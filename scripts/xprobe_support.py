"""Repository-local bootstrap for the locked cli_args provider (tests and CI only)."""
import runpy, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_vendored(name, relpath):
    """relpath under the repository as name, through the locked cli_args (which loads and checks itself)."""
    source = ROOT / "vendor/cli_args.py"
    load = getattr(sys.modules.get("xprobe_cli_args"), "load_vendored", None) or runpy.run_path(str(source))["load_vendored"]
    return load("xprobe_cli_args", source).load_vendored(name, ROOT / relpath)

def xml_root(data, **limits):
    """Real locked Ironmate parser for JUnit integration tests."""
    provider = load_vendored("xprobe_ironmate_xml", "vendor/xml_structure.py")
    return provider.parse_xml_element(data.encode("utf-8") if isinstance(data, str) else data, **limits)
