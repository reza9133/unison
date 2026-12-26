"""What validators do: they run the same code on their own reading of the model and must reach the same decision."""

import json
import re
import sys

import pytest

from conftest import *  # noqa: F401,F403


def resolved_round(vm, c, people, answers, **kw):
    rid, _ = play_round(vm, c, people, answers, **kw)
    vm.clear_validators()
    settle(vm, c, rid, people["stranger"])
    return rid


# ---- the question audit ------------------------------------------------------------------------------------------------------


def test_a_validator_with_the_same_view_accepts_the_audit(direct_vm, unison, people, llm):
    direct_vm.clear_validators()
    open_round(direct_vm, unison, people["host"])
    assert direct_vm.run_validator() is True


def test_a_validator_that_finds_the_question_unsuitable_rejects_a_leader_that_accepted_it(direct_vm, unison, people, llm):
    direct_vm.clear_validators()
    open_round(direct_vm, unison, people["host"])
    llm.audit = {"verdict": "AMBIGUOUS", "kind": "", "note": "No common answer."}
    assert direct_vm.run_validator() is False


def test_a_validator_that_finds_it_fine_rejects_a_leader_that_refused_it(direct_vm, unison, people, llm):
    llm.audit = {"verdict": "UNSAFE", "kind": "", "note": "Private data."}
    direct_vm.clear_validators()
    act(direct_vm, people["host"], PRIZE)
    assert unison.open_round(QUESTION, RULE, STAKE, 4, 120, 120, 5000) == -1
    llm.audit = {"verdict": "FOCAL", "kind": "k", "note": "n"}
    assert direct_vm.run_validator() is False


def test_two_different_refusals_do_not_agree(direct_vm, unison, people, llm):
    llm.audit = {"verdict": "UNSAFE", "kind": "", "note": "x"}
    direct_vm.clear_validators()
    act(direct_vm, people["host"], PRIZE)
    assert unison.open_round(QUESTION, RULE, STAKE, 4, 120, 120, 5000) == -1
    llm.audit = {"verdict": "AMBIGUOUS", "kind": "", "note": "y"}
    assert direct_vm.run_validator() is False  # the refusal is stored under its verdict, so the verdict must match
    llm.audit = {"verdict": "UNSAFE", "kind": "", "note": "other words"}
    assert direct_vm.run_validator() is True


def test_different_wording_of_the_same_decision_is_accepted(direct_vm, unison, people, llm):
    direct_vm.clear_validators()
    open_round(direct_vm, unison, people["host"])
    llm.audit = {"verdict": "FOCAL", "kind": "a totally different phrase", "note": "another sentence"}
    assert direct_vm.run_validator() is True


@pytest.mark.parametrize(
    "forged",
    [
        {"ok": True, "verdict": "FOCAL", "kind": "<b>x</b>", "note": ""},
        {"ok": True, "verdict": "AMBIGUOUS", "kind": "", "note": ""},
        {"ok": "true", "verdict": "FOCAL", "kind": "", "note": ""},
        {"verdict": "FOCAL"},
        "FOCAL",
        None,
    ],
)
def test_a_forged_audit_is_rejected(direct_vm, unison, people, llm, forged):
    direct_vm.clear_validators()
    open_round(direct_vm, unison, people["host"])
    assert direct_vm.run_validator(leader_result=forged) is False


def test_a_leader_that_failed_is_never_accepted(direct_vm, unison, people, llm):
    direct_vm.clear_validators()
    open_round(direct_vm, unison, people["host"])
    assert direct_vm.run_validator(leader_error=Exception("[LLM_ERROR] the model could not answer")) is False


def test_a_validator_whose_own_model_fails_does_not_agree(direct_vm, unison, people, llm):
    direct_vm.clear_validators()
    open_round(direct_vm, unison, people["host"])
    llm.fail = 1
    with pytest.raises(Exception, match="LLM_ERROR"):  # on the chain this is a disagreement
        direct_vm.run_validator()


# ---- the referee --------------------------------------------------------------------------------------------------------------


def test_a_validator_with_the_same_view_accepts_the_grouping(direct_vm, unison, people, llm):
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Saturn", "Mars"])
    assert direct_vm.run_validator() is True


def test_a_validator_that_would_pick_other_winners_rejects(direct_vm, unison, people, llm):
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Saturn", "Mars"])
    llm.groups_override = lambda texts: [[i + 1] for i in range(len(texts))]  # it sees no two answers alike
    assert direct_vm.run_validator() is False


def test_a_validator_that_sees_a_focal_point_the_leader_missed_rejects(direct_vm, unison, people, llm):
    llm.groups_override = lambda texts: [[i + 1] for i in range(len(texts))]
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Saturn", "Mars"])
    llm.groups_override = None
    assert direct_vm.run_validator() is False


def test_a_validator_that_groups_the_losers_differently_still_accepts(direct_vm, unison, people, llm):
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Jupiter!!", "Saturn", "Mars"][:4],
                   max_players=4)
    llm.groups_override = lambda texts: [[i + 1 for i, t in enumerate(texts) if "upiter" in t],
                                         [i + 1 for i, t in enumerate(texts) if "upiter" not in t]]
    assert direct_vm.run_validator() is True  # Saturn and Mars together: still a loser group


def test_a_forged_grouping_that_crowns_the_wrong_answers_is_rejected(direct_vm, unison, people, llm):
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Saturn", "Mars"])
    forged = {"groups": [[0], [1], [2]], "note": "forged"}  # 3 forms in the round; honest winners are two of them
    assert direct_vm.run_validator(leader_result=forged) is False


def test_a_forged_grouping_that_is_not_a_partition_is_rejected(direct_vm, unison, people, llm):
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Saturn", "Mars"])
    for forged in (
        {"groups": [[0, 1, 2, 2]], "note": "x"},
        {"groups": [[0, 1]], "note": "x"},
        {"groups": [[1, 0], [2]], "note": "x"},
        {"groups": "all", "note": "x"},
        {"groups": [[0, 1], [2]], "note": "<x>"},
        {"note": "x"},
        [],
        None,
    ):
        assert direct_vm.run_validator(leader_result=forged) is False, forged


def test_a_leader_that_failed_during_resolution_is_never_accepted(direct_vm, unison, people, llm):
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Saturn", "Mars"])
    assert direct_vm.run_validator(leader_error=Exception("[LLM_ERROR] nope")) is False


def test_unanimous_rounds_and_voids_never_reach_the_validators(direct_vm, unison, people, llm):
    direct_vm.clear_validators()
    rid, _ = play_round(direct_vm, unison, people, ["Jupiter", "Jupiter", "Jupiter", "Jupiter"])
    direct_vm.clear_validators()
    settle(direct_vm, unison, rid, people["host"])
    with pytest.raises(RuntimeError, match="No validator captured"):
        direct_vm.run_validator()


def test_the_validator_judges_the_same_prompt_as_the_leader(direct_vm, unison, people, llm):
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Saturn", "Mars"])
    n_before = len(llm.referee_calls())
    assert direct_vm.run_validator() is True
    assert len(llm.referee_calls()) == n_before + 1
    assert llm.referee_calls()[-1] == llm.referee_calls()[-2]


def test_closures_handed_to_the_vm_survive_pickling(direct_vm, unison, people, llm):
    """deploy() switches pickle checking on, so every run_nondet in this suite already proved it; this makes it explicit."""
    assert direct_vm.check_pickling is True
    resolved_round(direct_vm, unison, people, ["Jupiter", "the planet Jupiter", "Saturn", "Mars"])
