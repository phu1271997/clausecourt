"""gltest suite for ClauseCourt (DIRECT mode).

Direct mode runs the contract as a local Python VM with mocked LLM + web,
no network needed. Perfect for CI + fast iteration. Studio deployment is
verified separately (see DEPLOY.md).

Run: gltest tests/ -v

Covers:
- clause registration + rejection paths
- adjudicate happy path with mocked LLM + web
- validator: matching leader payload -> True; different verdict -> False
  (this is the MEANING-not-format consensus check)
- appeal moves state to APPEALED
- resolve_appeal with a DIFFERENT verdict overturns the ruling
  (the overturn flag is derived from verdict delta, not trusted from LLM)
- resolve_appeal with the SAME verdict keeps state RESOLVED
- precedent pool grows over resolved cases
"""

import json
import pytest


CONTRACT = "contracts/clause_court.py"


# ------------------------------------------------------------- helpers


def _mock_ok(vm, llm: dict, web: str = "Log entry: normal case."):
    vm.mock_llm(".*", json.dumps(llm))
    vm.mock_web(".*", {"status": 200, "body": web})


# ------------------------------------------------------------- registry


def test_register_clause_ok(direct_deploy):
    c = direct_deploy(CONTRACT)
    c.register_clause("Members must not vote after unsubscribing.", "DAO")
    clauses = json.loads(c.list_clauses())
    assert len(clauses) == 1
    assert clauses[0]["id"] == "0"
    assert clauses[0]["jurisdiction"] == "DAO"


