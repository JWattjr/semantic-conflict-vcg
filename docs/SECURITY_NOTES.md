# Security & Consensus Notes — SemanticConflictVCG (v2)

## Two-Stage Consensus Binding (Zero Uncompared Stored Fields)

- Neither `adjudicate_bidder` nor `adjudicate_pair` references `self` inside `leader_fn` or `validator_fn`; all inputs are snapshotted into plain local dicts before `gl.vm.run_nondet_unsafe`.
- In both stages, `validator_fn` independently re-fetches every URL, runs `_fetch_exact`, runs `gl.nondet.exec_prompt`, validates both leader and validator outputs through `_valid_bidder_result` / `_valid_pair_result`, and requires exact byte-for-byte canonical JSON equality (`_canonical(leader) == _canonical(mine)`).
- Every persisted field (`snapshot_digest`, IDs, enum verdict, `reason_code`, derived boolean flag, and complete `source` metadata including `raw_bytes` and `fetched_sha256`) is strictly compared. No free-form LLM rationale is stored.
- Strict allowlists: `eligibility` ∈ `{"ELIGIBLE", "INELIGIBLE", "UNCLEAR"}`; `verdict` ∈ `{"COMPATIBLE", "MUTUALLY_EXCLUSIVE", "UNCLEAR"}`. Extra keys, invented labels, or oversized outputs raise `[LLM_ERROR]` without mutating state.

## Source Verification Timing & Fail-Closed Post-Eligibility Protection

- **Stage 1 (`adjudicate_bidder`)** fetches `spec_url` and checks HTTP 200, `1..4000` raw bytes, valid non-empty UTF-8, and `sha256(body) == expected_sha256`. Any failure deterministically forces `eligibility = "INELIGIBLE"`, `reason_code = "SOURCE_INVALID"`, `eligible = False`—excluding the bid from MWIS and every VCG counterfactual (even as a lone reveal or highest bid).
- **Stage 2 (`adjudicate_pair`)** pins each eligible bidder's `url`, `fetched_sha256`, and `raw_bytes` verified in Stage 1, re-fetches both URLs, and verifies the live response reproduces those exact bytes and digest. If a source becomes unavailable or mutates after eligibility finalized, `adjudicate_pair` deterministically fails closed as `verdict = "UNCLEAR"`, `reason_code = "SOURCE_INVALID"`, `conflict_edge = True` without invoking the LLM—a later fetch failure can never authorize co-winning.

## Economic & Protocol Abuse Mitigations

- **Bid-blind judging**: `bid_units` and `deposit_units` are excluded from both snapshots and both prompts, preventing stake-biased eligibility or conflict verdicts.
- **No lone-reveal bypass**: `settle()` requires finalized `adjudicate_bidder` for every revealed bidder, even when only one bidder revealed.
- **Counterfactual isolation**: MWIS and all VCG counterfactuals $W^*(E \setminus \{w\})$ run strictly over `eligible_bidders` (`E`), so ineligible high bids cannot win or inflate honest winners' prices.
- **Anti-griefing sealed commits & replay protection**: Commitments bind `(auction_id, contract_address, bidder, bid_units, spec_url, expected_sha256, salt)`. Duplicate commits, duplicate bidder/pair adjudications (including reversed `(B, A)`), pairs with ineligible bidders, post-terminal writes, and repeat `withdraw()` calls all revert.
- **Prompt injection**: Proposal text is wrapped as serialized JSON untrusted data with explicit instructions to ignore embedded directives; prompt injection remains a residual model-layer risk.
