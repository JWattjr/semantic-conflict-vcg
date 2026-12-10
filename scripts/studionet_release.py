"""Deploy and execute the v2 live StudioNet demonstration for SemanticConflictVCG.

Covers 5 sealed bidders (P1=60, P2=50, P3=90, P4=120 invalid evidence, P5=35 eligible with
pairwise UNCLEAR against P1/P2), bidder-level eligibility, blind pairwise graph, exact MWIS
weight 110 and VCG prices 40/30, P4 exclusion from MWIS & counterfactuals, pull withdrawals,
and finalized expected failures.

Signers and commit salts stay encrypted in Windows DPAPI outside the repository.
"""

from __future__ import annotations

import base64
import ctypes
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import time

from eth_account import Account
from genlayer_py import create_client
from genlayer_py.chains import studionet
from genlayer_py.types import TransactionHashVariant
import requests


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT.parent / "semantic-conflict-vcg-live-run" / "v2"
SECRET_FILE = WORK / "signers.dpapi"
STATE_FILE = WORK / "release.json"
MANIFEST_OUT = ROOT / "deployments" / "studionet-release.json"
CONTRACT_PATH = ROOT / "contracts" / "semantic_conflict_vcg.py"
FIXTURES_DIR = ROOT / "fixtures"

RPC = "https://studio.genlayer.com/api"
EXPLORER = "https://explorer-studio.genlayer.com"
RUNNER = "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6"
PINNED_SOURCE_COMMIT = "4eaeb1f4a8ff69d2ec90eac9e344d9e6dc7dad78"
REPO_SLUG = "JWattjr/semantic-conflict-vcg"

RESOURCE_DESCRIPTION = "Civic Commons Main Hall (single enclosed indoor auditorium, booking day 2027-06-15)."
CONFLICT_CHARTER = (
    "Rule 1 (Standalone Eligibility): A single proposal is ELIGIBLE if it states explicit numeric UTC start and end hours, "
    "a clear spatial footprint, and a complete standalone activity description (not TBD/unspecified); otherwise return INELIGIBLE (or UNCLEAR). "
    "Rule 2 (Pairwise Coexistence): Return MUTUALLY_EXCLUSIVE if stated hours overlap or one imposes an exclusive lockout during the other's hours. "
    "Return UNCLEAR if stated hours are disjoint yet one text states cross-event interference depends on an unstated external facility parameter (e.g., HVAC rate). "
    "Return COMPATIBLE only when schedules are disjoint and neither text indicates unverified cross-event interference."
)

SESSION = requests.Session()
SESSION.trust_env = False


def iso(ts: int | None = None) -> str:
    if ts is not None:
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return datetime.now(timezone.utc).isoformat()


class DataBlob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(payload: bytes, decrypt: bool = False) -> bytes:
    buf = ctypes.create_string_buffer(payload)
    src = DataBlob(len(payload), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    out = DataBlob()
    if decrypt:
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)
        )
    else:
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(src), "semantic-conflict-vcg-v2-live", None, None, None, 0, ctypes.byref(out)
        )
    if not ok:
        raise RuntimeError("Windows DPAPI operation failed")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


def load_or_create_secrets() -> dict:
    WORK.mkdir(parents=True, exist_ok=True)
    if SECRET_FILE.exists():
        return json.loads(dpapi(SECRET_FILE.read_bytes(), decrypt=True))
    roles = ("owner", "p1", "p2", "p3", "p4", "p5", "outsider")
    keys = {role: Account.create().key.hex() for role in roles}
    salts = {role: secrets.token_hex(24) for role in ("p1", "p2", "p3", "p4", "p5")}
    data = {"keys": keys, "salts": salts}
    SECRET_FILE.write_bytes(dpapi(json.dumps(data).encode("utf-8"), decrypt=False))
    return data


def rpc(method: str, params: list):
    resp = SESSION.post(RPC, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=(10, 45))
    resp.raise_for_status()
    payload = resp.json()
    if "error" in payload:
        raise RuntimeError(f"RPC {method} error: {payload['error']}")
    return payload["result"]


def chain_time() -> int:
    return int(rpc("eth_getBlockByNumber", ["latest", False])["timestamp"], 16)