def test_register_clause_rejects_empty(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    with direct_vm.expect_revert("clause text required"):
        c.register_clause("   ", "DAO")


# ------------------------------------------------------------- adjudicate


def test_adjudicate_creates_resolved_case(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    c.register_clause("Members must not vote after unsubscribing.", "DAO")
    _mock_ok(
        direct_vm,
        {
            "verdict": "APPLIES",
            "severity": 82,
            "precedents": [],
            "reason": "The member cast a vote after unsubscribing.",
        },
        web="Log: user X voted at T+5m; unsubscribe at T-2m.",
    )
    c.adjudicate(
        "0",
        "Voter cast a ballot 5 minutes after unsubscribing.",
        "https://example.com/log",
    )
    case = json.loads(c.get_case("0"))
    assert case["status"] == "RESOLVED"
    assert case["verdict"] == "APPLIES"
    assert case["severity"] == 82
    assert case["severity_band"] == 2  # HIGH
    assert case["precedents"] == []


def test_adjudicate_rejects_bad_url(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    c.register_clause("Rule text", "X")
    _mock_ok(direct_vm, {"verdict": "APPLIES", "severity": 50, "precedents": []})
    with direct_vm.expect_revert("evidence_url must be http(s)"):
        c.adjudicate("0", "Some situation.", "ftp://bad")


def test_adjudicate_rejects_unknown_clause(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    _mock_ok(direct_vm, {"verdict": "APPLIES", "severity": 50, "precedents": []})
    with direct_vm.expect_revert("clause not found"):
        c.adjudicate("99", "Some situation.", "https://example.com")


# ------------------------------------------------------------- validator (MEANING check)


def test_validator_matches_when_leader_verdict_same(direct_vm, direct_deploy):
    """The validator must approve a leader payload with the SAME verdict +
    severity band, even if the reason string differs. This is the make-or-
    break check for the Intelligent Contracts contribution: MEANING, not
    format."""
    c = direct_deploy(CONTRACT)
    c.register_clause("Rule", "X")
    _mock_ok(
        direct_vm,
        {
            "verdict": "APPLIES",
            "severity": 70,
            "precedents": [],
            "reason": "First reasoning.",
        },
    )
    c.adjudicate("0", "Situation.", "https://example.com/a")
    # Leader payload from the mock (matches what leader_fn would emit)
    matching_payload = json.dumps(
        {
            "verdict": "APPLIES",
            "severity": 65,  # different int but SAME band (MED 34-66)? 65 -> band 1; 70 -> band 2
            "precedents": [],
            "reason": "Completely different wording, same meaning.",
        },
        sort_keys=True,
    )
    # 65 (band 1) vs 70 (band 2) -> DIFFERENT band -> validator rejects
    ok = direct_vm.run_validator(leader_result=matching_payload)
    assert ok is False, "band mismatch must fail consensus"

    same_band_payload = json.dumps(
        {
            "verdict": "APPLIES",
            "severity": 72,  # same band 2
            "precedents": [],
            "reason": "Different wording again.",
        },
        sort_keys=True,
    )
    ok = direct_vm.run_validator(leader_result=same_band_payload)
    assert ok is True, "same verdict + same band should consense"


def test_validator_rejects_when_verdict_differs(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    c.register_clause("Rule", "X")
    _mock_ok(
        direct_vm,
        {"verdict": "APPLIES", "severity": 70, "precedents": [], "reason": "r"},
    )
    c.adjudicate("0", "Situation.", "https://example.com/a")
    disagreeing_payload = json.dumps(
        {
            "verdict": "DOES_NOT_APPLY",
            "severity": 70,
            "precedents": [],
            "reason": "Opposite conclusion.",
        },
        sort_keys=True,
    )
    ok = direct_vm.run_validator(leader_result=disagreeing_payload)
    assert ok is False, "different verdicts must not consense"


# ------------------------------------------------------------- appeal


def test_appeal_and_overturn(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    c.register_clause("Members must not vote after unsubscribing.", "DAO")
    _mock_ok(
        direct_vm,
        {
            "verdict": "APPLIES",
            "severity": 70,
            "precedents": [],
            "reason": "Vote after unsubscribe.",
        },
        web="Log: voted at T+5m; unsubscribe at T-2m.",
    )
    c.adjudicate(
        "0",
        "Voter cast a ballot after unsubscribing.",
        "https://example.com/log",
    )

    c.appeal(
        "0",
        "Timestamps in the log are UTC; unsubscribe was actually AFTER the vote.",
        "https://example.com/counter-log",
    )
    case = json.loads(c.get_case("0"))
    assert case["status"] == "APPEALED"

    # Second jury: swap mocks so it produces a DIFFERENT verdict
    direct_vm.clear_mocks()
    _mock_ok(
        direct_vm,
        {
            "new_verdict": "DOES_NOT_APPLY",
            "new_severity": 10,
            "precedents": [],
            "reason": "Counter-log shows vote came before unsubscribe.",
        },
        web="Counter log: vote at T-10m; unsubscribe at T-0m.",
    )
    c.resolve_appeal("0")

    case = json.loads(c.get_case("0"))
    assert case["status"] == "OVERTURNED"
    assert case["verdict"] == "DOES_NOT_APPLY"
    assert case["original_verdict"] == "APPLIES"
    assert case["appeal_count"] == 1


def test_appeal_upheld_when_verdict_same(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    c.register_clause("Rule text", "X")
    _mock_ok(
        direct_vm,
        {
            "verdict": "APPLIES",
            "severity": 60,
            "precedents": [],
            "reason": "First ruling.",
        },
    )
    c.adjudicate("0", "Situation A.", "https://example.com/a")
    c.appeal("0", "Counter arg.", "https://example.com/b")
    direct_vm.clear_mocks()
    _mock_ok(
        direct_vm,
        {
            "new_verdict": "APPLIES",
            "new_severity": 55,
            "precedents": [],
            "reason": "Still applies.",
        },
    )
    c.resolve_appeal("0")
    case = json.loads(c.get_case("0"))
    assert case["status"] == "RESOLVED"
    assert case["verdict"] == "APPLIES"
    assert case["appeal_count"] == 1
    assert case["original_verdict"] == "APPLIES"


def test_appeal_limit_enforced(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    c.register_clause("Rule text", "X")
    _mock_ok(
        direct_vm,
        {"verdict": "APPLIES", "severity": 60, "precedents": [], "reason": "r"},
    )
    c.adjudicate("0", "Situation A.", "https://example.com/a")
    # Round 1
    c.appeal("0", "Arg 1", "https://example.com/1")
    direct_vm.clear_mocks()
    _mock_ok(
        direct_vm,
        {"new_verdict": "APPLIES", "new_severity": 60, "precedents": [],
         "reason": "r"},
    )
    c.resolve_appeal("0")
    # Round 2
    direct_vm.clear_mocks()
    _mock_ok(direct_vm, {"verdict": "APPLIES", "severity": 60, "precedents": []})
    c.appeal("0", "Arg 2", "https://example.com/2")
    direct_vm.clear_mocks()
    _mock_ok(direct_vm,
        {"new_verdict": "APPLIES", "new_severity": 60, "precedents": [],
         "reason": "r"})
    c.resolve_appeal("0")
    # Round 3 must be rejected (MAX_APPEALS_PER_CASE = 2)
    direct_vm.clear_mocks()
    _mock_ok(direct_vm, {"verdict": "APPLIES", "severity": 60, "precedents": []})
    with direct_vm.expect_revert("appeal limit reached"):
        c.appeal("0", "Arg 3", "https://example.com/3")


# ------------------------------------------------------------- precedent pool


def test_validator_consenses_on_single_analog_pool(direct_vm, direct_deploy):
    """Regression for reviewer feedback: when the precedent pool contains a
    single valid analogous case, two juries that both cite it must reach
    consensus. Under the previous flat `MIN_PRECEDENT_OVERLAP = 2` rule the
    overlap (1) fell short of the required (2) and adjudicate reverted. The
    required overlap now scales to `min(2, |leader|, |validator|)`, so a
    one-analog pool cited by both juries consenses at overlap 1."""
    c = direct_deploy(CONTRACT)
    c.register_clause("Rule", "X")
    _mock_ok(
        direct_vm,
        {"verdict": "APPLIES", "severity": 70, "precedents": [], "reason": "seed"},
    )
    c.adjudicate("0", "First situation.", "https://example.com/1")

    direct_vm.clear_mocks()
    _mock_ok(
        direct_vm,
        {
            "verdict": "APPLIES",
            "severity": 70,
            "precedents": ["0"],
            "reason": "cites the sole analog",
        },
    )
    # Under the old validator this call would revert with a consensus failure.
    c.adjudicate("0", "Second situation.", "https://example.com/2")
    case = json.loads(c.get_case("1"))
    assert case["status"] == "RESOLVED"
    assert case["precedents"] == ["0"]

    # Explicit validator check: matching single-analog payload passes.
    matching_payload = json.dumps(
        {
            "verdict": "APPLIES",
            "severity": 71,
            "precedents": ["0"],
            "reason": "different wording, same conclusion",
        },
        sort_keys=True,
    )
    ok = direct_vm.run_validator(leader_result=matching_payload)
    assert ok is True

    # One-empty / one-cited is still disagreement.
    empty_payload = json.dumps(
        {
            "verdict": "APPLIES",
            "severity": 70,
            "precedents": [],
            "reason": "found no analog",
        },
        sort_keys=True,
    )
    ok = direct_vm.run_validator(leader_result=empty_payload)
    assert ok is False


def test_precedent_pool_grows_over_resolved_cases(direct_vm, direct_deploy):
    c = direct_deploy(CONTRACT)
    c.register_clause("Rule text", "X")

    _mock_ok(
        direct_vm,
        {"verdict": "APPLIES", "severity": 70,
         "precedents": [], "reason": "First case."},
    )
    c.adjudicate("0", "Situation one.", "https://example.com/1")

    direct_vm.clear_mocks()
    _mock_ok(
        direct_vm,
        {"verdict": "APPLIES", "severity": 65,
         "precedents": [], "reason": "Second case."},
    )
    c.adjudicate("0", "Situation two.", "https://example.com/2")

    pool = json.loads(c.list_precedent_pool("0"))
    assert len(pool) == 2
    ids = sorted(p["id"] for p in pool)
    assert ids == ["0", "1"]
