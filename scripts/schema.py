"""Generates abi/unison.abi.json against the exact GenVM runner Studionet executes (v0.6.0-rc16).

genvm-lint validate/schema cannot unpack the .zip runners of GenVM v0.4, so the schema is taken from the SDK itself:
the SDK paths for the contract's runner are set up with genlayer-test's loader and the contract class is passed to the
SDK's own get_schema. Usage:  python3 scripts/schema.py [contracts/unison.py]
"""
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("GENERATING_DOCS", "true")
os.environ["GENERATING_DOCS"] = "true"
RUNNER = os.environ.get("GENVM_VERSION", "v0.6.0-rc16")
path = Path(sys.argv[1] if len(sys.argv) > 1 else "contracts/unison.py").resolve()

from gltest.direct.sdk_loader import setup_sdk_paths  # noqa: E402

setup_sdk_paths(path, RUNNER)
wasi = types.ModuleType("_genlayer_wasi")
wasi.FAKE_VM = True
for name in ("get_balance", "get_self_balance", "gl_call", "storage_read", "storage_write"):
    setattr(wasi, name, lambda *a, **k: 0)
sys.modules["_genlayer_wasi"] = wasi

spec = importlib.util.spec_from_file_location("_contract_schema", path)
module = importlib.util.module_from_spec(spec)
sys.modules["_contract_schema"] = module
spec.loader.exec_module(module)

import genlayer.contract as gc  # noqa: E402
from genlayer._internal.get_schema import get_schema  # noqa: E402

cls = gc.__known_contract__
schema = get_schema(cls)
out = Path("abi") / (path.stem + ".abi.json")
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(schema, indent=2, sort_keys=True))
methods = schema.get("methods", {})
print(f"schema ok: {cls.__name__}, {len(methods)} methods -> {out}")
for n, m in methods.items():
    print(f"  {'view ' if m.get('readonly') else 'write'}{' payable' if m.get('payable') else ''} {n}")
