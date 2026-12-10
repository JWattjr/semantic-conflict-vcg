# Local Direct-Mode Test Matrix — SemanticConflictVCG

All 16 tests in `tests/test_conflict_vcg.py` passed locally (`3.25s`, `genlayer-test==0.30.0rc2`, cached `v0.6.0-rc5`, mocked web/LLM with explicit `vm.run_validator()` verification). Local direct tests do not establish live consensus; see `deployments/studionet-release.json` for live StudioNet evidence.

| # | Test Case | Invariant / Guard Verified | Result |
|---|---|---|---|
| 1 | `test_coalition_beats_dominant_bidder_with_exact_vcg_and_unclear_fail_closed` | Coalition `{P1=60, P2=50}` beats `P3=90` and `UNCLEAR` `P4=70`; exact VCG prices `P1=40`, `P2=30`; excess deposit refund; permissionless settle; duplicate reversed pair & replay withdraw revert; accounting conserved | PASS |
| 2 | `test_all_compatible_winners_pay_zero_vcg_externality` | Zero conflicts yield `vcg_price = 0` for all winners and 100% deposit refund | PASS |
| 3 | `test_adversarial_leader_forged_fields_rejected_by_validator` | Same headline `verdict` with forged `raw_bytes`, `snapshot_digest`, `reason_code`, `conflict_edge`, extra field, or validator verdict mismatch all return `False` from `run_validator()` | PASS |
| 4–9 | `test_evidence_failures_fail_closed_as_unclear_conflict_edge` (6 parametrized cases) | HTTP 404, empty body, whitespace-only body, oversized (`4001` bytes), invalid UTF-8, and SHA-256 `DIGEST_MISMATCH` deterministically fail closed as `UNCLEAR` (`conflict_edge=True`) and block co-winning | PASS (6/6) |
| 10 | `test_malformed_llm_output_rejected_and_does_not_mutate_state` | Invented label `"MAYBE"`, extra JSON key, and non-JSON string raise `[LLM_ERROR]` with zero state change | PASS |
| 11 | `test_prompt_excludes_bid_amounts_and_deposits` | Regex negative-lookahead confirms neither bid nor deposit integers appear in the LLM prompt | PASS |
| 12 | `test_commit_reveal_guards_unrevealed_refund_and_expiry` | Bad URLs, duplicate commit, premature reveal, forged bid reveal, stolen preimage from another sender, underfunded reveal (`bid > deposit`), unrevealed exclusion + refund, premature withdraw/expire | PASS |
| 13 | `test_expiry_after_adjudication_deadline_refunds_all_deposits` | Post-deadline `settle()` reverts; permissionless `expire()` refunds 100% of all deposits | PASS |
| 14 | `test_max_bidders_enforced` | 6th bidder commit reverts with `[LIMIT]` | PASS |
| 15 | `test_deterministic_tie_break` | Equal conflicting bids deterministically award lowest lowercase address at full VCG externality | PASS |
| 16 | `test_zero_reveals_settlement` | Zero revealed bids settle cleanly without LLM calls, `vcg_revenue_units=0`, 100% refund | PASS |
