"""The JavaScript side must agree with the contract: the commitment helper and the settlement verifier that the live
run uses are fed by (and compared with) the contract itself."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import *  # noqa: F401,F403
from test_resolution import credit, settle_call, timed

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def node(*args, stdin=None) -> str:
    res = subprocess.run(["node", *args], cwd=ROOT, input=stdin, capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return res.stdout.strip()


@pytest.mark.parametrize("answer", ["Jupiter", "مشتری", "  spaced  ", "a|b", "😀 emoji", "x" * 80, "tab\there"])
def test_the_js_commitment_equals_the_contracts(direct_vm, unison, people, answer):
    c = unison
    for rid in (0, 7, 123456):
        mine = node("scripts/commit.mjs", str(rid), hx(people["p"][0]).upper().replace("0X", "0x"), answer, "salt-12345")
        assert mine == c.commitment_of(rid, hx(people["p"][0]), answer, "salt-12345")


def verify(row, seats):
    out = json.loads(node("scripts/expect.mjs", stdin=json.dumps({"row": row, "seats": seats})))
    return [int(x) for x in out["pay"]], int(out["host"])


def check_round(c, people, rid, host_before, players_before):
    row, seats = rnd(c, rid), entries(c, rid)
    pay, host = verify(row, seats)
    assert pay == [int(e["payout"]) for e in seats], f"{row['state']}: the verifier disagrees with the contract"
    assert credit(c, people["host"]) - host_before == host
    for k, e in enumerate(seats):
        who = next(p for p in people["p"] if hx(p) == hx(e["player"]))
        assert credit(c, who) - players_before[hx(who)] == pay[k]
    assert sum(pay) + host == int(row["prize"]) + len(seats) * int(row["stake"])


def snapshot_credits(c, people):
    return credit(c, people["host"]), {hx(p): credit(c, p) for p in people["p"]}


def test_the_verifier_agrees_with_every_ending(direct_vm, unison, people):
    c = unison
    cases = []

    def run(name, build):
        before = snapshot_credits(c, people)
        rid = build()
        check_round(c, people, rid, *before)
        cases.append((name, rnd(c, rid)["state"]))

    def focused():
        rid, _ = play_round(direct_vm, c, people, ["Jupiter", "the planet Jupiter", "Jupiter!", "Saturn"], question="Q one is the largest planet which?")
        settle(direct_vm, c, rid, people["stranger"])
        return rid

    def unanimous():
        rid, _ = play_round(direct_vm, c, people, ["Mars", "mars", "MARS!", "Mars."], question="Q two is the red planet which one?")
        settle(direct_vm, c, rid, people["stranger"])
        return rid

    def scattered():
        rid, _ = play_round(direct_vm, c, people, ["Jupiter", "Saturn", "Mars", "Neptune"], question="Q three is about the ringed planet which?")
        settle(direct_vm, c, rid, people["stranger"])
        return rid

    def scattered_with_forfeit():
        rid = timed(direct_vm, c, people, ["Jupiter", "Saturn", "Mars", "Neptune"], reveal_for=[0, 1, 2], question="Q four is about the cold planet which?")
        at(direct_vm, 300)
        settle(direct_vm, c, rid, people["stranger"])
        return rid

    def void_few_reveals():
        at(direct_vm, 0)
        rid = timed(direct_vm, c, people, ["Jupiter", "Jupiter", "Saturn", "Mars"], reveal_for=[0, 1], question="Q five is about the bright planet which?")
        at(direct_vm, 300)
        settle(direct_vm, c, rid, people["stranger"])
        return rid

    def void_unmet():
        at(direct_vm, 0)
        rid = open_round(direct_vm, c, people["host"], question="Q six is about the small planet which?")
        join(direct_vm, c, rid, people["p"][0], "Mercury")
        join(direct_vm, c, rid, people["p"][1], "Mercury")
        at(direct_vm, 130)
        settle(direct_vm, c, rid, people["stranger"])
        return rid

    def void_nobody_reveals():
        at(direct_vm, 0)
        rid = timed(direct_vm, c, people, ["Jupiter", "Jupiter", "Saturn"], reveal_for=[], question="Q seven is about the big planet which?")
        at(direct_vm, 300)
        settle(direct_vm, c, rid, people["stranger"])
        return rid

    def cancelled():
        at(direct_vm, 0)
        rid = open_round(direct_vm, c, people["host"], question="Q eight is about the moon planet which?")
        act(direct_vm, people["host"])
        c.cancel(rid)
        return rid

    def abandoned():
        at(direct_vm, 0)
        rid = timed(direct_vm, c, people, ["Jupiter", "Jupiter", "Saturn", "Mars"], reveal_for=[0, 1, 2], question="Q nine is about the last planet which?")
        at(direct_vm, 5 * 86400)
        settle_call(direct_vm, c, people["stranger"], c.abandon, rid)
        return rid

    for name, build in [("focused", focused), ("unanimous", unanimous), ("scattered", scattered), ("scattered+forfeit", scattered_with_forfeit),
                        ("void: few reveals", void_few_reveals), ("void: unmet", void_unmet), ("void: nobody reveals", void_nobody_reveals),
                        ("cancelled", cancelled), ("abandoned", abandoned)]:
        run(name, build)
    assert {s for _n, s in cases} == {"FOCUSED", "SCATTERED", "VOID", "CANCELLED"}
