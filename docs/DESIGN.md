# SemanticConflictVCG — Architecture & Design

## Mechanism

`SemanticConflictVCG` allocates shared, non-discrete access among `2..5` competing bidders whose proposals may conflict semantically rather than on explicit integer slot IDs.

1. **Sealed Commit (`commit_bid`)**: Before `commit_deadline_iso`, each distinct bidder deposits conserved synthetic units (`deposit_units >= bid_units`) and submits a sender-, contract-, and auction-bound SHA-256 commitment over `(bid_units, spec_url, expected_sha256, salt)`. Sealing proposals and bids prevents rivals from inspecting a submitted proposal and crafting a griefing conflict bid to inflate another bidder's VCG price.
2. **Reveal (`reveal_bid`)**: During `[commit_deadline_iso, reveal_deadline_iso]`, each bidder reveals `(bid_units, spec_url, expected_sha256, salt)`. Hash mismatch or `bid_units > deposit_units` reverts. Unrevealed commitments are excluded from optimization and receive full refunds at settlement.
3. **Blind Pairwise Conflict Adjudication (`adjudicate_pair`)**: After `reveal_deadline_iso` and through `adjudication_deadline_iso`, anyone may trigger consensus evaluation for any unadjudicated unordered pair `(bidder_a, bidder_b)` of revealed bidders.
   - All inputs are snapshotted into local variables before entering the nondeterministic closures; `self` is never referenced inside `leader_fn` or `validator_fn`.
   - **Bid-blindness invariant**: `bid_units` and `deposit_units` are omitted from the snapshot and prompt, so validators cannot be swayed by higher stakes when judging compatibility.
   - Leader and validators independently fetch both pinned HTTPS URLs (`1..4000` raw bytes, HTTP 200, strict UTF-8, non-empty, exact `expected_sha256` match). Any evidence failure deterministically fails closed as `verdict = "UNCLEAR"` (`reason_code = "SOURCE_INVALID"`).
   - Otherwise, validators classify the pair strictly into `{"COMPATIBLE", "MUTUALLY_EXCLUSIVE", "UNCLEAR"}`.
   - Validators independently re-fetch, re-evaluate, canonicalize the complete stored record (`snapshot_digest`, `pair_key`, `bidder_a`, `bidder_b`, `verdict`, `reason_code`, `conflict_edge`, `source_a`, `source_b`), and require **exact canonical equality** (`_canonical(leader) == _canonical(mine)`).
4. **Deterministic MWIS + VCG Settlement (`settle`)**: Once every revealed unordered pair is adjudicated, anyone calls `settle()`.
   - Deterministic Python constructs undirected conflict graph $G = (V, E)$ where an edge exists iff `verdict != "COMPATIBLE"` (**both `MUTUALLY_EXCLUSIVE` and `UNCLEAR` fail closed as conflict edges**).
   - Deterministic exhaustive search over all $2^{|V|} \le 32$ subsets finds the exact **Maximum-Weight Independent Set** $W^*(V)$ (breaking ties by lexicographically smallest sorted tuple of lowercase winner addresses).
   - For each winner $w \in S^*$, deterministic code solves the counterfactual subproblem $W^*(V \setminus \{w\})$ and charges exact VCG externality price:
     $$p_w = \max\bigl(0,\; W^*(V \setminus \{w\}) - (W^*(V) - b_w)\bigr)$$
     satisfying $0 \le p_w \le b_w$ by MWIS optimality.
   - Winners are entitled to refund `deposit_units - p_w`; losers and unrevealed bidders are entitled to `deposit_units`.
5. **Expiry (`expire`) & Pull Withdrawals (`withdraw`)**: If adjudication does not complete by `adjudication_deadline_iso`, anyone may call `expire()` for terminal full refunds. Each bidder withdraws their entitlement once via `withdraw()`.

## Accounting Invariant

All units are **synthetic bookkeeping units** (no GEN or token custody or transfer). After every write:

$$\text{deposits\_in} = \text{vcg\_revenue\_units} + \text{refunded\_units} + \text{held\_for\_refund\_units}$$

with every term non-negative and `get_accounting()["conserved"] == True`.

## Scope & Limits

- Synthetic ledger units only; no native GEN or ERC-20 transfer occurs.
- Pinned URLs verify content integrity against bidder-declared `expected_sha256` (`<= 4000` raw UTF-8 bytes), not off-chain legal enforceability or real-world fulfillment.
- Exact exhaustive MWIS is bounded to `MAX_BIDDERS = 5` (`2^5 = 32` subsets, at most `10` unordered pairs) to guarantee deterministic gas/runtime bounds.
