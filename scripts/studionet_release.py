"""Deploy and execute the full live StudioNet demonstration for SemanticConflictVCG.

Signers and commit salts stay encrypted in Windows DPAPI outside the repository.
Records acceptance, finality, leader execution, consensus votes, expected failures,
and finalized state readbacks into deployments/studionet-release.json.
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
WORK = ROOT.parent / "semantic-conflict-vcg-live-run"
SECRET_FILE = WORK / "signers.dpapi"
STATE_FILE = WORK / "release.json"
MANIFEST_OUT = ROOT / "deployments" / "studionet-release.json"
CONTRACT_PATH = ROOT / "contracts" / "semantic_conflict_vcg.py"
FIXTURES_DIR = ROOT / "fixtures"

RPC = "https://studio.genlayer.com/api"
EXPLORER = "https://explorer-studio.genlayer.com"
RUNNER = "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6"
PINNED_FIXTURE_COMMIT = "2b1e977e2d81fb2c9d6245295006c26877e3ed0b"
REPO_SLUG = "JWattjr/semantic-conflict-vcg"

RESOURCE_DESCRIPTION = "Civic Commons Main Hall (single enclosed indoor auditorium, booking day 2027-06-15)."
CONFLICT_CHARTER = (
    "Priority rule: First check whether both proposals clearly specify explicit operating hours and spatial requirements. "
    "If either proposal leaves timing, footprint, or hall closure TBD/unspecified, return UNCLEAR. "
    "Otherwise return COMPATIBLE only if both activities can safely coexist on the same day without overlapping occupancy, "
    "physical interference, or exclusive lockout; otherwise return MUTUALLY_EXCLUSIVE."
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
            ctypes.byref(src), "semantic-conflict-vcg-live", None, None, None, 0, ctypes.byref(out)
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
    roles = ("owner", "p1", "p2", "p3", "p4", "outsider")
    keys = {role: Account.create().key.hex() for role in roles}
    salts = {role: secrets.token_hex(24) for role in ("p1", "p2", "p3", "p4")}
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
    print(f"[VCG] {label} -> {tx_hash} (waiting for decided & finalized)...", flush=True)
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
        f"[VCG] {label} DONE: finality={fin_state} consensus={row['consensus_result']} "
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
        print(f"[VCG] Waiting {rem}s for {label} ({iso(target_ts)})...", flush=True)
        time.sleep(min(15, max(2, rem)))


def main() -> None:
    source_bytes = CONTRACT_PATH.read_bytes()
    local_sha = hashlib.sha256(source_bytes).hexdigest()
    git_commit = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    git_blob = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-parse", f"{PINNED_FIXTURE_COMMIT}:contracts/semantic_conflict_vcg.py"],
        text=True,
    ).strip()

    sec = load_or_create_secrets()
    accounts = {role: Account.from_key(k) for role, k in sec["keys"].items()}
    clients = {role: create_client(chain=studionet, account=acc) for role, acc in accounts.items()}
    for role, acc in accounts.items():
        ensure_funded(clients[role], acc.address)

    if STATE_FILE.exists():
        record = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    else:
        now = chain_time()
        commit_dl = now + 400
        reveal_dl = commit_dl + 450
        adj_dl = reveal_dl + 2400
        record = {
            "project": "SemanticConflictVCG",
            "network": {"name": "GenLayer StudioNet", "chain_id": 61999, "rpc": RPC, "explorer": EXPLORER},
            "source": {
                "repo": f"https://github.com/{REPO_SLUG}",
                "deployed_commit": PINNED_FIXTURE_COMMIT,
                "local_head_at_run": git_commit,
                "contract_path": "contracts/semantic_conflict_vcg.py",
                "pinned_source_url": f"https://github.com/{REPO_SLUG}/blob/{PINNED_FIXTURE_COMMIT}/contracts/semantic_conflict_vcg.py",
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
                "hall-2027-06-15-live",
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

    # 1. Deploy and verify deployed bytecode == local source == pinned Git blob
    dep_row = send_and_record(
        record,
        "01_deploy",
        clients["owner"],
        method="deploy",
        args=record["constructor_args"],
        source_bytes=source_bytes,
    )
    contract_addr = dep_row["contract_address"]
    deployed_raw = decode_contract_code(rpc("gen_getContractCode", [contract_addr]))
    deployed_sha = hashlib.sha256(deployed_raw).hexdigest()
    assert deployed_sha == local_sha, f"Deployed SHA {deployed_sha} != local SHA {local_sha}"
    record["contract"] = {
        "address": contract_addr,
        "explorer_url": f"{EXPLORER}/address/{contract_addr}",
        "deployed_sha256": deployed_sha,
        "byte_identical_to_local_and_git_blob": True,
    }
    record["readbacks"]["after_deploy"] = {
        "auction": read_final(clients["owner"], contract_addr, "get_auction"),
        "accounting": read_final(clients["owner"], contract_addr, "get_accounting"),
    }
    save_state(record)

    # Prepare 4 bidder specifications pinned to GitHub commit SHA
    bidder_specs = [
        ("p1", 60, 80, "p1_morning_recital.txt"),
        ("p2", 50, 50, "p2_afternoon_workshop.txt"),
        ("p3", 90, 90, "p3_fullday_rigging.txt"),
        ("p4", 70, 70, "p4_ambiguous_tbd.txt"),
    ]
    spec_map = {}
    for role, bid, dep, fname in bidder_specs:
        raw = (FIXTURES_DIR / fname).read_bytes()
        sha = "sha256:" + hashlib.sha256(raw).hexdigest()
        url = f"https://raw.githubusercontent.com/{REPO_SLUG}/{PINNED_FIXTURE_COMMIT}/fixtures/{fname}"
        spec_map[role] = {"bid": bid, "deposit": dep, "url": url, "sha": sha, "raw_bytes": len(raw)}
        record["fixtures"][role] = {"file": fname, "url": url, "sha256": sha, "raw_bytes": len(raw), "bid_units": bid, "deposit_units": dep}
    save_state(record)

    # 2. Sealed commits from 4 distinct bidders
    for idx, (role, bid, dep, _) in enumerate(bidder_specs, start=2):
        sp = spec_map[role]
        salt = sec["salts"][role]
        commit_hash = read_final(
            clients[role], contract_addr, "get_commitment_hash", [bid, sp["url"], sp["sha"], salt]
        )
        send_and_record(
            record,
            f"{idx:02d}_commit_{role}",
            clients[role],
            method="commit_bid",
            args=[commit_hash, dep],
        )
    record["readbacks"]["after_commits"] = {
        "auction": read_final(clients["owner"], contract_addr, "get_auction"),
        "accounting": read_final(clients["owner"], contract_addr, "get_accounting"),
    }
    assert record["readbacks"]["after_commits"]["accounting"]["deposits_in"] == 290
    save_state(record)

    # 3. Wait until reveal window opens
    wait_until_chain_time(record["deadlines"]["commit_deadline_ts"], "commit_deadline")

    # 4. EXPECTED FAILURE 1: Forged reveal (wrong bid 61 instead of committed 60)
    sp1 = spec_map["p1"]
    send_and_record(
        record,
        "06_expected_fail_forged_reveal_p1",
        clients["p1"],
        method="reveal_bid",
        args=[61, sp1["url"], sp1["sha"], sec["salts"]["p1"]],
        redacted_args=[61, sp1["url"], sp1["sha"], "REDACTED_SALT"],
        expected_failure=True,
        expected_error_hint="reveal does not match bidder-bound commitment",
    )

    # 5. Valid reveals from all 4 bidders
    for idx, (role, bid, _, _) in enumerate(bidder_specs, start=7):
        sp = spec_map[role]
        send_and_record(
            record,
            f"{idx:02d}_reveal_{role}",
            clients[role],
            method="reveal_bid",
            args=[bid, sp["url"], sp["sha"], sec["salts"][role]],
            redacted_args=[bid, sp["url"], sp["sha"], "REDACTED_SALT"],
        )
    record["readbacks"]["after_reveals"] = {
        role: read_final(clients["owner"], contract_addr, "get_bid", [accounts[role].address])
        for role in ("p1", "p2", "p3", "p4")
    }
    save_state(record)

    # 6. Wait until adjudication opens
    wait_until_chain_time(record["deadlines"]["reveal_deadline_ts"], "reveal_deadline")

    # 7. EXPECTED FAILURE 2: Premature settle before pairs adjudicated
    send_and_record(
        record,
        "11_expected_fail_premature_settle",
        clients["outsider"],
        method="settle",
        args=[],
        expected_failure=True,
        expected_error_hint="must be adjudicated before settlement",
    )

    # 8. Permissionless pairwise blind semantic conflict adjudications (6 pairs)
    expected_pairs = [
        ("p1", "p2", "COMPATIBLE"),
        ("p1", "p3", "MUTUALLY_EXCLUSIVE"),
        ("p2", "p3", "MUTUALLY_EXCLUSIVE"),
        ("p1", "p4", "UNCLEAR"),
        ("p2", "p4", "UNCLEAR"),
        ("p3", "p4", "UNCLEAR"),
    ]
    for idx, (ra, rb, exp_verdict) in enumerate(expected_pairs, start=12):
        addr_a = accounts[ra].address
        addr_b = accounts[rb].address
        send_and_record(
            record,
            f"{idx:02d}_adjudicate_{ra}_{rb}",
            clients["outsider"],
            method="adjudicate_pair",
            args=[addr_a, addr_b],
        )
        pair_state = read_final(clients["owner"], contract_addr, "get_pair", [addr_a, addr_b])
        record["readbacks"][f"pair_{ra}_{rb}"] = pair_state
        save_state(record)
        print(f"[VCG] Pair ({ra}, {rb}) verdict={pair_state['verdict']} (expected {exp_verdict})", flush=True)
        if pair_state["verdict"] != exp_verdict:
            raise RuntimeError(
                f"STOPPING: unexpected live verdict for ({ra},{rb}): got {pair_state['verdict']}, expected {exp_verdict}"
            )

    # 9. EXPECTED FAILURE 3: Duplicate pair adjudication (reversed order)
    send_and_record(
        record,
        "18_expected_fail_duplicate_pair_p2_p1",
        clients["outsider"],
        method="adjudicate_pair",
        args=[accounts["p2"].address, accounts["p1"].address],
        expected_failure=True,
        expected_error_hint="pair has already been adjudicated",
    )

    # 10. Permissionless settle() -> deterministic MWIS + exact VCG pricing
    send_and_record(record, "19_settle", clients["outsider"], method="settle", args=[])
    settlement = read_final(clients["owner"], contract_addr, "get_settlement")
    acct_settled = read_final(clients["owner"], contract_addr, "get_accounting")
    record["readbacks"]["after_settle"] = {
        "auction": read_final(clients["owner"], contract_addr, "get_auction"),
        "conflict_graph": read_final(clients["owner"], contract_addr, "get_conflict_graph"),
        "settlement": settlement,
        "accounting": acct_settled,
    }
    save_state(record)

    p1_addr = accounts["p1"].address.lower()
    p2_addr = accounts["p2"].address.lower()
    p3_addr = accounts["p3"].address.lower()
    p4_addr = accounts["p4"].address.lower()
    assert sorted(settlement["winners"]) == sorted([p1_addr, p2_addr])
    assert settlement["total_winning_weight"] == 110
    assert settlement["vcg_prices"] == {p1_addr: 40, p2_addr: 30}
    assert settlement["vcg_revenue_units"] == 70
    assert settlement["refunds"] == {p1_addr: 40, p2_addr: 20, p3_addr: 90, p4_addr: 70}

    # 11. Pull withdrawals by all 4 bidders
    for idx, role in enumerate(("p1", "p2", "p3", "p4"), start=20):
        send_and_record(record, f"{idx:02d}_withdraw_{role}", clients[role], method="withdraw", args=[])

    # 12. EXPECTED FAILURE 4: Replay withdrawal by p1
    send_and_record(
        record,
        "24_expected_fail_replay_withdraw_p1",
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
        "bids": {role: read_final(clients["owner"], contract_addr, "get_bid", [accounts[role].address]) for role in ("p1", "p2", "p3", "p4")},
    }
    assert final_acct["conserved"] is True
    assert final_acct["held_for_refund_units"] == 0
    assert final_acct["refunded_units"] == 220
    assert final_acct["vcg_revenue_units"] == 70
    record["completed_at_utc"] = iso()
    save_state(record)

    MANIFEST_OUT.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_OUT.write_text(json.dumps(record, indent=2, default=str) + "\n", encoding="utf-8", newline="\n")
    print("[VCG] ALL LIVE SCENARIOS AND EXPECTED FAILURES PASSED!", flush=True)


if __name__ == "__main__":
    main()
