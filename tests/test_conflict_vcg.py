import copy
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path

import pytest


SDK = "v0.6.0-rc5"
ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures"

CHARTER = (
    "Rule 1 (Standalone Eligibility): A single proposal is ELIGIBLE if it states explicit numeric UTC start and end hours, "
    "a clear spatial footprint, and a complete standalone activity description (not TBD/unspecified); otherwise return INELIGIBLE (or UNCLEAR). "
    "Rule 2 (Pairwise Coexistence): Return MUTUALLY_EXCLUSIVE if stated hours overlap or one imposes an exclusive lockout during the other's hours. "
    "Return UNCLEAR if stated hours are disjoint yet one text states cross-event interference depends on an unstated external facility parameter (e.g., HVAC rate). "
    "Return COMPATIBLE only when schedules are disjoint and neither text indicates unverified cross-event interference."
)
RESOURCE = "Civic Commons Main Hall (single enclosed indoor auditorium, booking day 2027-06-15)."

T_DEPLOY = "2030-01-01T10:00:00Z"
T_COMMIT_DL = "2030-01-01T12:00:00Z"
T_REVEAL = "2030-01-01T13:00:00Z"
T_REVEAL_DL = "2030-01-01T14:00:00Z"
T_ADJ = "2030-01-01T15:00:00Z"
T_ADJ_DL = "2030-01-01T18:00:00Z"
T_AFTER_DL = "2030-01-01T18:05:00Z"


def addr(value) -> str:
    return "0x" + value.hex() if isinstance(value, bytes) else str(value).lower()


