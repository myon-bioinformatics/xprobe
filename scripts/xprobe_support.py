"""Repository-local helpers for tests and CI: locked providers through xprobe's own cli_args loader."""
from pathlib import Path

import xprobe

ROOT = Path(__file__).resolve().parents[1]


def load_vendored(name, relpath):
    """relpath under the repository as name, through the locked cli_args (which loads and checks itself)."""
    return xprobe._cli_args_module().load_vendored(name, ROOT / relpath)

def xml_root(data, **limits):
    """Real locked Ironmate parser for JUnit integration tests."""
    provider = load_vendored("xprobe_ironmate_xml", "vendor/xml_structure.py")
    return provider.parse_xml_element(data.encode("utf-8") if isinstance(data, str) else data, **limits)
