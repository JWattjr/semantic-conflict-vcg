# Local Direct-Mode Test Matrix — SemanticConflictVCG (v2)

All **18 tests** in `tests/test_conflict_vcg.py` passed locally (`3.34s`, `genlayer-test==0.30.0rc2`, cached `v0.6.0-rc5`, mocked web/LLM with explicit `vm.run_validator()` checks). Local tests do not prove live consensus; see `deployments/studionet-release.json` for fresh v2 StudioNet evidence.

| # | Test Case | Invariant / Guard Verified | Result |
|---|---|---|---|
| 1 | `test_five_bidder_coalition_beats_p3_excludes_highest_invalid_p4_and_blocks_unclear_p5` | Eligible `{P1=60, P2=50, P3=90, P5=35}` + invalid-digest highest bidder `P4=120`; `(P1,P2)=COMPATIBLE`, `P3` conflicts with `P1/P2/P5`, `P5` `UNCLEAR` with `P1/P2`; `{P1,P2}` wins with weight `110`, pays VCG `40`/`30`; `P4` excluded from MWIS & both counterfactuals with full `120` refund; pair with `P4` & reversed pair & replay withdraw revert | PASS |
| 2–4 | `test_lone_invalid_reveal_cannot_win_and_receives_full_refund` (`SOURCE_INVALID`, `LLM_INELIGIBLE`, `LLM_UNCLEAR`) | Lone reveal cannot bypass `adjudicate_bidder`; fails closed with `winners=[]`, `vcg_revenue_units=0`, 100% refund | PASS (3/3) |
| 5 | `test_lone_valid_bidder_passes_eligibility_and_wins_at_zero_vcg` | Lone valid bidder requires `adjudicate_bidder` -> `ELIGIBLE`, wins alone at VCG price `0`, 100% refund | PASS |
| 6 | `test_two_bid_unclear_pair_winner_pays_exact_losing_eligible_bid` | Two independently `ELIGIBLE` bids (`70`, `45`) with pairwise `UNCLEAR` cannot co-win; `70` wins alone and pays exact losing eligible bid `45` | PASS |
| 7 | `test_source_availability_changing_after_eligibility_fails_closed_on_pair` | Source returning HTTP 503 after eligibility finalizes fails closed as `UNCLEAR` (`SOURCE_INVALID`, `conflict_edge=True`) without calling LLM and blocks co-winning | PASS |
| 8 | `test_highest_bidder_llm_ineligible_excluded_from_mwis_and_counterfactuals` | Highest bidder (`200`) judged LLM `INELIGIBLE` is excluded from MWIS & counterfactuals; compatible `{60, 50}` win at `0` VCG | PASS |
| 9 | `test_adversarial_leader_forged_fields_rejected_on_bidder_and_pair` | Adversarial leader forging `raw_bytes`, `snapshot_digest`, `reason_code`, `eligible`, `conflict_edge`, or verdict on both `adjudicate_bidder` and `adjudicate_pair` rejected by `run_validator()` | PASS |
| 10–15 | `test_evidence_failures_fail_closed_at_bidder_eligibility` (6 cases) | HTTP 404, empty, whitespace-only, oversized (`4001` bytes), invalid UTF-8, and `DIGEST_MISMATCH` fail closed at `adjudicate_bidder` (`eligible=False`, `SOURCE_INVALID`) | PASS (6/6) |
| 16 | `test_malformed_llm_outputs_and_bid_blind_prompts` | Malformed LLM JSON raises `[LLM_ERROR]` on both stages; negative-lookahead regex proves bid and deposit numbers never appear in either prompt | PASS |
| 17 | `test_commit_reveal_guards_expiry_tie_break_and_caps` | Bad URLs, duplicate commit, forged reveal, unrevealed refund, and deterministic tie-break on equal conflicting bids | PASS |
| 18 | `test_expiry_and_zero_reveals_and_bidder_cap` | `MAX_BIDDERS=5` cap enforced; post-deadline `settle()` reverts; permissionless `expire()` refunds all 5 deposits cleanly | PASS |