def ensure_funded(client, address: str, min_wei: int = 5 * 10**17) -> None:
    bal = int(rpc("eth_getBalance", [address, "latest"]), 16)
    if bal < min_wei:
        client.fund_account(address, 2 * 10**18)
        time.sleep(2)


def get_fees(client) -> dict:
    est = client.estimate_transaction_fees()
    return {"distribution": est["distribution"], "feeValue": est["feeValue"]}


def summarize_votes(consensus_data: dict) -> dict:
    votes = (consensus_data or {}).get("votes") or {}
    counts: dict[str, int] = {}
    for val in votes.values():
        key = str(val).upper()
        counts[key] = counts.get(key, 0) + 1
    return counts


def decode_contract_code(raw_result) -> bytes:
    if isinstance(raw_result, str):
        if raw_result.startswith("0x"):
            return bytes.fromhex(raw_result[2:])
        try:
            decoded = base64.b64decode(raw_result, validate=True)
            if b"py-genlayer:" in decoded:
                return decoded
        except Exception:
            pass
        return raw_result.encode("utf-8")
    raise RuntimeError(f"Unexpected gen_getContractCode type: {type(raw_result)}")


def save_state(record: dict) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=2, default=str) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(STATE_FILE)


def read_final(client, address: str, method: str, args: list | None = None):
    last = None
    for attempt in range(8):
        try:
            val = client.read_contract(
                address=address,
                function_name=method,
                args=args or [],
                transaction_hash_variant=TransactionHashVariant.LATEST_FINAL,
            )
            if isinstance(val, str):
                try:
                    return json.loads(val)
                except Exception:
                    return val
            return val
        except Exception as exc:
            last = exc
            time.sleep(min(15, 2 + attempt * 2))
    raise RuntimeError(f"read_final failed for {method}: {last}")


def send_and_record(
    record: dict,
    label: str,
    client,
    *,
    method: str,
    args: list,
    source_bytes: bytes | None = None,
    expected_failure: bool = False,
    expected_error_hint: str = "",
    redacted_args: list | None = None,
) -> dict:
    existing = next((row for row in record["transactions"] if row["operation"] == label), None)
    if existing and existing.get("finality_status") == "FINALIZED":
        return existing

    if existing is None:
        row = {
            "operation": label,
            "method": method,
            "args": redacted_args if redacted_args is not None else args,
            "actor": client.local_account.address,
            "expected_failure": expected_failure,
            "expected_error_hint": expected_error_hint,
            "started_at_utc": iso(),
        }
        record["transactions"].append(row)
        save_state(record)
        fees = get_fees(client)
        if method == "deploy":
            assert source_bytes is not None
            tx_hash = str(client.deploy_contract(code=source_bytes, args=args, leader_only=False, fees=fees))
        else:
            tx_hash = str(
                client.write_contract(
                    address=record["contract"]["address"],
                    function_name=method,
                    args=args,
                    leader_only=False,
                    fees=fees,
                )
            )
        row["hash"] = tx_hash
        row["explorer_url"] = f"{EXPLORER}/tx/{tx_hash}"
        row["submitted_at_utc"] = iso()
        save_state(record)
    else:
        row = existing

    tx_hash = row["hash"]
    print(f"[VCG-v2] {label} -> {tx_hash} ...", flush=True)
    client.wait_for_transaction_receipt(
        transaction_hash=tx_hash, wait_until="decided", interval=4000, retries=180, full_transaction=True
    )
    decided_tx = client.get_transaction(transaction_hash=tx_hash)
    decided_lc = decided_tx.get("lifecycle") or {}
    row["acceptance_status"] = str(decided_lc.get("outcome") or decided_lc.get("state") or "ACCEPTED").upper()
    row["accepted_at_utc"] = iso()
    save_state(record)

    client.wait_for_transaction_receipt(
        transaction_hash=tx_hash, wait_until="finalized", interval=4000, retries=240, full_transaction=True
    )
    details = client.get_transaction(transaction_hash=tx_hash)
    lc = details.get("lifecycle") or {}
    cd = details.get("consensus_data") or {}
    leaders = cd.get("leader_receipt") or []
    leader = leaders[0] if leaders else {}
    leader_exec = str(leader.get("execution_result") or "").upper()
    fin_state = str(lc.get("state") or "").upper()
    row.update(
        {
            "finality_status": fin_state,
            "lifecycle_outcome": str(lc.get("outcome") or "").upper(),
            "consensus_result": details.get("result_name"),
            "leader_execution": leader_exec,
            "votes": summarize_votes(cd),
            "rounds": details.get("num_of_rounds"),
            "finalized_at_utc": iso(),
        }
    )
    if leader.get("error"):
        row["leader_error"] = str(leader.get("error"))[:400]
    if method == "deploy":
        addr = (details.get("data") or {}).get("contract_address") or (
            details.get("tx_data_decoded") or {}
        ).get("contract_address")
        row["contract_address"] = addr

    (WORK / "receipts").mkdir(parents=True, exist_ok=True)
    (WORK / "receipts" / f"{label}.json").write_text(
        json.dumps(details, indent=2, default=str) + "\n", encoding="utf-8", newline="\n"
    )
    save_state(record)

    print(
        f"[VCG-v2] {label} DONE: finality={fin_state} consensus={row['consensus_result']} "
        f"leader={leader_exec} votes={row['votes']}",
        flush=True,
    )
    if fin_state != "FINALIZED":
        raise RuntimeError(f"{label}: did not reach FINALIZED ({fin_state})")
    if expected_failure:
        if leader_exec != "ERROR":
            raise RuntimeError(f"{label}: expected failure unexpectedly succeeded ({leader_exec})")
    else:
        if leader_exec != "SUCCESS":
            raise RuntimeError(f"{label}: unexpected leader failure ({leader_exec}): {row.get('leader_error')}")
    return row


