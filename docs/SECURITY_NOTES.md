# Security & Consensus Notes — SemanticConflictVCG

## Consensus Binding (Zero Uncompared Stored Fields)

- `leader_fn` and `validator_fn` capture only the plain local `snapshot` dictionary constructed before `gl.vm.run_nondet_unsafe`. Neither closure touches `self`.
- `validator_fn` independently re-fetches both URLs, independently runs `_fetch_exact` and `gl.nondet.exec_prompt`, validates both leader and validator payloads through `_valid_pair_result`, and requires exact byte-for-byte canonical JSON equality (`_canonical(leader) == _canonical(mine)`).
- Every stored field (`snapshot_digest`, `pair_key`, `bidder_a`, `bidder_b`, `verdict`, `reason_code`, `conflict_edge`, `source_a`, `source_b`) is compared. No free-form LLM rationale or uncompared citation is persisted.
- Allowlist enforcement: `verdict` is restricted to `{"COMPATIBLE", "MUTUALLY_EXCLUSIVE", "UNCLEAR"}`; extra keys, invented labels, or oversized responses raise `[LLM_ERROR]` without mutating state.

## Fail-Closed Evidence & Conflict Handling

- Raw HTTP responses are bounded to `1..4000` bytes with HTTP 200, strict UTF-8 decoding, non-empty stripped text, and exact SHA-256 verification against each bidder's committed `expected_sha256`.
- Non-200 status, empty/whitespace body, oversized body (`> 4000` bytes, no silent truncation), invalid UTF-8, or post-commit content tampering (`DIGEST_MISMATCH`) deterministically returns `verdict = "UNCLEAR"`, `reason_code = "SOURCE_INVALID"`, `conflict_edge = True` without invoking the LLM.
- In `settle()`, both `MUTUALLY_EXCLUSIVE` and `UNCLEAR` add a conflict edge to $G = (V, E)$, ensuring ambiguous or broken evidence can never co-win alongside another bidder and cannot DOS honest pairs from settling.

## Economic & Protocol Abuse Mitigations

- **Bid-blind judging**: Bid amounts and deposits are excluded from `snapshot` and the prompt, preventing stake-biased LLM conflict rulings.
- **Anti-griefing sealed commits**: Commitments bind `(auction_id, contract_address, bidder, bid_units, spec_url, expected_sha256, salt)`, blocking front-running, preimage theft by another address, and mid-commit conflict griefing.
- **No owner override**: Constructor freezes all rules and deadlines (`commit < reveal < adjudication`); owner cannot edit parameters, bypass pairs, or seize deposits.
- **Permissionless finality & replay protection**: Anyone may call `adjudicate_pair`, `settle`, and post-deadline `expire`. Duplicate pair calls (including reversed `(B, A)`), post-terminal writes, and repeat `withdraw()` calls revert cleanly.
- **Prompt injection defense**: Proposals are passed as serialized JSON untrusted data with explicit prompt instructions to ignore embedded directives and output a single allowlisted verdict key. Prompt injection remains a residual model-layer risk.
