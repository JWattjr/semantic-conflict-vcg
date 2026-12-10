# SemanticConflictVCG (v2) — Architecture & Design

## Mechanism

`SemanticConflictVCG` allocates shared, non-discrete access among `2..5` competing bidders whose proposals may conflict semantically rather than on explicit discrete slot IDs.

1. **Sealed Commit (`commit_bid`)**: Before `commit_deadline_iso`, each distinct bidder deposits conserved synthetic units (`deposit_units >= bid_units`) and submits a sender-, contract-, and auction-bound SHA-256 commitment over `(bid_units, spec_url, expected_sha256, salt)`. Sealing both proposals and bids prevents rivals from inspecting a submitted proposal and crafting a griefing conflict bid to inflate another bidder's VCG price.
2. **Reveal (`reveal_bid`)**: During `[commit_deadline_iso, reveal_deadline_iso]`, each bidder reveals `(bid_units, spec_url, expected_sha256, salt)`. Hash mismatch or `bid_units > deposit_units` reverts. Unrevealed commitments are excluded from optimization and receive full refunds at settlement.
3. **Stage 1 — Permissionless Bid-Blind Bidder Eligibility (`adjudicate_bidder`)**:
   - After `reveal_deadline_iso` and through `adjudication_deadline_iso`, anyone must trigger standalone eligibility adjudication for **every** revealed bidder (including a lone reveal—no revealed bidder can bypass eligibility).
   - **When source verification occurs (Stage 1):** Leader and validators independently fetch `spec_url` and enforce HTTP 200, `1..4000` raw bytes (no silent truncation), strict UTF-8, non-empty text, and exact SHA-256 match against the bidder's committed `expected_sha256`. Any failure deterministically yields `eligibility = "INELIGIBLE"`, `reason_code = "SOURCE_INVALID"`, `eligible = False` without calling the LLM.
   - For verified bytes, validators evaluate standalone proposal sufficiency **without seeing `bid_units` or `deposit_units`** and classify into `{"ELIGIBLE", "INELIGIBLE", "UNCLEAR"}` (`reason_code = "JUDGED"`). Only `ELIGIBLE` sets `eligible = True`; both `INELIGIBLE` and `UNCLEAR` fail closed (`eligible = False`).
   - Validators independently re-fetch, re-evaluate, and require exact byte-for-byte canonical JSON equality across every persisted field (`snapshot_digest`, `bidder`, `eligibility`, `reason_code`, `eligible`, `source`).
4. **Stage 2 — Permissionless Bid-Blind Pairwise Coexistence (`adjudicate_pair`)**:
   - Callable only for unordered pairs `(bidder_a, bidder_b)` where **both** bidders already finalized `eligible == True`.
   - **When source verification occurs (Stage 2):** The pair snapshot pins each bidder's `url`, verified `fetched_sha256`, and verified `raw_bytes` recorded during Stage 1 eligibility. Leader and validators independently re-fetch both URLs and verify that the live response reproduces those **exact same verified bytes and SHA-256 digest**. If a source goes offline, changes bytes, or fails verification after eligibility finalized, `_fetch_exact` deterministically fails closed as `verdict = "UNCLEAR"`, `reason_code = "SOURCE_INVALID"`, `conflict_edge = True`—a later fetch failure is never treated as affirmative compatibility.
   - For verified bytes, validators blindly classify pairwise coexistence into `{"COMPATIBLE", "MUTUALLY_EXCLUSIVE", "UNCLEAR"}` (`reason_code = "JUDGED"`), requiring exact canonical equality across every stored field.
   - **Distinction between bidder ineligibility and pairwise `UNCLEAR`:** An `INELIGIBLE` / `SOURCE_INVALID` / standalone `UNCLEAR` bidder is excluded from the eligible set `E` completely (cannot win alone or distort any VCG counterfactual). Two independently `ELIGIBLE` bidders whose pair verdict is `UNCLEAR` receive a conflict edge blocking them from co-winning while both remain in `E` and may win as singletons or with other compatible bids.
5. **Deterministic MWIS + VCG Settlement (`settle`)**:
   - Requires every revealed bidder to have finalized `adjudicate_bidder` and every unordered pair within `eligible_bidders` (`E`) to have finalized `adjudicate_pair`.
   - Constructs undirected conflict graph $G = (E, F)$ where an edge exists iff `verdict != "COMPATIBLE"` (`MUTUALLY_EXCLUSIVE` or `UNCLEAR`).
   - Exact exhaustive search over all $2^{|E|} \le 32$ subsets computes the unique **Maximum-Weight Independent Set** $W^*(E)$ (lexicographic tie-break by smallest sorted winner address tuple).
   - For each winner $w \in S^*$, solves the counterfactual $W^*(E \setminus \{w\})$ over the **exact same eligible set `E`** and charges:
     $$p_w = \max\bigl(0,\; W^*(E \setminus \{w\}) - (W^*(E) - b_w)\bigr), \quad 0 \le p_w \le b_w$$
   - Ineligible and unrevealed bidders receive `winner = False`, `vcg_price_units = 0`, and full refund `deposit_units`.
6. **Expiry (`expire`) & Pull Withdrawals (`withdraw`)**: Post-deadline `expire()` refunds all deposits without LLM calls. Each bidder withdraws once via `withdraw()`.

## Accounting Invariant

All units are **synthetic bookkeeping units** (no GEN or token custody). After every write:

$$\text{deposits\_in} = \text{vcg\_revenue\_units} + \text{refunded\_units} + \text{held\_for\_refund\_units}$$

with every term non-negative and `get_accounting()["conserved"] == True`.

## Scope & Limits

- Synthetic ledger units only; no native GEN or ERC-20 custody or transfer occurs.
- Pinned URLs verify content integrity against bidder-declared `expected_sha256` (`<= 4000` raw UTF-8 bytes), not off-chain legal enforceability.
- Exact exhaustive MWIS is bounded to `MAX_BIDDERS = 5` (`2^5 = 32` subsets, at most `10` unordered pairs).
- Historical v1 StudioNet evidence (`2b1e977`, pre-eligibility-gate) is preserved separately in `deployments/historical-v1-studionet-release.json`.