def wait_until_chain_time(target_ts: int, label: str) -> None:
    while True:
        now = chain_time()
        if now > target_ts:
            return
        rem = target_ts - now + 2
        print(f"[VCG-v2] Waiting {rem}s for {label} ({iso(target_ts)})...", flush=True)
        time.sleep(min(15, max(2, rem)))


def main() -> None:
    # Step 1: Confirm StudioNet chain ID 61999
    chain_id_int = int(rpc("eth_chainId", []), 16)
    assert chain_id_int == 61999, f"Expected StudioNet 61999, got {chain_id_int}"

    source_bytes = CONTRACT_PATH.read_bytes()
    local_sha = hashlib.sha256(source_bytes).hexdigest()
    git_blob = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", f"{PINNED_SOURCE_COMMIT}:contracts/semantic_conflict_vcg.py"],
        text=True,
    ).strip()

    # Verify pinned GitHub raw source matches local byte-for-byte
    raw_gh_url = f"https://raw.githubusercontent.com/{REPO_SLUG}/{PINNED_SOURCE_COMMIT}/contracts/semantic_conflict_vcg.py"
    gh_resp = SESSION.get(raw_gh_url, timeout=20)
    gh_resp.raise_for_status()
    assert hashlib.sha256(gh_resp.content).hexdigest() == local_sha, "GitHub raw source != local source"

    sec = load_or_create_secrets()
    accounts = {role: Account.from_key(k) for role, k in sec["keys"].items()}
    clients = {role: create_client(chain=studionet, account=acc) for role, acc in accounts.items()}
    for role, acc in accounts.items():
        ensure_funded(clients[role], acc.address)

    if STATE_FILE.exists():
        record = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    else:
        now = chain_time()
        commit_dl = now + 480
        reveal_dl = commit_dl + 520
        adj_dl = reveal_dl + 3600
        record = {
            "project": "SemanticConflictVCG",
            "revision": "v2-bidder-eligibility",
            "historical_v1_manifest": "deployments/historical-v1-studionet-release.json",
            "network": {"name": "GenLayer StudioNet", "chain_id": chain_id_int, "rpc": RPC, "explorer": EXPLORER},
            "source": {
                "repo": f"https://github.com/{REPO_SLUG}",
                "deployed_commit": PINNED_SOURCE_COMMIT,
                "contract_path": "contracts/semantic_conflict_vcg.py",
                "pinned_source_url": f"https://github.com/{REPO_SLUG}/blob/{PINNED_SOURCE_COMMIT}/contracts/semantic_conflict_vcg.py",
                "pinned_raw_url": raw_gh_url,
                "git_blob_hash": git_blob,
                "local_sha256": local_sha,
                "local_bytes": len(source_bytes),
                "runner": RUNNER,
            },
            "toolchain": {
                "python": "3.14.2",
                "genlayer_py_live": "0.19.2",
                "genlayer_test_direct": "0.30.0rc2",
                "genvm_linter": "0.11.1rc2",
                "pytest": "9.1.1",
            },
            "actors": {role: acc.address.lower() for role, acc in accounts.items()},
            "deadlines": {
                "commit_deadline_ts": commit_dl,
                "commit_deadline_iso": iso(commit_dl),
                "reveal_deadline_ts": reveal_dl,
                "reveal_deadline_iso": iso(reveal_dl),
                "adjudication_deadline_ts": adj_dl,
                "adjudication_deadline_iso": iso(adj_dl),
            },
            "constructor_args": [
                "hall-2027-06-15-v2-live",
                RESOURCE_DESCRIPTION,
                CONFLICT_CHARTER,
                iso(commit_dl),
                iso(reveal_dl),
                iso(adj_dl),
            ],
            "contract": {},
            "fixtures": {},
            "transactions": [],
            "readbacks": {},
        }
        save_state(record)

    # 1. Deploy and verify byte identity across RPC, local, and GitHub raw
    dep_row = send_and_record(
        record, "01_deploy", clients["owner"], method="deploy", args=record["constructor_args"], source_bytes=source_bytes
    )
    contract_addr = dep_row["contract_address"]
    deployed_raw = decode_contract_code(rpc("gen_getContractCode", [contract_addr]))
    deployed_sha = hashlib.sha256(deployed_raw).hexdigest()
    assert deployed_sha == local_sha, f"Deployed SHA {deployed_sha} != local SHA {local_sha}"
    record["contract"] = {
        "address": contract_addr,
        "explorer_url": f"{EXPLORER}/address/{contract_addr}",
        "deployed_sha256": deployed_sha,
        "deployed_bytes": len(deployed_raw),
        "byte_identical_to_local_and_github_raw": True,
    }
    record["readbacks"]["after_deploy"] = {
        "auction": read_final(clients["owner"], contract_addr, "get_auction"),
        "accounting": read_final(clients["owner"], contract_addr, "get_accounting"),
    }
    save_state(record)

    # 5 bidders: P1=60 (dep 80), P2=50, P3=90, P4=120 (mismatched digest -> SOURCE_INVALID), P5=35 (eligible, UNCLEAR with P1/P2)
    bidder_specs = [
        ("p1", 60, 80, "p1_morning_recital.txt", False),
        ("p2", 50, 50, "p2_afternoon_workshop.txt", False),
        ("p3", 90, 90, "p3_fullday_rigging.txt", False),
        ("p4", 120, 120, "p4_ambiguous_tbd.txt", True),
        ("p5", 35, 35, "p5_midday_hvac_test.txt", False),
    ]
    spec_map = {}
    for role, bid, dep, fname, bad_digest in bidder_specs:
        raw = (FIXTURES_DIR / fname).read_bytes()
        real_sha = "sha256:" + hashlib.sha256(raw).hexdigest()
        declared_sha = "sha256:" + ("1" * 64) if bad_digest else real_sha
        url = f"https://raw.githubusercontent.com/{REPO_SLUG}/{PINNED_SOURCE_COMMIT}/fixtures/{fname}"
        spec_map[role] = {"bid": bid, "deposit": dep, "url": url, "sha": declared_sha, "actual_sha": real_sha, "raw_bytes": len(raw)}
        record["fixtures"][role] = {
            "file": fname,
            "url": url,
            "declared_sha256": declared_sha,
            "actual_sha256": real_sha,
            "intentional_digest_mismatch": bad_digest,
            "raw_bytes": len(raw),
            "bid_units": bid,
            "deposit_units": dep,
        }
    save_state(record)

    # 2. Sealed commits from all 5 bidders
    for idx, (role, bid, dep, _, _) in enumerate(bidder_specs, start=2):
        sp = spec_map[role]
        salt = sec["salts"][role]
        commit_hash = read_final(
            clients[role], contract_addr, "get_commitment_hash", [bid, sp["url"], sp["sha"], salt]
        )
        send_and_record(record, f"{idx:02d}_commit_{role}", clients[role], method="commit_bid", args=[commit_hash, dep])
    record["readbacks"]["after_commits"] = {
        "auction": read_final(clients["owner"], contract_addr, "get_auction"),
        "accounting": read_final(clients["owner"], contract_addr, "get_accounting"),
    }
    assert record["readbacks"]["after_commits"]["accounting"]["deposits_in"] == 375
    save_state(record)

    # 3. Wait past commit_deadline
    wait_until_chain_time(record["deadlines"]["commit_deadline_ts"], "commit_deadline")

    # 4. EXPECTED FAILURE: Forged reveal by P1 (wrong bid 61 vs 60)
    sp1 = spec_map["p1"]
    send_and_record(
        record,
        "07_expected_fail_forged_reveal_p1",
        clients["p1"],
        method="reveal_bid",
        args=[61, sp1["url"], sp1["sha"], sec["salts"]["p1"]],
        redacted_args=[61, sp1["url"], sp1["sha"], "REDACTED_SALT"],
        expected_failure=True,
        expected_error_hint="reveal does not match bidder-bound commitment",
    )

    # 5. Valid reveals from all 5 bidders
    for idx, (role, bid, _, _, _) in enumerate(bidder_specs, start=8):
        sp = spec_map[role]
        send_and_record(
            record,
            f"{idx:02d}_reveal_{role}",
            clients[role],
            method="reveal_bid",
            args=[bid, sp["url"], sp["sha"], sec["salts"][role]],
            redacted_args=[bid, sp["url"], sp["sha"], "REDACTED_SALT"],
        )
    save_state(record)

    # 6. Wait past reveal_deadline
    wait_until_chain_time(record["deadlines"]["reveal_deadline_ts"], "reveal_deadline")

    # 7. EXPECTED FAILURE: Premature settle before bidder eligibility
    send_and_record(
        record,
        "13_expected_fail_premature_settle",
        clients["outsider"],
        method="settle",
        args=[],
        expected_failure=True,
        expected_error_hint="must complete eligibility adjudication",
    )

    # 8. Permissionless bidder-level eligibility adjudication for all 5 revealed bidders
    expected_elig = [
        ("p1", True, "ELIGIBLE", "JUDGED"),
        ("p2", True, "ELIGIBLE", "JUDGED"),
        ("p3", True, "ELIGIBLE", "JUDGED"),
        ("p4", False, "INELIGIBLE", "SOURCE_INVALID"),
        ("p5", True, "ELIGIBLE", "JUDGED"),
    ]
    for idx, (role, exp_flag, exp_verdict, exp_reason) in enumerate(expected_elig, start=14):
        b_addr = accounts[role].address
        send_and_record(
            record, f"{idx:02d}_adjudicate_bidder_{role}", clients["outsider"], method="adjudicate_bidder", args=[b_addr]
        )
        st = read_final(clients["owner"], contract_addr, "get_bidder_assessment", [b_addr])
        record["readbacks"][f"bidder_{role}"] = st
        save_state(record)
        print(f"[VCG-v2] Bidder {role} eligible={st['eligible']} eligibility={st['eligibility']} reason={st['reason_code']}", flush=True)
        if st["eligible"] != exp_flag or st["eligibility"] != exp_verdict or st["reason_code"] != exp_reason:
            raise RuntimeError(f"STOPPING: unexpected live bidder eligibility for {role}: {st}")

    # 9. EXPECTED FAILURE: Pair adjudication involving ineligible P4 blocked
    send_and_record(
        record,
        "19_expected_fail_pair_with_ineligible_p4",
        clients["outsider"],
        method="adjudicate_pair",
        args=[accounts["p1"].address, accounts["p4"].address],
        expected_failure=True,
        expected_error_hint="independently eligible bidders",
    )

    # 10. Permissionless pairwise blind adjudications for all 6 eligible pairs ({P1, P2, P3, P5})
    expected_pairs = [
        ("p1", "p2", "COMPATIBLE"),
        ("p1", "p3", "MUTUALLY_EXCLUSIVE"),
        ("p2", "p3", "MUTUALLY_EXCLUSIVE"),
        ("p3", "p5", "MUTUALLY_EXCLUSIVE"),
        ("p1", "p5", "UNCLEAR"),
        ("p2", "p5", "UNCLEAR"),
    ]
    for idx, (ra, rb, exp_verdict) in enumerate(expected_pairs, start=20):
        aa, ab = accounts[ra].address, accounts[rb].address
        send_and_record(record, f"{idx:02d}_adjudicate_pair_{ra}_{rb}", clients["outsider"], method="adjudicate_pair", args=[aa, ab])
        pst = read_final(clients["owner"], contract_addr, "get_pair", [aa, ab])
        record["readbacks"][f"pair_{ra}_{rb}"] = pst
        save_state(record)
        print(f"[VCG-v2] Pair ({ra}, {rb}) verdict={pst['verdict']} (expected {exp_verdict})", flush=True)
        if pst["verdict"] != exp_verdict:
            raise RuntimeError(f"STOPPING: unexpected live pair verdict for ({ra},{rb}): {pst}")

    # 11. EXPECTED FAILURE: Reversed duplicate pair (P2, P1)
    send_and_record(
        record,
        "26_expected_fail_duplicate_pair_p2_p1",
        clients["outsider"],
        method="adjudicate_pair",
        args=[accounts["p2"].address, accounts["p1"].address],
        expected_failure=True,
        expected_error_hint="pair has already been adjudicated",
    )

    # 12. Permissionless settle()
    send_and_record(record, "27_settle", clients["outsider"], method="settle", args=[])
    settlement = read_final(clients["owner"], contract_addr, "get_settlement")
    record["readbacks"]["after_settle"] = {
        "auction": read_final(clients["owner"], contract_addr, "get_auction"),
        "conflict_graph": read_final(clients["owner"], contract_addr, "get_conflict_graph"),
        "settlement": settlement,
        "accounting": read_final(clients["owner"], contract_addr, "get_accounting"),
    }
    save_state(record)

    p1a, p2a, p3a, p4a, p5a = [accounts[r].address.lower() for r in ("p1", "p2", "p3", "p4", "p5")]
    assert sorted(settlement["eligible_bidders"]) == sorted([p1a, p2a, p3a, p5a])
    assert [row["bidder"] for row in settlement["ineligible_bidders"]] == [p4a]
    assert sorted(settlement["winners"]) == sorted([p1a, p2a])
    assert settlement["total_winning_weight"] == 110
    assert settlement["vcg_prices"] == {p1a: 40, p2a: 30}
    assert settlement["vcg_revenue_units"] == 70
    assert settlement["refunds"] == {p1a: 40, p2a: 20, p3a: 90, p4a: 120, p5a: 35}
    for w in (p1a, p2a):
        assert p4a not in settlement["counterfactuals"][w]["without_winner_subset"]
        assert settlement["counterfactuals"][w]["without_winner_weight"] == 90

    # 13. Pull withdrawals by all 5 bidders
    for idx, role in enumerate(("p1", "p2", "p3", "p4", "p5"), start=28):
        send_and_record(record, f"{idx:02d}_withdraw_{role}", clients[role], method="withdraw", args=[])

    # 14. EXPECTED FAILURE: Replay withdrawal by P1
    send_and_record(
        record,
        "33_expected_fail_replay_withdraw_p1",
        clients["p1"],
        method="withdraw",
        args=[],
        expected_failure=True,
        expected_error_hint="refund has already been withdrawn",
    )

    final_acct = read_final(clients["owner"], contract_addr, "get_accounting")
    record["readbacks"]["final"] = {
        "auction": read_final(clients["owner"], contract_addr, "get_auction"),
        "accounting": final_acct,
        "bids": {role: read_final(clients["owner"], contract_addr, "get_bid", [accounts[role].address]) for role in ("p1", "p2", "p3", "p4", "p5")},
    }
    assert final_acct["conserved"] is True
    assert final_acct["deposits_in"] == 375
    assert final_acct["vcg_revenue_units"] == 70
    assert final_acct["refunded_units"] == 305
    assert final_acct["held_for_refund_units"] == 0
    record["completed_at_utc"] = iso()
    save_state(record)

    MANIFEST_OUT.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_OUT.write_text(json.dumps(record, indent=2, default=str) + "\n", encoding="utf-8", newline="\n")
    print("[VCG-v2] ALL 33 LIVE TRANSACTIONS AND VERIFICATIONS PASSED!", flush=True)


if __name__ == "__main__":
    main()
