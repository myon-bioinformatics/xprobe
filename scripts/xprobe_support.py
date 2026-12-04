"""Repository-local bootstrap for the locked cli_args provider (tests and CI only)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_vendored(name, relpath):
    """Bind the repository root; delegate trusted source loading to cli_args."""
    key = "xprobe_cli_args"
    source = (ROOT / "vendor/cli_args.py").resolve(strict=True)
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, source)
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(key, None)
            raise
    provider = sys.modules[key]
    if Path(provider.__file__).resolve() != source:
        raise ImportError("cli_args already loaded from a different source")
    return provider.load_vendored(name, ROOT / relpath)