def sha256_bytes(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def url_for(name: str) -> str:
    return f"https://raw.githubusercontent.com/JWattjr/semantic-conflict-vcg/main/fixtures/{name}"


def deploy_auction(vm, deployer, owner, **overrides):
    args = dict(
        auction_id="hall-2027-06-15",
        resource_description=RESOURCE,
        conflict_charter=CHARTER,
        commit_deadline_iso=T_COMMIT_DL,
        reveal_deadline_iso=T_REVEAL_DL,
        adjudication_deadline_iso=T_ADJ_DL,
    )
    args.update(overrides)
    vm.sender = owner
    vm.warp(T_DEPLOY)
    return deployer("contracts/semantic_conflict_vcg.py", *args.values(), sdk_version=SDK)


def assert_conserved(contract):
    acct = contract.get_accounting()
    assert acct["synthetic_units_only"] is True
    assert acct["conserved"] is True
    assert acct["deposits_in"] == acct["vcg_revenue_units"] + acct["refunded_units"] + acct["held_for_refund_units"]
    assert min(acct["deposits_in"], acct["vcg_revenue_units"], acct["refunded_units"], acct["held_for_refund_units"]) >= 0
    return acct


@contextmanager
def assert_reverts_unchanged(vm, contract, match: str):
    before = (
        contract.get_auction(),
        contract.get_conflict_graph(),
        contract.get_settlement(),
        assert_conserved(contract),
    )
    with vm.expect_revert(match):
        yield
    after = (
        contract.get_auction(),
        contract.get_conflict_graph(),
        contract.get_settlement(),
        assert_conserved(contract),
    )
    assert after == before


def commit_and_prepare(contract, vm, bidder, bid_units: int, deposit_units: int, url: str, expected_sha: str, salt: str):
    with vm.prank(bidder):
        commitment = contract.get_commitment_hash(bid_units, url, expected_sha, salt)
        contract.commit_bid(commitment, deposit_units)
    assert_conserved(contract)
    return (bidder, bid_units, deposit_units, url, expected_sha, salt, commitment)


def reveal(contract, vm, row):
    bidder, bid_units, _, url, expected_sha, salt, _ = row
    with vm.prank(bidder):
        contract.reveal_bid(bid_units, url, expected_sha, salt)
    assert_conserved(contract)


def mock_bidder(vm, url: str, body, eligibility: str | None = None, raw_llm: str | None = None, status: int = 200):
    vm.clear_mocks()
    vm.mock_web(url.replace(".", r"\."), {"status": status, "body": body})
    if raw_llm is not None:
        vm.mock_llm(r"SEMANTIC CONFLICT VCG BIDDER ELIGIBILITY AUDIT", raw_llm)
    elif eligibility is not None:
        vm.mock_llm(
            r"SEMANTIC CONFLICT VCG BIDDER ELIGIBILITY AUDIT",
            json.dumps(json.dumps({"eligibility": eligibility})),
        )


def mock_pair(
    vm,
    url_a: str,
    body_a,
    url_b: str,
    body_b,
    verdict: str | None = None,
    raw_llm: str | None = None,
    status_a: int = 200,
    status_b: int = 200,
):
    vm.clear_mocks()
    vm.mock_web(url_a.replace(".", r"\."), {"status": status_a, "body": body_a})
    vm.mock_web(url_b.replace(".", r"\."), {"status": status_b, "body": body_b})
    if raw_llm is not None:
        vm.mock_llm(r"SEMANTIC CONFLICT VCG PAIR AUDIT", raw_llm)
    elif verdict is not None:
        vm.mock_llm(r"SEMANTIC CONFLICT VCG PAIR AUDIT", json.dumps(json.dumps({"verdict": verdict})))


def make_bidders(direct_alice, direct_bob, direct_charlie):
    dave = bytes.fromhex("44" * 20)
    eve = bytes.fromhex("55" * 20)
    frank = bytes.fromhex("66" * 20)
    return direct_alice, direct_bob, direct_charlie, dave, eve, frank


def adjudicate_eligible(contract, vm, bidder, url: str, body: bytes, caller=None):
    mock_bidder(vm, url, body, eligibility="ELIGIBLE")
    if caller is not None:
        with vm.prank(caller):
            res = contract.adjudicate_bidder(addr(bidder))
    else:
        res = contract.adjudicate_bidder(addr(bidder))
    assert res["eligible"] is True
    assert res["eligibility"] == "ELIGIBLE"
    assert vm.run_validator() is True
    return res


def test_five_bidder_coalition_beats_p3_excludes_highest_invalid_p4_and_blocks_unclear_p5(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob, direct_charlie
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    p1, p2, p3, p4, p5, _ = make_bidders(direct_alice, direct_bob, direct_charlie)

    b1 = fixture_bytes("p1_morning_recital.txt")
    b2 = fixture_bytes("p2_afternoon_workshop.txt")
    b3 = fixture_bytes("p3_fullday_rigging.txt")
    b4 = fixture_bytes("p4_ambiguous_tbd.txt")
    b5 = fixture_bytes("p5_midday_hvac_test.txt")

    u1 = url_for("p1_morning_recital.txt")
    u2 = url_for("p2_afternoon_workshop.txt")
    u3 = url_for("p3_fullday_rigging.txt")
    u4 = url_for("p4_ambiguous_tbd.txt")
    u5 = url_for("p5_midday_hvac_test.txt")

    # P1=60 (dep 80), P2=50, P3=90, P4=120 (highest bid, tampered digest!), P5=35
    bad_p4_sha = "sha256:" + "1" * 64
    rows = [
        commit_and_prepare(c, direct_vm, p1, 60, 80, u1, sha256_bytes(b1), "salt-p1-000000000001"),
        commit_and_prepare(c, direct_vm, p2, 50, 50, u2, sha256_bytes(b2), "salt-p2-000000000002"),
        commit_and_prepare(c, direct_vm, p3, 90, 90, u3, sha256_bytes(b3), "salt-p3-000000000003"),
        commit_and_prepare(c, direct_vm, p4, 120, 120, u4, bad_p4_sha, "salt-p4-000000000004"),
        commit_and_prepare(c, direct_vm, p5, 35, 35, u5, sha256_bytes(b5), "salt-p5-000000000005"),
    ]
    assert assert_conserved(c)["deposits_in"] == 375

    direct_vm.warp(T_REVEAL)
    for r in rows:
        reveal(c, direct_vm, r)

    # Premature bidder adjudication before reveal_deadline reverts
    with assert_reverts_unchanged(direct_vm, c, "after reveal deadline"):
        c.adjudicate_bidder(addr(p1))

    direct_vm.warp(T_ADJ)
    # Premature settle before bidder eligibility reverts
    with assert_reverts_unchanged(direct_vm, c, "eligibility adjudication"):
        c.settle()
    # Premature pair adjudication before bidder eligibility reverts
    with assert_reverts_unchanged(direct_vm, c, "bidder-level eligibility"):
        c.adjudicate_pair(addr(p1), addr(p2))

    outsider = bytes.fromhex("99" * 20)
    # Adjudicate eligibility for all 5 revealed bidders
    adjudicate_eligible(c, direct_vm, p1, u1, b1, caller=outsider)
    adjudicate_eligible(c, direct_vm, p2, u2, b2, caller=outsider)
    adjudicate_eligible(c, direct_vm, p3, u3, b3, caller=outsider)
    adjudicate_eligible(c, direct_vm, p5, u5, b5, caller=outsider)

    # P4=120 fails source digest verification -> INELIGIBLE (SOURCE_INVALID), even if LLM mock says ELIGIBLE
    mock_bidder(direct_vm, u4, b4, eligibility="ELIGIBLE")
    with direct_vm.prank(outsider):
        p4_res = c.adjudicate_bidder(addr(p4))
    assert p4_res["eligible"] is False
    assert p4_res["eligibility"] == "INELIGIBLE"
    assert p4_res["reason_code"] == "SOURCE_INVALID"
    assert p4_res["source"]["status"] == "DIGEST_MISMATCH"
    assert direct_vm.run_validator() is True

    # Re-adjudicating same bidder reverts
    with assert_reverts_unchanged(direct_vm, c, "already been adjudicated"):
        c.adjudicate_bidder(addr(p4))

    # Pair adjudication involving ineligible P4 reverts
    with assert_reverts_unchanged(direct_vm, c, "independently eligible bidders"):
        c.adjudicate_pair(addr(p1), addr(p4))

    # Premature settle before eligible pairs adjudicated reverts
    with assert_reverts_unchanged(direct_vm, c, "must be adjudicated"):
        c.settle()

    # Exact 6 pairs among eligible {P1, P2, P3, P5}
    pairs = [
        (p1, u1, b1, p2, u2, b2, "COMPATIBLE"),
        (p1, u1, b1, p3, u3, b3, "MUTUALLY_EXCLUSIVE"),
        (p2, u2, b2, p3, u3, b3, "MUTUALLY_EXCLUSIVE"),
        (p3, u3, b3, p5, u5, b5, "MUTUALLY_EXCLUSIVE"),
        (p1, u1, b1, p5, u5, b5, "UNCLEAR"),
        (p2, u2, b2, p5, u5, b5, "UNCLEAR"),
    ]
    for a, ua, ba, b, ub, bb, verdict in pairs:
        mock_pair(direct_vm, ua, ba, ub, bb, verdict=verdict)
        with direct_vm.prank(outsider):
            res = c.adjudicate_pair(addr(a), addr(b))
        assert res["verdict"] == verdict
        assert res["conflict_edge"] is (verdict != "COMPATIBLE")
        assert direct_vm.run_validator() is True

    # Reversed duplicate pair reverts
    with assert_reverts_unchanged(direct_vm, c, "already been adjudicated"):
        c.adjudicate_pair(addr(p2), addr(p1))

    # Settle permissionlessly
    with direct_vm.prank(outsider):
        s = c.settle()

    assert s["outcome"] == "SETTLED"
    assert sorted(s["eligible_bidders"]) == sorted([addr(p1), addr(p2), addr(p3), addr(p5)])
    assert [row["bidder"] for row in s["ineligible_bidders"]] == [addr(p4)]
    assert sorted(s["winners"]) == sorted([addr(p1), addr(p2)])
    assert s["total_winning_weight"] == 110
    assert s["vcg_prices"] == {addr(p1): 40, addr(p2): 30}
    assert s["vcg_revenue_units"] == 70
    # Confirm P4 never enters either counterfactual
    for w in (addr(p1), addr(p2)):
        assert addr(p4) not in s["counterfactuals"][w]["without_winner_subset"]
        assert s["counterfactuals"][w]["without_winner_weight"] == 90
    assert s["refunds"] == {addr(p1): 40, addr(p2): 20, addr(p3): 90, addr(p4): 120, addr(p5): 35}

    for bidder, exp in ((p1, 40), (p2, 20), (p3, 90), (p4, 120), (p5, 35)):
        with direct_vm.prank(bidder):
            assert c.withdraw() == exp
        assert_conserved(c)

    acct = assert_conserved(c)
    assert acct["held_for_refund_units"] == 0
    assert acct["refunded_units"] == 305
    assert acct["vcg_revenue_units"] == 70

    # Replay withdraw reverts
    with direct_vm.prank(p1), assert_reverts_unchanged(direct_vm, c, "already been withdrawn"):
        c.withdraw()


@pytest.mark.parametrize("failure_kind", ["SOURCE_INVALID", "LLM_INELIGIBLE", "LLM_UNCLEAR"])
def test_lone_invalid_reveal_cannot_win_and_receives_full_refund(
    direct_vm, direct_deploy, direct_owner, direct_alice, failure_kind
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b4 = fixture_bytes("p4_ambiguous_tbd.txt")
    u4 = url_for("p4_ambiguous_tbd.txt")
    sha = "sha256:" + "a" * 64 if failure_kind == "SOURCE_INVALID" else sha256_bytes(b4)
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 100, 100, u4, sha, f"salt-lone-{failure_kind}-01")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    direct_vm.warp(T_ADJ)

    # Lone reveal CANNOT bypass adjudicate_bidder
    with assert_reverts_unchanged(direct_vm, c, "eligibility adjudication"):
        c.settle()

    if failure_kind == "SOURCE_INVALID":
        mock_bidder(direct_vm, u4, b4, eligibility="ELIGIBLE")
    elif failure_kind == "LLM_INELIGIBLE":
        mock_bidder(direct_vm, u4, b4, eligibility="INELIGIBLE")
    else:
        mock_bidder(direct_vm, u4, b4, eligibility="UNCLEAR")

    res = c.adjudicate_bidder(addr(direct_alice))
    assert res["eligible"] is False
    assert direct_vm.run_validator() is True

    s = c.settle()
    assert s["eligible_bidders"] == []
    assert [row["bidder"] for row in s["ineligible_bidders"]] == [addr(direct_alice)]
    assert s["winners"] == []
    assert s["total_winning_weight"] == 0
    assert s["vcg_revenue_units"] == 0
    assert s["refunds"] == {addr(direct_alice): 100}
    with direct_vm.prank(direct_alice):
        assert c.withdraw() == 100
    assert assert_conserved(c)["held_for_refund_units"] == 0


def test_lone_valid_bidder_passes_eligibility_and_wins_at_zero_vcg(
    direct_vm, direct_deploy, direct_owner, direct_alice
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1 = fixture_bytes("p1_morning_recital.txt")
    u1 = url_for("p1_morning_recital.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 60, 60, u1, sha256_bytes(b1), "salt-lone-valid-0001")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    direct_vm.warp(T_ADJ)

    with assert_reverts_unchanged(direct_vm, c, "eligibility adjudication"):
        c.settle()

    adjudicate_eligible(c, direct_vm, direct_alice, u1, b1)
    s = c.settle()
    assert s["eligible_bidders"] == [addr(direct_alice)]
    assert s["winners"] == [addr(direct_alice)]
    assert s["total_winning_weight"] == 60
    assert s["vcg_prices"] == {addr(direct_alice): 0}
    assert s["refunds"] == {addr(direct_alice): 60}
    with direct_vm.prank(direct_alice):
        assert c.withdraw() == 60
    assert assert_conserved(c)["held_for_refund_units"] == 0


def test_two_bid_unclear_pair_winner_pays_exact_losing_eligible_bid(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b5 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p5_midday_hvac_test.txt")
    u1, u5 = url_for("p1_morning_recital.txt"), url_for("p5_midday_hvac_test.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 70, 70, u1, sha256_bytes(b1), "salt-2unclear-000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 45, 45, u5, sha256_bytes(b5), "salt-2unclear-000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)

    # Both bids pass standalone eligibility
    adjudicate_eligible(c, direct_vm, direct_alice, u1, b1)
    adjudicate_eligible(c, direct_vm, direct_bob, u5, b5)

    # Pair verdict is UNCLEAR -> blocks co-winning, neither bidder excluded from singleton award
    mock_pair(direct_vm, u1, b1, u5, b5, verdict="UNCLEAR")
    pair = c.adjudicate_pair(addr(direct_alice), addr(direct_bob))
    assert pair["verdict"] == "UNCLEAR"
    assert pair["conflict_edge"] is True
    assert direct_vm.run_validator() is True

    s = c.settle()
    assert sorted(s["eligible_bidders"]) == sorted([addr(direct_alice), addr(direct_bob)])
    assert s["winners"] == [addr(direct_alice)]
    assert s["total_winning_weight"] == 70
    # Winner pays exact losing eligible bid (45)
    assert s["vcg_prices"] == {addr(direct_alice): 45}
    assert s["refunds"] == {addr(direct_alice): 25, addr(direct_bob): 45}
    with direct_vm.prank(direct_alice):
        assert c.withdraw() == 25
    with direct_vm.prank(direct_bob):
        assert c.withdraw() == 45
    assert assert_conserved(c)["held_for_refund_units"] == 0


def test_source_availability_changing_after_eligibility_fails_closed_on_pair(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")
    a_first, b_second = (direct_alice, direct_bob) if addr(direct_alice) < addr(direct_bob) else (direct_bob, direct_alice)
    r1 = commit_and_prepare(c, direct_vm, a_first, 60, 60, u1, sha256_bytes(b1), "salt-postelig-000001")
    r2 = commit_and_prepare(c, direct_vm, b_second, 50, 50, u2, sha256_bytes(b2), "salt-postelig-000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)

    # Both sources verified and ELIGIBLE during bidder adjudication
    adjudicate_eligible(c, direct_vm, a_first, u1, b1)
    adjudicate_eligible(c, direct_vm, b_second, u2, b2)

    # Later, during pair adjudication, source A goes 503 offline; LLM mock would say COMPATIBLE
    mock_pair(direct_vm, u1, b"service unavailable", u2, b2, verdict="COMPATIBLE", status_a=503, status_b=200)
    pair = c.adjudicate_pair(addr(a_first), addr(b_second))
    assert pair["verdict"] == "UNCLEAR"
    assert pair["reason_code"] == "SOURCE_INVALID"
    assert pair["conflict_edge"] is True
    assert pair["source_a"]["available"] is False
    assert pair["source_a"]["status"] == "HTTP_NON_200"
    assert direct_vm.run_validator() is True

    # Must NOT allow co-winning; higher eligible bid wins alone paying 50
    s = c.settle()
    assert s["winners"] == [addr(a_first)]
    assert s["vcg_prices"] == {addr(a_first): 50}
    assert_conserved(c)


def test_highest_bidder_llm_ineligible_excluded_from_mwis_and_counterfactuals(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob, direct_charlie
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2, b4 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt"), fixture_bytes("p4_ambiguous_tbd.txt")
    u1, u2, u4 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt"), url_for("p4_ambiguous_tbd.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 60, 60, u1, sha256_bytes(b1), "salt-highinel-000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 50, 50, u2, sha256_bytes(b2), "salt-highinel-000002")
    r3 = commit_and_prepare(c, direct_vm, direct_charlie, 200, 200, u4, sha256_bytes(b4), "salt-highinel-000003")
    direct_vm.warp(T_REVEAL)
    for r in (r1, r2, r3):
        reveal(c, direct_vm, r)
    direct_vm.warp(T_ADJ)

    adjudicate_eligible(c, direct_vm, direct_alice, u1, b1)
    adjudicate_eligible(c, direct_vm, direct_bob, u2, b2)
    mock_bidder(direct_vm, u4, b4, eligibility="INELIGIBLE")
    c3 = c.adjudicate_bidder(addr(direct_charlie))
    assert c3["eligible"] is False
    assert c3["reason_code"] == "JUDGED"
    assert direct_vm.run_validator() is True

    mock_pair(direct_vm, u1, b1, u2, b2, verdict="COMPATIBLE")
    c.adjudicate_pair(addr(direct_alice), addr(direct_bob))
    assert direct_vm.run_validator() is True

    s = c.settle()
    assert sorted(s["winners"]) == sorted([addr(direct_alice), addr(direct_bob)])
    assert s["vcg_prices"] == {addr(direct_alice): 0, addr(direct_bob): 0}
    assert s["refunds"] == {addr(direct_alice): 60, addr(direct_bob): 50, addr(direct_charlie): 200}
    assert_conserved(c)


def test_adversarial_leader_forged_fields_rejected_on_bidder_and_pair(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 60, 60, u1, sha256_bytes(b1), "salt-adv-00000000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 50, 50, u2, sha256_bytes(b2), "salt-adv-00000000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)

    # Adversarial leader on adjudicate_bidder
    honest_b1 = adjudicate_eligible(c, direct_vm, direct_alice, u1, b1)
    for field, val in (("snapshot_digest", "sha256:" + "0" * 64), ("reason_code", "SOURCE_INVALID"), ("eligible", False)):
        forged = copy.deepcopy(honest_b1)
        forged[field] = val
        assert direct_vm.run_validator(leader_result=forged) is False
    forged_bytes = copy.deepcopy(honest_b1)
    forged_bytes["source"]["raw_bytes"] += 1
    assert direct_vm.run_validator(leader_result=forged_bytes) is False
    mock_bidder(direct_vm, u1, b1, eligibility="INELIGIBLE")
    assert direct_vm.run_validator(leader_result=honest_b1) is False

    adjudicate_eligible(c, direct_vm, direct_bob, u2, b2)

    # Adversarial leader on adjudicate_pair
    mock_pair(direct_vm, u1, b1, u2, b2, verdict="COMPATIBLE")
    honest_pair = c.adjudicate_pair(addr(direct_alice), addr(direct_bob))
    assert direct_vm.run_validator(leader_result=honest_pair) is True
    forged_pb = copy.deepcopy(honest_pair)
    forged_pb["source_a"]["raw_bytes"] += 1
    assert direct_vm.run_validator(leader_result=forged_pb) is False
    forged_pe = copy.deepcopy(honest_pair)
    forged_pe["conflict_edge"] = True
    assert direct_vm.run_validator(leader_result=forged_pe) is False
    mock_pair(direct_vm, u1, b1, u2, b2, verdict="MUTUALLY_EXCLUSIVE")
    assert direct_vm.run_validator(leader_result=honest_pair) is False


@pytest.mark.parametrize(
    "case_name,status_a,body_a,expected_status",
    [
        ("non_200", 404, b"not found", "HTTP_NON_200"),
        ("empty", 200, b"", "EMPTY_BODY"),
        ("whitespace", 200, b"   \n\t  ", "WHITESPACE_ONLY"),
        ("oversized", 200, b"A" * 4001, "OVERSIZED"),
        ("invalid_utf8", 200, b"\xff\xfe\xfd\x80", "INVALID_UTF8"),
        ("digest_mismatch", 200, b"tampered proposal content after commit", "DIGEST_MISMATCH"),
    ],
)
def test_evidence_failures_fail_closed_at_bidder_eligibility(
    direct_vm, direct_deploy, direct_owner, direct_alice,
    case_name, status_a, body_a, expected_status
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    good_b1 = fixture_bytes("p1_morning_recital.txt")
    u1 = url_for("p1_morning_recital.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 60, 60, u1, sha256_bytes(good_b1), f"salt-{case_name}-000001")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    direct_vm.warp(T_ADJ)

    mock_bidder(direct_vm, u1, body_a, eligibility="ELIGIBLE", status=status_a)
    res = c.adjudicate_bidder(addr(direct_alice))
    assert res["eligible"] is False
    assert res["eligibility"] == "INELIGIBLE"
    assert res["reason_code"] == "SOURCE_INVALID"
    assert res["source"]["available"] is False
    assert res["source"]["status"] == expected_status
    assert direct_vm.run_validator() is True

    s = c.settle()
    assert s["winners"] == []
    assert s["refunds"] == {addr(direct_alice): 60}
    assert_conserved(c)


def test_malformed_llm_outputs_and_bid_blind_prompts(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 777123, 888456, u1, sha256_bytes(b1), "salt-blind-000000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 666789, 999321, u2, sha256_bytes(b2), "salt-blind-000000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)

    # Malformed bidder LLM responses rejected
    for bad in (json.dumps(json.dumps({"eligibility": "MAYBE"})), json.dumps(json.dumps({"eligibility": "ELIGIBLE", "x": 1})), json.dumps("bad")):
        mock_bidder(direct_vm, u1, b1, raw_llm=bad)
        with assert_reverts_unchanged(direct_vm, c, "LLM_ERROR"):
            c.adjudicate_bidder(addr(direct_alice))

    # Bid-blind prompt verified on adjudicate_bidder
    for bidder, u, b in ((direct_alice, u1, b1), (direct_bob, u2, b2)):
        direct_vm.clear_mocks()
        direct_vm.mock_web(u.replace(".", r"\."), {"status": 200, "body": b})
        direct_vm.mock_llm(
            r"^(?!.*(777123|888456|666789|999321)).*SEMANTIC CONFLICT VCG BIDDER ELIGIBILITY AUDIT",
            json.dumps(json.dumps({"eligibility": "ELIGIBLE"})),
        )
        assert c.adjudicate_bidder(addr(bidder))["eligible"] is True
        assert direct_vm.run_validator() is True

    # Malformed pair LLM response rejected
    mock_pair(direct_vm, u1, b1, u2, b2, raw_llm=json.dumps(json.dumps({"verdict": "MAYBE"})))
    with assert_reverts_unchanged(direct_vm, c, "LLM_ERROR"):
        c.adjudicate_pair(addr(direct_alice), addr(direct_bob))

    # Bid-blind prompt verified on adjudicate_pair
    direct_vm.clear_mocks()
    direct_vm.mock_web(u1.replace(".", r"\."), {"status": 200, "body": b1})
    direct_vm.mock_web(u2.replace(".", r"\."), {"status": 200, "body": b2})
    direct_vm.mock_llm(
        r"^(?!.*(777123|888456|666789|999321)).*SEMANTIC CONFLICT VCG PAIR AUDIT",
        json.dumps(json.dumps({"verdict": "COMPATIBLE"})),
    )
    assert c.adjudicate_pair(addr(direct_alice), addr(direct_bob))["verdict"] == "COMPATIBLE"
    assert direct_vm.run_validator() is True


def test_commit_reveal_guards_expiry_tie_break_and_caps(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob, direct_charlie
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b3 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p3_fullday_rigging.txt")
    u1, u3 = url_for("p1_morning_recital.txt"), url_for("p3_fullday_rigging.txt")

    for bad_url in ("http://example.com/a.txt", "https://localhost/a.txt", "https://127.0.0.1/a.txt"):
        with direct_vm.prank(direct_alice), direct_vm.expect_revert("EXPECTED"):
            c.get_commitment_hash(10, bad_url, sha256_bytes(b1), "salt-badurl-00000001")

    r1 = commit_and_prepare(c, direct_vm, direct_alice, 75, 75, u1, sha256_bytes(b1), "salt-tie-00000000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 75, 75, u3, sha256_bytes(b3), "salt-tie-00000000002")
    commit_and_prepare(c, direct_vm, direct_charlie, 30, 30, u1, sha256_bytes(b1), "salt-unrev-000000003")

    with direct_vm.prank(direct_alice), assert_reverts_unchanged(direct_vm, c, "commit only once"):
        c.commit_bid(r1[-1], 75)

    direct_vm.warp(T_REVEAL)
    with direct_vm.prank(direct_alice), assert_reverts_unchanged(direct_vm, c, "does not match"):
        c.reveal_bid(76, u1, sha256_bytes(b1), "salt-tie-00000000001")
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)

    direct_vm.warp(T_ADJ)
    adjudicate_eligible(c, direct_vm, direct_alice, u1, b1)
    adjudicate_eligible(c, direct_vm, direct_bob, u3, b3)
    mock_pair(direct_vm, u1, b1, u3, b3, verdict="MUTUALLY_EXCLUSIVE")
    c.adjudicate_pair(addr(direct_alice), addr(direct_bob))
    assert direct_vm.run_validator() is True

    s = c.settle()
    winner = min(addr(direct_alice), addr(direct_bob))
    loser = max(addr(direct_alice), addr(direct_bob))
    assert s["winners"] == [winner]
    assert s["vcg_prices"] == {winner: 75}
    assert s["refunds"] == {winner: 0, loser: 75, addr(direct_charlie): 30}
    assert_conserved(c)


def test_expiry_and_zero_reveals_and_bidder_cap(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob, direct_charlie
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    bidders = make_bidders(direct_alice, direct_bob, direct_charlie)
    b1 = fixture_bytes("p1_morning_recital.txt")
    u1 = url_for("p1_morning_recital.txt")
    for idx in range(5):
        commit_and_prepare(c, direct_vm, bidders[idx], 10, 10, u1, sha256_bytes(b1), f"salt-cap-0000000000{idx}")
    with direct_vm.prank(bidders[5]), assert_reverts_unchanged(direct_vm, c, "bidder cap"):
        h = c.get_commitment_hash(10, u1, sha256_bytes(b1), "salt-cap-00000000005")
        c.commit_bid(h, 10)

    direct_vm.warp(T_AFTER_DL)
    with assert_reverts_unchanged(direct_vm, c, "deadline has passed"):
        c.settle()
    exp = c.expire()
    assert exp["outcome"] == "EXPIRED"
    assert exp["vcg_revenue_units"] == 0
    for idx in range(5):
        with direct_vm.prank(bidders[idx]):
            assert c.withdraw() == 10
    assert assert_conserved(c)["held_for_refund_units"] == 0
