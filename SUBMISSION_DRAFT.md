# GenLayer Builder Portal Submission Draft — SemanticConflictVCG (v2)

> Draft only — not submitted to the Portal. Leave final Portal submission for manual review.

## Portal Note (967 characters — under 1,000-char limit)

Sealed-bid combinatorial allocation combining bid-blind bidder eligibility, a digest-pinned pairwise semantic conflict graph, exact MWIS, and VCG externality pricing. Every revealed bid (including a lone reveal) must first pass standalone eligibility over SHA-256-verified HTTPS specs; invalid or insufficient bids are excluded from both MWIS and every VCG counterfactual and refunded in full. For eligible pairs, validators re-verify the exact pinned bytes (post-eligibility failures fail closed as UNCLEAR) and judge coexistence without seeing bids, enforcing exact canonical consensus on every stored field. Live on StudioNet (0xE41f6Cf0...477C): highest bidder P4=120 (invalid digest) was excluded and refunded; eligible P5=35 had UNCLEAR edges with P1/P2; compatible coalition {P1=60, P2=50} beat P3=90 with weight 110 and exact VCG prices 40 and 30 (5 finalized expected-failure proofs; 375 units conserved). Synthetic ledger units only, not native GEN custody.

## Evidence List

1. **GenLayer Explorer Contract (separate entry — select type "GenLayer Explorer Contract"):**
   `https://explorer-studio.genlayer.com/address/0xE41f6Cf0B34bd78efc001C1C1e965E5E6c25477C`
2. **Public GitHub Repository:**
   `https://github.com/JWattjr/semantic-conflict-vcg`
3. **Contract File Pinned to Deployed Commit (`4eaeb1f`):**
   `https://github.com/JWattjr/semantic-conflict-vcg/blob/4eaeb1f4a8ff69d2ec90eac9e344d9e6dc7dad78/contracts/semantic_conflict_vcg.py`
4. **Release Manifest (all 33 v2 txs, votes, expected-failure labels, readbacks):**
   `https://github.com/JWattjr/semantic-conflict-vcg/blob/main/deployments/studionet-release.json`
5. **Key Fresh StudioNet v2 Transaction Links:**
   * Deploy `SemanticConflictVCG` v2 (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0xa1eb84ec05f94b055bc727c132edc78ac99b51495dcd6885031ae73074c460f1`
   * Bidder Eligibility `P4=120` Excluded (`INELIGIBLE` / `SOURCE_INVALID`, `FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0xcbb156db30d84c4a1fc526e3897a5b916a88cd7c290e54da0d291eafe27dd167`
   * Bidder Eligibility `P5=35` Approved (`ELIGIBLE` / `JUDGED`, `FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0x102f8466eebbd3667ac1fc0ee841b13911c231fc14a38ec23803601029e6daa8`
   * Pair `(P1, P2)` `COMPATIBLE` (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0xc7961f9fbd782a29ea27550ce2b82002c517dfce322f73596aa207ee94c33aa4`
   * Pair `(P1, P3)` `MUTUALLY_EXCLUSIVE` (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0x679b75a02faff4ec574ef978ee894c746960713b2b1cced19a411b505c513410`
   * Pair `(P1, P5)` `UNCLEAR` between eligible bids (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0x3d70d4cc4b3a53982d205cbb5d4f7c3f0e6e707e6c2194bf33257d3ada3503d7`
   * Permissionless `settle()` — `{P1, P2}` win weight `110`, VCG `40` & `30`, `P4` excluded (`FINALIZED + SUCCESS`): `https://explorer-studio.genlayer.com/tx/0x11a52445362dcd0737a4c4d053ac4843f0ac279b66e3f88ae592e58bc7259ea5`
   * Expected Failure — Forged Reveal Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0x6c5b8ac949822803c90dba794ea29d185c37c841de7905060d6c509188eb8e35`
   * Expected Failure — Premature Settle Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0x3e06ac7fa60ca6c74c3ce456d6578b37d0711d8cc642b4e926607686b7209148`
   * Expected Failure — Pair With Ineligible `P4` Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0x3ced8db8abea32e9ee00f939ed42ff03e18ce237724c28d4e82bfb9e915cc798`
   * Expected Failure — Reversed Duplicate Pair `(P2, P1)` Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0xc9117c46b919963fa8bded006fee5e572cc6c46c75ea5acf9280b995f7113093`
   * Expected Failure — Replay Withdraw Rejected (`FINALIZED + ERROR`): `https://explorer-studio.genlayer.com/tx/0x1fef485145117131536c063f7b70278f5c9380e63945553d099043e46865e95d`
