# Semantic Conflict VCG (v2)

**Synthetic units only: no GEN or token is locked, transferred, or custodied.**

`SemanticConflictVCG` allocates shared, non-discrete access among `2..5` sealed bidders through a two-stage, bid-blind GenLayer adjudication pipeline followed by exact **Maximum-Weight Independent Set (MWIS)** optimization and **Vickrey-Clarke-Groves (VCG) externality pricing**:

1. **Stage 1 (`adjudicate_bidder`):** Every revealed bidder (including a lone reveal) must pass standalone eligibility over its SHA-256-pinned HTTPS specification (`<= 4000` raw UTF-8 bytes). Failed source verification (`SOURCE_INVALID`) or individually `INELIGIBLE` / `UNCLEAR` evidence excludes the bid completely from MWIS and every VCG counterfactual (100% deposit refund).
2. **Stage 2 (`adjudicate_pair`):** For every unordered pair of independently `ELIGIBLE` bidders, validators independently re-fetch and verify the **exact same bytes and SHA-256 digest** pinned at eligibility (a later fetch failure fails closed as `UNCLEAR` / `SOURCE_INVALID`, never affirmative compatibility) and blindly classify coexistence into `COMPATIBLE`, `MUTUALLY_EXCLUSIVE`, or `UNCLEAR` without seeing bid amounts. Pairwise `UNCLEAR` blocks co-winning while keeping both bids eligible as singletons.
3. **Deterministic Settlement (`settle`):** Exact $2^{|E|}$ MWIS and counterfactual VCG pricing $p_w = \max(0, W^*(E \setminus \{w\}) - (W^*(E) - b_w))$ run strictly over `eligible_bidders` (`E`), with once-only pull withdrawals.

