"""Shared helpers for the direct-mode suite (genlayer-test 0.30.0 fixtures, GenVM v0.4 SDK)."""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone

import pytest

# The runner Studionet executes (Studio v0.123). Override with GENVM_VERSION=<tag> to try another release.
GENVM_VERSION = os.environ.get("GENVM_VERSION", "v0.6.0-rc16")
os.environ["GENVM_VERSION"] = GENVM_VERSION

CONTRACT = "contracts/unison.py"
MODULE = "_contract_unison"
GEN = 10**18
PRIZE = GEN // 10  # 0.1 GEN
STAKE = GEN // 100  # 0.01 GEN

OPEN, FOCUSED, SCATTERED, VOID, CANCELLED = range(5)
FINAL = (FOCUSED, SCATTERED, VOID, CANCELLED)

T0 = int(datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc).timestamp())
QUESTION = "Which planet in our solar system is the largest by diameter?"
RULE = "Two answers match when they name the same planet."


def hx(a) -> str:
    """Lower-case 0x form of an address object, raw bytes or a hex string."""
    if isinstance(a, str):
        return a.lower()
    if hasattr(a, "as_hex"):
        return str(a.as_hex).lower()
    return "0x" + bytes(a).hex()


def at(vm, offset: int) -> None:
    """Move the chain clock to T0 + offset seconds."""
    vm.warp(datetime.fromtimestamp(T0 + offset, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


def act(vm, who, value: int = 0):
    """The next call is made by `who` and carries `value`."""
    try:
        vm.deal(who, 1000 * GEN)
    except Exception:
        pass
    vm.sender = who
    vm.value = value


def commit_hash(rid: int, player, answer: str, salt: str) -> str:
    """The commitment, computed with hashlib: an independent check of the contract's own SHA-256."""
    return hashlib.sha256(f"unison/1|{rid}|{hx(player)}|{answer}|{salt}".encode("utf-8")).hexdigest()


class Wire:
    """Stands in for the chain-level transfer so that payouts can be inspected."""

    sent = []


class Ledger:
    def __init__(self):
        Wire.sent = []

    @property
    def sent(self):
        return Wire.sent

    def to(self, who) -> int:
        key = hx(who)
        return sum(v for a, v in Wire.sent if a == key)

    def total(self) -> int:
        return sum(v for _, v in Wire.sent)

    def count(self) -> int:
        return len(Wire.sent)


@pytest.fixture
def ledger():
    return Ledger()


# ---- a programmable model ------------------------------------------------------------------------------------------

_ANSWER = re.compile(r'<answer n="(\d+)">(.*?)</answer>', re.S)


class FakeLLM:
    """Plays the model behind gl.nondet.exec_prompt. It answers like the real replies do: a JSON text.

    The auditor answers `audit`. The referee groups answers by `topic(text)`: answers with the same topic are put
    together, which is what a good model does for answers that mean the same thing."""

    def __init__(self):
        self.audit = {"verdict": "FOCAL", "kind": "the name of a planet", "note": "A question with one objective answer."}
        self.keywords = {}  # substring (lower case) -> topic
        self.note = "Most players named the same thing."
        self.calls = []
        self.fail = 0  # number of upcoming calls that fail
        self.raw = None  # when set, the next reply is exactly this (text, a list ...)
        self.groups_override = None  # when set: a function (texts) -> groups (1-based)

    def topic(self, text: str) -> str:
        low = text.lower()
        for word, topic in self.keywords.items():
            if word in low:
                return topic
        return "other:" + " ".join(low.replace("!", " ").replace(".", " ").split())

    def __call__(self, data):
        prompt = data["prompt"]
        self.calls.append(prompt)
        if self.fail > 0:
            self.fail -= 1
            raise RuntimeError("the model is down")
        if self.raw is not None:
            raw, self.raw = self.raw, None
            return {"ok": raw if isinstance(raw, str) else json.dumps(raw)}
        if "question auditor of Unison" in prompt:
            return {"ok": json.dumps(self.audit)}
        if "referee of Unison" in prompt:
            texts = [t for _n, t in _ANSWER.findall(prompt)]
            if self.groups_override is not None:
                groups = self.groups_override(texts)
            else:
                by = {}
                for i, t in enumerate(texts):
                    by.setdefault(self.topic(t), []).append(i + 1)
                groups = list(by.values())
            return {"ok": json.dumps({"groups": groups, "note": self.note})}
        raise AssertionError("an unexpected prompt reached the model: " + prompt[:80])

    def referee_calls(self):
        return [c for c in self.calls if "referee of Unison" in c]

    def audit_calls(self):
        return [c for c in self.calls if "question auditor of Unison" in c]


@pytest.fixture
def llm(direct_vm):
    model = FakeLLM()
    model.keywords = {"jupiter": "jupiter", "saturn": "saturn", "neptune": "neptune", "mars": "mars"}
    direct_vm._live_llm_handler = model
    return model


# ---- deployment and a small driver ---------------------------------------------------------------------------------


def _forget_contract_class() -> None:
    """The SDK keeps one contract class per process; drop it so every test can deploy afresh."""
    for name in ("genlayer.contract",):
        registry = sys.modules.get(name)
        if registry is not None and hasattr(registry, "__known_contract__"):
            registry.__known_contract__ = None


def deploy(direct_deploy, direct_vm):
    at(direct_vm, 0)
    direct_vm.check_pickling = True  # the closures handed to the VM must be serializable
    _forget_contract_class()
    c = direct_deploy(CONTRACT, sdk_version=GENVM_VERSION)
    mod = sys.modules[MODULE]

    def send(who, amount):
        Wire.sent.append((hx(who), int(amount)))

    mod._send = send
    Wire.sent = []
    return c


@pytest.fixture
def unison(direct_vm, direct_deploy, ledger, llm):
    return deploy(direct_deploy, direct_vm)


@pytest.fixture
def people(direct_accounts):
    """host, four players and a stranger"""
    host, p1, p2, p3, p4, stranger = (
        __import__("gltest.direct.loader", fromlist=["create_address"]).create_address(n)
        for n in ("host", "p1", "p2", "p3", "p4", "stranger")
    )
    return {"host": host, "p": [p1, p2, p3, p4], "stranger": stranger}


def stats(c) -> dict:
    return json.loads(c.stats())


def books(c) -> dict:
    return json.loads(c.solvency())


def rnd(c, rid: int) -> dict:
    return json.loads(c.get_round(rid))


def entries(c, rid: int) -> list:
    return json.loads(c.entries_of(rid))


def verdict(c, rid: int) -> dict:
    return json.loads(c.verdict_of(rid))


def open_round(vm, c, host, *, question=QUESTION, rule=RULE, prize=PRIZE, stake=STAKE, max_players=4, commit=120,
               reveal=120, quorum=5000):
    act(vm, host, prize)
    return c.open_round(question, rule, stake, max_players, commit, reveal, quorum)


def join(vm, c, rid: int, player, answer: str, salt: str = None, stake: int = STAKE):
    salt = salt or ("salt-" + hx(player)[2:10])
    act(vm, player, stake)
    seat = c.commit(rid, commit_hash(rid, player, answer, salt))
    return seat, salt


def show(vm, c, rid: int, player, answer: str, salt: str):
    act(vm, player, 0)
    return c.reveal(rid, answer, salt)


def settle(vm, c, rid: int, who):
    act(vm, who, 0)
    return c.resolve(rid)


def play_round(vm, c, people, answers, *, rid=None, stake=STAKE, **kw):
    """Opens a round, seats the players, reveals every answer and returns (round id, salts)."""
    n = len(answers)
    kw.setdefault("max_players", n)
    rid = open_round(vm, c, people["host"], stake=stake, **kw) if rid is None else rid
    salts = []
    for player, answer in zip(people["p"], answers):
        _seat, salt = join(vm, c, rid, player, answer, stake=stake)
        salts.append(salt)
    for player, answer, salt in zip(people["p"], answers, salts):
        show(vm, c, rid, player, answer, salt)
    return rid, salts


def refused(call, *args, match: str = None):
    """Runs a call that must be refused by the contract and returns the reason."""
    with pytest.raises(Exception) as info:
        call(*args)
    text = str(getattr(info.value, "data", None) or info.value)
    if match is not None:
        assert match.lower() in text.lower(), f"expected '{match}' in '{text}'"
    return text
