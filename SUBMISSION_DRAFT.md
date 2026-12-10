# GenLayer Builder Portal Submission Draft — SemanticConflictVCG

> Draft only — not submitted to the Portal. Verify all links while logged out before submission.

## Portal Note (901 characters — under 1,000-char limit)

Sealed-bid combinatorial allocation over a blind pairwise semantic conflict graph with exact Maximum-Weight Independent Set (MWIS) and Vickrey-Clarke-Groves (VCG) externality pricing. Bidders commit sender-bound hashes with synthetic deposits and reveal pinned HTTPS specs; GenLayer validators independently fetch SHA-256-verified specs and classify each pair (COMPATIBLE/MUTUALLY_EXCLUSIVE/UNCLEAR) without seeing bid amounts, requiring exact canonical equality across every stored field. Deterministic code treats both MUTUALLY_EXCLUSIVE and UNCLEAR as conflict edges, solves exact MWIS, and charges counterfactual VCG prices. Live on StudioNet (0xC5Afaf1b...4AC5): compatible coalition {P1=60, P2=50} (110) beat single bidder P3=90 and fail-closed ambiguous P4=70, paying exact VCG prices 40 and 30 with 4 finalized expected-failure proofs. Uses synthetic ledger units only, not native GEN custody.

## Evidence List

1. **GenLayer Explorer Contract (separate entry — select "GenLayer Explorer Contract"):**
   `https://explorer-studio.genlayer.com/address/0xC5Afaf1bCD6A2536C384802E7E9F085073cb4AC5`
2. **Public GitHub Repository:**
   `https://github.com/JWattjr/semantic-conflict-vcg`
3. **Contract File Pinned to Deployed Commit (`2b1e977`):**
   `https://github.com/JWattjr/semantic-conflict-vcg/blob/2b1e977e2d81fb2c9d6245295006c26877e3ed0b/contracts/semantic_conflict_vcg.py`
4. **Release Manifest (all 24 txs, votes, expected-failure labels, readbacks):**
   `https://github.com/JWattjr/semantic-conflict-vcg/blob/main/deployments/studionet-release.json`
5. **Key StudioNet Transaction Links:**
   * Deploy (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0x482a9f5a1e868fee468720f88f5f18b0dae19cf219740ae6833dd97c1c527462`
   * Pair `(P1, P2)` `COMPATIBLE` (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0xc436082011aade4a5f174854bb1ae92931844dfecc072a00eb0139ff5d36f9e1`
   * Pair `(P1, P3)` `MUTUALLY_EXCLUSIVE` (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0xd477ed426652dd094730c6dc3ae2798d3dc96a161a68dac18bf6e4c969d467fd`
   * Pair `(P1, P4)` `UNCLEAR` fail-closed (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0xe0f19c8b7be106fe6a30a94ade100d0b44305020bf850b470ad73385fdabf0e6`
   * Permissionless `settle()` — `{P1, P2}` win at VCG `40` & `30` (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0xbb65ac48af2160bbaa1d754236d737b9175d8f1ab765b23eb252423b0a13c3bc`
   * Expected Failure — Forged Reveal Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0x9a369783a7103bbd7033a2a40ab41c24ae5892874c5affa306967fe7300073f8`
   * Expected Failure — Premature Settle Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0xbb828994020e190d4228fa0908ebd4d8c7004743e0b9d3aeba8f80a148c12c78`
   * Expected Failure — Duplicate Reversed Pair Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0x36cc38f52f6de11b6630b278f5c0157e4802a47874f313c5090bc479e309415b`
   * Expected Failure — Replay Withdraw Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0xc79baed0c5dfc4012c2a96f9b709ba32cad33053f08d333b9bf401224efdf4d7`