Public repository: [JWattjr/semantic-conflict-vcg](https://github.com/JWattjr/semantic-conflict-vcg)

## Live StudioNet Proof (v2 Revision)

* **Network:** GenLayer StudioNet (chain ID `61999`)
* **GenLayer Explorer Contract:** [0xE41f6Cf0B34bd78efc001C1C1e965E5E6c25477C](https://explorer-studio.genlayer.com/address/0xE41f6Cf0B34bd78efc001C1C1e965E5E6c25477C)
* **Pinned Deployed Source:** [contracts/semantic_conflict_vcg.py @ `4eaeb1f`](https://github.com/JWattjr/semantic-conflict-vcg/blob/4eaeb1f4a8ff69d2ec90eac9e344d9e6dc7dad78/contracts/semantic_conflict_vcg.py)
* **Source Byte Identity:** Local SHA-256 = GitHub Raw SHA-256 = StudioNet `gen_getContractCode` SHA-256 = `adc63de4b42280a36cbc25652eaa7bfbbe66fa68ff3238dd572065294a4eea3a` (`39,915` bytes, Git blob `ee056b159fb4eec203cceae0046fc8050956740c`)
* **Pinned Runner:** `py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6`
* **Release Manifest:** [deployments/studionet-release.json](deployments/studionet-release.json) *(prior v1 deployment archived at [deployments/historical-v1-studionet-release.json](deployments/historical-v1-studionet-release.json))*

### Key Finalized StudioNet Transactions (33/33 Finalized: 28 `SUCCESS`, 5 `EXPECTED FAILURE`)

Five sealed bidders: `P1` (`60`, dep `80`), `P2` (`50`), `P3` (`90`), `P4` (`120` — highest bidder, mismatched digest → invalid evidence), `P5` (`35` — individually eligible midday calibration whose cross-event HVAC clearance with `P1`/`P2` is `UNCLEAR`).

| Step | Outcome | Leader Execution | Votes | Explorer Link |
|---|---|---|---|---|
| Deploy `SemanticConflictVCG` v2 | `FINALIZED` / `MAJORITY_AGREE` | `SUCCESS` | `3 AGREE, 2 IDLE` | [0xa1eb84ec…](https://explorer-studio.genlayer.com/tx/0xa1eb84ec05f94b055bc727c132edc78ac99b51495dcd6885031ae73074c460f1) |
| Bidder Eligibility (`P1, P2, P3, P5`) | All 4 `ELIGIBLE` (`JUDGED`) | `SUCCESS` | `3 AGREE, 2 IDLE` each | [P1](https://explorer-studio.genlayer.com/tx/0xe09bce6ef2bde1c59e145da380aaaf12cd8e5243d9341a3cfb8050057bff273a) · [P2](https://explorer-studio.genlayer.com/tx/0xb63b0e13248a5f780f82defa3b8d32c6b1150e958bcc51f3e7415d0ce1c50c98) · [P3](https://explorer-studio.genlayer.com/tx/0xcb563eb1db2b8d1311a3af5a141bd31a6aa411dccf0e20bfcdf4bb5976f3f925) · [P5](https://explorer-studio.genlayer.com/tx/0x102f8466eebbd3667ac1fc0ee841b13911c231fc14a38ec23803601029e6daa8) |
| Bidder Eligibility `P4` (bid `120`, invalid digest) | `INELIGIBLE` (`SOURCE_INVALID` / `DIGEST_MISMATCH`), excluded | `SUCCESS` | `3 AGREE, 2 IDLE` | [0xcbb156db…](https://explorer-studio.genlayer.com/tx/0xcbb156db30d84c4a1fc526e3897a5b916a88cd7c290e54da0d291eafe27dd167) |
| **EXPECTED FAILURE:** Pair with ineligible `P4` | Blocked (`only eligible bidders`) | `ERROR` | `3 AGREE, 2 IDLE` | [0x3ced8db8…](https://explorer-studio.genlayer.com/tx/0x3ced8db8abea32e9ee00f939ed42ff03e18ce237724c28d4e82bfb9e915cc798) |
| Pair `(P1, P2)` Blind Audit | `COMPATIBLE` (no edge) | `SUCCESS` | `3 AGREE, 2 IDLE` | [0xc7961f9f…](https://explorer-studio.genlayer.com/tx/0xc7961f9fbd782a29ea27550ce2b82002c517dfce322f73596aa207ee94c33aa4) |
| Pairs `(P1, P3)`, `(P2, P3)`, `(P3, P5)` | All `MUTUALLY_EXCLUSIVE` (edges) | `SUCCESS` | `3 AGREE, 2 IDLE` each | [P1-P3](https://explorer-studio.genlayer.com/tx/0x679b75a02faff4ec574ef978ee894c746960713b2b1cced19a411b505c513410) · [P2-P3](https://explorer-studio.genlayer.com/tx/0xc715791e0589602626f830daa6e853c70368c93107916ff221292b8226d3dbe9) · [P3-P5](https://explorer-studio.genlayer.com/tx/0x8c0dbf66d6d945c29397487713cfd7d1970e118825597f8debc19f1da3ce99fe) |
| Pairs `(P1, P5)`, `(P2, P5)` (eligible, ambiguous HVAC) | Both `UNCLEAR` (conflict edges blocking co-winning) | `SUCCESS` | `3 AGREE` each | [P1-P5](https://explorer-studio.genlayer.com/tx/0x3d70d4cc4b3a53982d205cbb5d4f7c3f0e6e707e6c2194bf33257d3ada3503d7) · [P2-P5](https://explorer-studio.genlayer.com/tx/0x6aa2069805d22468ff6c5d47b33cfed4202d782868f02252dd714a38814487cc) |
| Permissionless `settle()` (MWIS + VCG on `E`) | `{P1, P2}` win weight **`110`**; VCG **`P1=40`, `P2=30`** (`70` rev); `P4=120` excluded & refunded | `SUCCESS` | `3 AGREE, 2 IDLE` | [0x11a52445…](https://explorer-studio.genlayer.com/tx/0x11a52445362dcd0737a4c4d053ac4843f0ac279b66e3f88ae592e58bc7259ea5) |
| **EXPECTED FAILURES:** Forged reveal, premature settle, reversed pair `(P2, P1)`, replay withdraw | All 4 blocked (`ERROR`) | `ERROR` | `3 AGREE, 2 IDLE` each | [Reveal](https://explorer-studio.genlayer.com/tx/0x6c5b8ac949822803c90dba794ea29d185c37c841de7905060d6c509188eb8e35) · [Settle](https://explorer-studio.genlayer.com/tx/0x3e06ac7fa60ca6c74c3ce456d6578b37d0711d8cc642b4e926607686b7209148) · [Pair](https://explorer-studio.genlayer.com/tx/0xc9117c46b919963fa8bded006fee5e572cc6c46c75ea5acf9280b995f7113093) · [Withdraw](https://explorer-studio.genlayer.com/tx/0x1fef485145117131536c063f7b70278f5c9380e63945553d099043e46865e95d) |

Final on-chain accounting readback (`LATEST_FINAL`): `deposits_in = 375`, `vcg_revenue_units = 70`, `refunded_units = 305`, `held_for_refund_units = 0`, `conserved = true`.

## Local Reproduction

Pinned direct-test toolchain: Python 3.14.2, `genlayer-test==0.30.0rc2`, `genvm-linter==0.11.1rc2`, `pytest==9.1.1`.

```powershell
$env:GENVM_VERSION = "v0.6.0-rc19"
genvm-lint check contracts/semantic_conflict_vcg.py --json
python -B -m pytest -vv --tb=short
```

Saved local verification: **3/3 lint PASS** ([verification/lint.txt](verification/lint.txt)) and **18/18 adversarial direct tests PASS** ([verification/tests.txt](verification/tests.txt)).

## Documentation

[Design](docs/DESIGN.md) · [Distinctiveness](docs/DISTINCTIVENESS.md) · [Security Notes](docs/SECURITY_NOTES.md) · [Test Matrix](docs/TEST_MATRIX.md) · [Submission Draft](SUBMISSION_DRAFT.md)
