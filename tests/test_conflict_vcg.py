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
    "Priority rule: First check whether both proposals clearly specify explicit operating hours and spatial requirements. "
    "If either proposal leaves timing, footprint, or hall closure TBD/unspecified, return UNCLEAR. "
    "Otherwise return COMPATIBLE only if both activities can safely coexist on the same day without overlapping occupancy, "
    "physical interference, or exclusive lockout; otherwise return MUTUALLY_EXCLUSIVE."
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


def mock_pair(vm, url_a: str, body_a, url_b: str, body_b, verdict: str | None = None, raw_llm: str | None = None, status_a: int = 200, status_b: int = 200):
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


def test_coalition_beats_dominant_bidder_with_exact_vcg_and_unclear_fail_closed(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob, direct_charlie
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    p1, p2, p3, p4, _, _ = make_bidders(direct_alice, direct_bob, direct_charlie)

    b1 = fixture_bytes("p1_morning_recital.txt")
    b2 = fixture_bytes("p2_afternoon_workshop.txt")
    b3 = fixture_bytes("p3_fullday_rigging.txt")
    b4 = fixture_bytes("p4_ambiguous_tbd.txt")

    u1, u2, u3, u4 = (
        url_for("p1_morning_recital.txt"),
        url_for("p2_afternoon_workshop.txt"),
        url_for("p3_fullday_rigging.txt"),
        url_for("p4_ambiguous_tbd.txt"),
    )

    # P1=60 (deposit 80 to test excess deposit refund), P2=50, P3=90, P4=70
    rows = [
        commit_and_prepare(c, direct_vm, p1, 60, 80, u1, sha256_bytes(b1), "salt-p1-000000000001"),
        commit_and_prepare(c, direct_vm, p2, 50, 50, u2, sha256_bytes(b2), "salt-p2-000000000002"),
        commit_and_prepare(c, direct_vm, p3, 90, 90, u3, sha256_bytes(b3), "salt-p3-000000000003"),
        commit_and_prepare(c, direct_vm, p4, 70, 70, u4, sha256_bytes(b4), "salt-p4-000000000004"),
    ]
    assert assert_conserved(c)["deposits_in"] == 290

    direct_vm.warp(T_REVEAL)
    for r in rows:
        reveal(c, direct_vm, r)

    # Premature adjudication before reveal_deadline must revert
    with assert_reverts_unchanged(direct_vm, c, "after reveal deadline"):
        c.adjudicate_pair(addr(p1), addr(p2))

    direct_vm.warp(T_ADJ)
    # Premature settle before pairs adjudicated must revert
    with assert_reverts_unchanged(direct_vm, c, "must be adjudicated"):
        c.settle()

    # Adjudicate all 6 pairs (permissionless outsider caller)
    pairs = [
        (p1, u1, b1, p2, u2, b2, "COMPATIBLE"),
        (p1, u1, b1, p3, u3, b3, "MUTUALLY_EXCLUSIVE"),
        (p2, u2, b2, p3, u3, b3, "MUTUALLY_EXCLUSIVE"),
        (p1, u1, b1, p4, u4, b4, "UNCLEAR"),
        (p2, u2, b2, p4, u4, b4, "UNCLEAR"),
        (p3, u3, b3, p4, u4, b4, "UNCLEAR"),
    ]
    outsider = bytes.fromhex("99" * 20)
    for a, ua, ba, b, ub, bb, verdict in pairs:
        mock_pair(direct_vm, ua, ba, ub, bb, verdict=verdict)
        with direct_vm.prank(outsider):
            res = c.adjudicate_pair(addr(a), addr(b))
        assert res["verdict"] == verdict
        assert res["conflict_edge"] is (verdict != "COMPATIBLE")
        assert direct_vm.run_validator() is True

    # Re-adjudicating same pair (even reversed order) must revert
    with assert_reverts_unchanged(direct_vm, c, "already been adjudicated"):
        c.adjudicate_pair(addr(p2), addr(p1))

    # Settle permissionlessly
    with direct_vm.prank(outsider):
        settlement = c.settle()

    assert settlement["outcome"] == "SETTLED"
    assert sorted(settlement["winners"]) == sorted([addr(p1), addr(p2)])
    assert settlement["total_winning_weight"] == 110
    # VCG math:
    # Without P1, best is {P3} = 90; others in {P1,P2} = 50 -> P1 pays 90 - 50 = 40 (deposit 80 -> refund 40)
    # Without P2, best is {P3} = 90; others in {P1,P2} = 60 -> P2 pays 90 - 60 = 30 (deposit 50 -> refund 20)
    assert settlement["vcg_prices"] == {addr(p1): 40, addr(p2): 30}
    assert settlement["vcg_revenue_units"] == 70
    assert settlement["refunds"] == {addr(p1): 40, addr(p2): 20, addr(p3): 90, addr(p4): 70}

    acct = assert_conserved(c)
    assert acct["vcg_revenue_units"] == 70
    assert acct["held_for_refund_units"] == 220

    # Withdraw all refunds
    expected_withdrawals = [(p1, 40), (p2, 20), (p3, 90), (p4, 70)]
    for bidder, expected in expected_withdrawals:
        with direct_vm.prank(bidder):
            got = c.withdraw()
        assert got == expected
        assert_conserved(c)

    final_acct = assert_conserved(c)
    assert final_acct["held_for_refund_units"] == 0
    assert final_acct["refunded_units"] == 220
    assert final_acct["vcg_revenue_units"] == 70

    # Replay withdrawal must revert
    with direct_vm.prank(p1), assert_reverts_unchanged(direct_vm, c, "already been withdrawn"):
        c.withdraw()

    # Post-terminal writes must revert
    with assert_reverts_unchanged(direct_vm, c, "already terminal"):
        c.settle()


def test_all_compatible_winners_pay_zero_vcg_externality(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 60, 60, u1, sha256_bytes(b1), "salt-compat-00000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 50, 50, u2, sha256_bytes(b2), "salt-compat-00000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)
    mock_pair(direct_vm, u1, b1, u2, b2, verdict="COMPATIBLE")
    c.adjudicate_pair(addr(direct_alice), addr(direct_bob))
    assert direct_vm.run_validator() is True
    s = c.settle()
    assert sorted(s["winners"]) == sorted([addr(direct_alice), addr(direct_bob)])
    assert s["vcg_prices"] == {addr(direct_alice): 0, addr(direct_bob): 0}
    assert s["vcg_revenue_units"] == 0


def test_adversarial_leader_forged_fields_rejected_by_validator(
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

    mock_pair(direct_vm, u1, b1, u2, b2, verdict="COMPATIBLE")
    honest = c.adjudicate_pair(addr(direct_alice), addr(direct_bob))
    assert direct_vm.run_validator(leader_result=honest) is True

    # Same headline verdict, forged raw_bytes -> MUST reject
    forged_bytes = copy.deepcopy(honest)
    forged_bytes["source_a"]["raw_bytes"] += 1
    assert direct_vm.run_validator(leader_result=forged_bytes) is False

    # Same headline verdict, forged snapshot_digest -> MUST reject
    forged_snap = copy.deepcopy(honest)
    forged_snap["snapshot_digest"] = "sha256:" + "0" * 64
    assert direct_vm.run_validator(leader_result=forged_snap) is False

    # Same headline verdict, forged reason_code -> MUST reject
    forged_reason = copy.deepcopy(honest)
    forged_reason["reason_code"] = "SOURCE_INVALID"
    assert direct_vm.run_validator(leader_result=forged_reason) is False

    # Same headline verdict, forged conflict_edge -> MUST reject
    forged_edge = copy.deepcopy(honest)
    forged_edge["conflict_edge"] = True
    assert direct_vm.run_validator(leader_result=forged_edge) is False

    # Same headline verdict, extra injected field -> MUST reject
    forged_extra = copy.deepcopy(honest)
    forged_extra["injected"] = "evil"
    assert direct_vm.run_validator(leader_result=forged_extra) is False

    # Validator disagrees on verdict -> MUST reject
    mock_pair(direct_vm, u1, b1, u2, b2, verdict="MUTUALLY_EXCLUSIVE")
    assert direct_vm.run_validator(leader_result=honest) is False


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
def test_evidence_failures_fail_closed_as_unclear_conflict_edge(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob,
    case_name, status_a, body_a, expected_status
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    good_b1 = fixture_bytes("p1_morning_recital.txt")
    good_b2 = fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")
    # Order so alice is bidder_a (check which address sorts first!)
    a_first, b_second = (direct_alice, direct_bob) if addr(direct_alice) < addr(direct_bob) else (direct_bob, direct_alice)
    r1 = commit_and_prepare(c, direct_vm, a_first, 60, 60, u1, sha256_bytes(good_b1), f"salt-{case_name}-000001")
    r2 = commit_and_prepare(c, direct_vm, b_second, 50, 50, u2, sha256_bytes(good_b2), f"salt-{case_name}-000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)

    # Even if LLM would say COMPATIBLE, bad evidence must NEVER call LLM and MUST fail closed as UNCLEAR!
    mock_pair(direct_vm, u1, body_a, u2, good_b2, verdict="COMPATIBLE", status_a=status_a, status_b=200)
    res = c.adjudicate_pair(addr(a_first), addr(b_second))
    assert res["verdict"] == "UNCLEAR"
    assert res["reason_code"] == "SOURCE_INVALID"
    assert res["conflict_edge"] is True
    assert res["source_a"]["available"] is False
    assert res["source_a"]["status"] == expected_status
    assert direct_vm.run_validator() is True

    # Settlement MUST treat the failed-evidence pair as conflicting (only highest single bidder wins, paying 50 VCG)
    s = c.settle()
    assert s["winners"] == [addr(a_first)]
    assert s["vcg_prices"] == {addr(a_first): 50}
    assert_conserved(c)


def test_malformed_llm_output_rejected_and_does_not_mutate_state(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 60, 60, u1, sha256_bytes(b1), "salt-badllm-00000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 50, 50, u2, sha256_bytes(b2), "salt-badllm-00000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)

    for bad in (
        json.dumps(json.dumps({"verdict": "MAYBE"})),
        json.dumps(json.dumps({"verdict": "COMPATIBLE", "extra": 1})),
        json.dumps("not-json"),
    ):
        mock_pair(direct_vm, u1, b1, u2, b2, raw_llm=bad)
        with assert_reverts_unchanged(direct_vm, c, "LLM_ERROR"):
            c.adjudicate_pair(addr(direct_alice), addr(direct_bob))


def test_prompt_excludes_bid_amounts_and_deposits(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")
    # Distinct unique bid/deposit integers that do not appear in fixture text
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 777123, 888456, u1, sha256_bytes(b1), "salt-blind-000000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 666789, 999321, u2, sha256_bytes(b2), "salt-blind-000000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)

    # Mock LLM only if prompt does NOT contain any bid/deposit numbers (negative lookahead)
    direct_vm.clear_mocks()
    direct_vm.mock_web(u1.replace(".", r"\."), {"status": 200, "body": b1})
    direct_vm.mock_web(u2.replace(".", r"\."), {"status": 200, "body": b2})
    direct_vm.mock_llm(
        r"^(?!.*(777123|888456|666789|999321)).*SEMANTIC CONFLICT VCG PAIR AUDIT",
        json.dumps(json.dumps({"verdict": "COMPATIBLE"})),
    )
    res = c.adjudicate_pair(addr(direct_alice), addr(direct_bob))
    assert res["verdict"] == "COMPATIBLE"
    assert direct_vm.run_validator() is True


def test_commit_reveal_guards_unrevealed_refund_and_expiry(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob, direct_charlie
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")

    # Bad URLs rejected
    for bad_url in ("http://example.com/a.txt", "https://localhost/a.txt", "https://127.0.0.1/a.txt", "https://example.com/a b.txt"):
        with direct_vm.prank(direct_alice), direct_vm.expect_revert("EXPECTED"):
            c.get_commitment_hash(10, bad_url, sha256_bytes(b1), "salt-badurl-00000001")

    r1 = commit_and_prepare(c, direct_vm, direct_alice, 60, 60, u1, sha256_bytes(b1), "salt-guard-000000001")
    # Duplicate commit rejected
    with direct_vm.prank(direct_alice), assert_reverts_unchanged(direct_vm, c, "commit only once"):
        c.commit_bid(r1[-1], 60)

    # Bob commits with deposit 40 while planning to reveal bid 50 -> must fail at reveal
    r2_underfunded = commit_and_prepare(c, direct_vm, direct_bob, 50, 40, u2, sha256_bytes(b2), "salt-guard-000000002")
    # Charlie commits and never reveals
    commit_and_prepare(c, direct_vm, direct_charlie, 30, 30, u2, sha256_bytes(b2), "salt-guard-000000003")

    # Premature reveal before commit deadline rejected
    with direct_vm.prank(direct_alice), assert_reverts_unchanged(direct_vm, c, "not opened"):
        c.reveal_bid(60, u1, sha256_bytes(b1), "salt-guard-000000001")

    direct_vm.warp(T_REVEAL)
    # Forged reveal (wrong bid) rejected
    with direct_vm.prank(direct_alice), assert_reverts_unchanged(direct_vm, c, "does not match"):
        c.reveal_bid(61, u1, sha256_bytes(b1), "salt-guard-000000001")
    # Another sender stealing alice's preimage rejected
    with direct_vm.prank(direct_charlie), assert_reverts_unchanged(direct_vm, c, "does not match"):
        c.reveal_bid(60, u1, sha256_bytes(b1), "salt-guard-000000001")
    # Reveal exceeding escrowed deposit rejected
    with direct_vm.prank(direct_bob), assert_reverts_unchanged(direct_vm, c, "exceeds escrowed deposit"):
        c.reveal_bid(50, u2, sha256_bytes(b2), "salt-guard-000000002")

    # Valid reveal by Alice only -> 1 revealed bidder settles with 0 LLM calls, VCG price 0, everyone refunded
    reveal(c, direct_vm, r1)
    direct_vm.warp(T_ADJ)
    # Premature withdraw before terminal rejected
    with direct_vm.prank(direct_alice), assert_reverts_unchanged(direct_vm, c, "must be terminal"):
        c.withdraw()
    # Premature expire before deadline rejected
    with assert_reverts_unchanged(direct_vm, c, "not passed"):
        c.expire()

    s = c.settle()
    assert s["winners"] == [addr(direct_alice)]
    assert s["vcg_prices"] == {addr(direct_alice): 0}
    assert s["refunds"] == {addr(direct_alice): 60, addr(direct_bob): 40, addr(direct_charlie): 30}
    for b, exp in ((direct_alice, 60), (direct_bob, 40), (direct_charlie, 30)):
        with direct_vm.prank(b):
            assert c.withdraw() == exp
    assert assert_conserved(c)["held_for_refund_units"] == 0


def test_expiry_after_adjudication_deadline_refunds_all_deposits(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p2_afternoon_workshop.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p2_afternoon_workshop.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 60, 60, u1, sha256_bytes(b1), "salt-exp-00000000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 50, 50, u2, sha256_bytes(b2), "salt-exp-00000000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_AFTER_DL)

    # Settle rejected after adjudication deadline
    with assert_reverts_unchanged(direct_vm, c, "deadline has passed"):
        c.settle()

    # Permissionless expire refunds all
    outsider = bytes.fromhex("aa" * 20)
    with direct_vm.prank(outsider):
        exp = c.expire()
    assert exp["outcome"] == "EXPIRED"
    assert exp["vcg_revenue_units"] == 0
    assert exp["refunds"] == {addr(direct_alice): 60, addr(direct_bob): 50}
    for b, amt in ((direct_alice, 60), (direct_bob, 50)):
        with direct_vm.prank(b):
            assert c.withdraw() == amt
    assert assert_conserved(c)["held_for_refund_units"] == 0


def test_max_bidders_enforced(direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob, direct_charlie):
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    bidders = make_bidders(direct_alice, direct_bob, direct_charlie)
    b1 = fixture_bytes("p1_morning_recital.txt")
    u1 = url_for("p1_morning_recital.txt")
    for idx in range(5):
        commit_and_prepare(c, direct_vm, bidders[idx], 10, 10, u1, sha256_bytes(b1), f"salt-cap-0000000000{idx}")
    with direct_vm.prank(bidders[5]), assert_reverts_unchanged(direct_vm, c, "bidder cap"):
        h = c.get_commitment_hash(10, u1, sha256_bytes(b1), "salt-cap-00000000005")
        c.commit_bid(h, 10)


def test_deterministic_tie_break(
    direct_vm, direct_deploy, direct_owner, direct_alice, direct_bob
):
    # Equal conflicting bids -> lexicographically lowest address wins and pays full VCG externality
    c = deploy_auction(direct_vm, direct_deploy, direct_owner)
    b1, b2 = fixture_bytes("p1_morning_recital.txt"), fixture_bytes("p3_fullday_rigging.txt")
    u1, u2 = url_for("p1_morning_recital.txt"), url_for("p3_fullday_rigging.txt")
    r1 = commit_and_prepare(c, direct_vm, direct_alice, 75, 75, u1, sha256_bytes(b1), "salt-tie-00000000001")
    r2 = commit_and_prepare(c, direct_vm, direct_bob, 75, 75, u2, sha256_bytes(b2), "salt-tie-00000000002")
    direct_vm.warp(T_REVEAL)
    reveal(c, direct_vm, r1)
    reveal(c, direct_vm, r2)
    direct_vm.warp(T_ADJ)
    mock_pair(direct_vm, u1, b1, u2, b2, verdict="MUTUALLY_EXCLUSIVE")
    c.adjudicate_pair(addr(direct_alice), addr(direct_bob))
    assert direct_vm.run_validator() is True
    s = c.settle()
    expected_winner = min(addr(direct_alice), addr(direct_bob))
    expected_loser = max(addr(direct_alice), addr(direct_bob))
    assert s["winners"] == [expected_winner]
    assert s["vcg_prices"] == {expected_winner: 75}
    assert s["refunds"] == {expected_winner: 0, expected_loser: 75}
    assert_conserved(c)


def test_zero_reveals_settlement(
    direct_vm, direct_deploy, direct_owner, direct_alice
):
    # Zero revealed bidders settles cleanly with full refunds and 0 revenue
    c = deploy_auction(direct_vm, direct_deploy, direct_owner, auction_id="hall-zero-reveal")
    b1 = fixture_bytes("p1_morning_recital.txt")
    u1 = url_for("p1_morning_recital.txt")
    commit_and_prepare(c, direct_vm, direct_alice, 40, 40, u1, sha256_bytes(b1), "salt-zero-0000000001")
    direct_vm.warp(T_ADJ)
    s = c.settle()
    assert s["winners"] == []
    assert s["vcg_revenue_units"] == 0
    assert s["refunds"] == {addr(direct_alice): 40}
    with direct_vm.prank(direct_alice):
        assert c.withdraw() == 40
    assert assert_conserved(c)["held_for_refund_units"] == 0

