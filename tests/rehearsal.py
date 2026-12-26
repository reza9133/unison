"""A local stand-in for Studionet, for rehearsing scripts/e2e.mjs without a network.

The real contract runs in genlayer-test's direct mode behind a tiny HTTP API; the model is the programmable FakeLLM of
the test suite. Nothing here proves anything about Studionet itself (real validators, real fees, a real model): it
proves that the live script's own logic, arguments and expectations agree with the contract.

    python3 tests/rehearsal.py                     serves on 127.0.0.1:4777
    UNISON_REHEARSAL=http://127.0.0.1:4777 node scripts/e2e.mjs --skip-slow     (or let tests/rehearse.sh do both)
"""
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("GENVM_VERSION", "v0.6.0-rc16")
sys.path.insert(0, str(ROOT / "tests" / "direct"))

from conftest import FakeLLM, GENVM_VERSION, hx  # noqa: E402
from gltest.direct.loader import create_address, deploy_contract  # noqa: E402
from gltest.direct.vm import VMContext  # noqa: E402

NET_FEE = 150_000_000_000_000  # what every transaction costs after the unused fee is refunded
DEFAULT_BALANCE = 10 * 10**18
LOCK = threading.RLock()


class Model(FakeLLM):
    def __call__(self, data):
        if "question auditor of Unison" in data["prompt"] and "personally find beautiful" in data["prompt"]:
            return {"ok": json.dumps({"verdict": "AMBIGUOUS", "kind": "", "note": "Every word is equally good."})}
        return super().__call__(data)


class Chain:
    def __init__(self):
        self.vm = VMContext()
        self.vm.sender = create_address("rehearsal-default")
        self.ctx = self.vm.activate()
        self.ctx.__enter__()
        self.vm.check_pickling = True
        self.model = Model()
        self.model.keywords = {k: k for k in ("jupiter", "saturn", "mars", "neptune", "venus", "mercury")}
        self.vm._live_llm_handler = self.model
        self.advance = 0
        self.contract = None
        self.address = None
        self.balances = {}
        self.receipts = {}
        self.counter = 0
        self.mod = None

    def now(self) -> float:
        return time.time() + self.advance

    def warp(self):
        self.vm.warp(datetime.fromtimestamp(int(self.now()), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def bal(self, who: str) -> int:
        return self.balances.setdefault(who.lower(), DEFAULT_BALANCE)

    def deploy(self, sender: str):
        self.warp()
        self.contract = deploy_contract(ROOT / "contracts" / "unison.py", self.vm, sdk_version=GENVM_VERSION)
        self.mod = sys.modules["_contract_unison"]
        raw = self.vm._contract_address
        self.address = ("0x" + bytes(raw).hex()) if isinstance(raw, (bytes, bytearray)) else hx(raw)
        self.address = "0x" + self.address[2:].rjust(40, "0")[-40:]

        def send(who, amount):
            self.balances[self.address] = self.bal(self.address) - int(amount)
            self.balances[hx(who)] = self.bal(hx(who)) + int(amount)

        self.balances[self.address] = 0  # a new contract holds nothing
        self.mod._send = send
        self.balances[sender.lower()] = self.bal(sender) - NET_FEE
        return self.address

    def as_address(self, text: str):
        from genlayer import Address

        return Address(text)

    def call(self, sender: str, fn: str, args: list, value: int, write: bool):
        self.warp()
        who = self.as_address(sender)
        self.vm.sender = who
        self.vm.value = value if write else 0
        self.vm.deal(who, 10**30)
        try:
            out = getattr(self.contract, fn)(*args)
            ok, error = True, None
        except Exception as err:  # the contract refused the call
            out, ok, error = None, False, str(getattr(err, "data", None) or err)
        if write:
            self.balances[sender.lower()] = self.bal(sender) - NET_FEE
            if value:  # as on Studio: the value moves when the transaction is activated, even if execution then fails
                self.balances[sender.lower()] -= value
                self.balances[self.address] = self.bal(self.address) + value
        return ok, out, error


CHAIN = None


def decode(v):
    if isinstance(v, dict) and "$bigint" in v:
        return int(v["$bigint"])
    if isinstance(v, list):
        return [decode(x) for x in v]
    return v


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("date", formatdate(CHAIN.now(), usegmt=True))
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or "{}")
        with LOCK:
            try:
                if self.path == "/rpc":
                    return self.rpc(body)
                return self.api(body)
            except Exception as err:  # a bug in the rehearsal itself should be loud
                import traceback

                traceback.print_exc()
                return self.reply({"error": {"code": -32000, "message": f"rehearsal error: {err}"}}, 500)

    def rpc(self, body):
        m, p = body["method"], body.get("params", [])
        if m == "eth_chainId":
            return self.reply({"jsonrpc": "2.0", "id": body.get("id"), "result": "0xf24f"})
        if m == "sim_getFeeConfig":
            return self.reply({"jsonrpc": "2.0", "id": body.get("id"), "result": {"rehearsal": True}})
        if m == "eth_getBalance":
            return self.reply({"jsonrpc": "2.0", "id": body.get("id"), "result": hex(CHAIN.bal(p[0]))})
        if m == "sim_fundAccount":
            CHAIN.balances[p[0].lower()] = CHAIN.bal(p[0]) + int(p[1])
            return self.reply({"jsonrpc": "2.0", "id": body.get("id"), "result": True})
        if m == "rehearsal_advanceTo":
            if p[0] > CHAIN.now():
                CHAIN.advance += p[0] - CHAIN.now()
            return self.reply({"jsonrpc": "2.0", "id": body.get("id"), "result": True})
        return self.reply({"jsonrpc": "2.0", "id": body.get("id"), "error": {"code": -32601, "message": "Method not found"}})

    def api(self, body):
        op = body["op"]
        if op == "read":
            ok, out, error = CHAIN.call(body.get("from") or "0x" + "00" * 19 + "01", body["fn"], decode(body["args"]), 0, False)
            if not ok:
                return self.reply({"error": error}, 400)
            return self.reply({"result": out if isinstance(out, (str, bool, type(None))) else str(out)})
        if op == "deploy":
            addr = CHAIN.deploy(body["from"])
            CHAIN.counter += 1
            h = f"0x{CHAIN.counter:064x}"
            CHAIN.receipts[h] = {"statusName": "ACCEPTED", "txExecutionResultName": "FINISHED_WITH_RETURN", "txDataDecoded": {"contractAddress": addr}}
            return self.reply({"hash": h})
        if op == "write":
            if body.get("fees") is None:
                return self.reply({"error": "FeeValueMustBeNonZero (the rehearsal requires fees like Studio v0.123)"}, 400)
            ok, out, error = CHAIN.call(body["from"], body["fn"], decode(body["args"]), int(decode(body.get("value", 0))), True)
            CHAIN.counter += 1
            h = f"0x{CHAIN.counter:064x}"
            CHAIN.receipts[h] = {
                "statusName": "ACCEPTED",
                "txExecutionResultName": "FINISHED_WITH_RETURN" if ok else "FINISHED_WITH_ERROR",
                "error": error,
            }
            return self.reply({"hash": h})
        if op == "receipt":
            return self.reply({"receipt": CHAIN.receipts[body["hash"]]})
        return self.reply({"error": f"unknown op {op}"}, 400)


def main():
    global CHAIN
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 4777
    CHAIN = Chain()
    server = HTTPServer(("127.0.0.1", port), Handler)
    print(f"rehearsal chain on http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
