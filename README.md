# Semantic Conflict VCG

**Synthetic units only: no GEN or token is locked, transferred, or custodied.**

`SemanticConflictVCG` allocates shared, non-discrete access among `2..5` sealed bidders whose natural-language proposals may conflict semantically rather than on discrete slot IDs. Bidders commit sender- and contract-bound hashes with synthetic deposits, then reveal `(bid_units, spec_url, expected_sha256, salt)`. GenLayer validators independently fetch pinned HTTPS specifications, verify raw byte limits and SHA-256 digests, and blindly classify each unordered pair (`COMPATIBLE`, `MUTUALLY_EXCLUSIVE`, or `UNCLEAR`) **without ever seeing bid amounts**. Deterministic Python builds the conflict graph (failing closed so both `MUTUALLY_EXCLUSIVE` and `UNCLEAR` insert conflict edges), solves the exact **Maximum-Weight Independent Set (MWIS)** over all $2^N$ subsets so a compatible coalition can beat a single larger bidder, and computes exact **Vickrey-Clarke-Groves (VCG) externality prices** with pull-withdrawal refunds.

Public repository: [JWattjr/semantic-conflict-vcg](https://github.com/JWattjr/semantic-conflict-vcg)

## Live StudioNet Proof

* **Network:** GenLayer StudioNet (chain ID `61999`)
* **GenLayer Explorer Contract:** [0xC5Afaf1bCD6A2536C384802E7E9F085073cb4AC5](https://explorer-studio.genlayer.com/address/0xC5Afaf1bCD6A2536C384802E7E9F085073cb4AC5)
* **Pinned Deployed Source:** [contracts/semantic_conflict_vcg.py @ `2b1e977`](https://github.com/JWattjr/semantic-conflict-vcg/blob/2b1e977e2d81fb2c9d6245295006c26877e3ed0b/contracts/semantic_conflict_vcg.py)
* **Source Byte Identity:** Local SHA-256 = StudioNet `gen_getContractCode` SHA-256 = `18df6e4f361d5878db883ec810b6fba69e2b7f58ffc3b4f633998258ad8f5f59` (`30,671` bytes, Git blob `d345243dcd9b2737b306173733f0aa80ce1d1e47`)
* **Pinned Runner:** `py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6`
* **Release Manifest:** [deployments/studionet-release.json](deployments/studionet-release.json)

### Key Finalized StudioNet Transactions (24/24 Finalized)

Four sealed bidders: `P1` (bid `60`, deposit `80`, morning recital), `P2` (bid `50`, deposit `50`, afternoon workshop), `P3` (bid `90`, deposit `90`, full-day stage rigging & floor curing lockout), `P4` (bid `70`, deposit `70`, schedule TBD).

| Step | Outcome | Leader Execution | Votes | Explorer Link |
|---|---|---|---|---|
| Deploy `SemanticConflictVCG` | `FINALIZED` / `MAJORITY_AGREE` | `SUCCESS` | `4 AGREE, 1 IDLE` | [0x482a9f5a…](https://explorer-studio.genlayer.com/tx/0x482a9f5a1e868fee468720f88f5f18b0dae19cf219740ae6833dd97c1c527462) |
| Pair `(P1, P2)` Blind Audit | `COMPATIBLE` (no edge) | `SUCCESS` | `3 AGREE, 2 IDLE` | [0xc4360820…](https://explorer-studio.genlayer.com/tx/0xc436082011aade4a5f174854bb1ae92931844dfecc072a00eb0139ff5d36f9e1) |
| Pair `(P1, P3)` Blind Audit | `MUTUALLY_EXCLUSIVE` (edge) | `SUCCESS` | `3 AGREE, 2 IDLE` | [0xd477ed42…](https://explorer-studio.genlayer.com/tx/0xd477ed426652dd094730c6dc3ae2798d3dc96a161a68dac18bf6e4c969d467fd) |
| Pair `(P2, P3)` Blind Audit | `MUTUALLY_EXCLUSIVE` (edge) | `SUCCESS` | `3 AGREE, 1 TIMEOUT, 1 IDLE` | [0xfddd318a…](https://explorer-studio.genlayer.com/tx/0xfddd318adc1f31a66fc5db2395336485a193de2219a917e870d8129ed0c54963) |
| Pairs `(P1, P4)`, `(P2, P4)`, `(P3, P4)` | All `UNCLEAR` (fail-closed conflict edges) | `SUCCESS` | `3 AGREE, 2 IDLE` each | [P1-P4](https://explorer-studio.genlayer.com/tx/0xe0f19c8b7be106fe6a30a94ade100d0b44305020bf850b470ad73385fdabf0e6) · [P2-P4](https://explorer-studio.genlayer.com/tx/0x03ee0ec9dd773f3368c17d26670432f5964b9b56e7be004e7fd9970859239760) · [P3-P4](https://explorer-studio.genlayer.com/tx/0x0ecbc26caa8d0b4e6691ea3d7c90e803b6cc4ecd7c79cefeea15f79f5f8ed960) |
| Permissionless `settle()` (MWIS + VCG) | Coalition **`{P1, P2}`** (`110 > 90`) wins; VCG prices **`P1=40`, `P2=30`** (`70` revenue) | `SUCCESS` | `3 AGREE, 2 IDLE` | [0xbb65ac48…](https://explorer-studio.genlayer.com/tx/0xbb65ac48af2160bbaa1d754236d737b9175d8f1ab765b23eb252423b0a13c3bc) |
| Pull Withdrawals (`P1=40, P2=20, P3=90, P4=70`) | `220` refunded + `70` VCG revenue = `290` deposited (`0` held) | `SUCCESS` | `3 AGREE, 2 IDLE` each | [P1](https://explorer-studio.genlayer.com/tx/0xd50b2ae9f30f6dd24fd08b71ec0fb41e30e696cc22462db4372815772a6e51d8) · [P2](https://explorer-studio.genlayer.com/tx/0x9de6374f02106f8e2479aad10eb9a95a78c850d23aacbc6ae4906528c1ce8d42) · [P3](https://explorer-studio.genlayer.com/tx/0x477b4bc7d3b3e9c2df325806f5f71901daa3b735e291dbe5ea99a74bf4bbab90) · [P4](https://explorer-studio.genlayer.com/tx/0x2e1600b4580c8315c168b3b6a4e025484f1148539107fa905142ba73329795ab) |
| **EXPECTED FAILURE:** Forged reveal (`P1` bid `61` vs `60`) | Blocked (`does not match`) | `ERROR` | `3 AGREE, 2 IDLE` | [0x9a369783…](https://explorer-studio.genlayer.com/tx/0x9a369783a7103bbd7033a2a40ab41c24ae5892874c5affa306967fe7300073f8) |
| **EXPECTED FAILURE:** Premature `settle()` before pair audits | Blocked (`must be adjudicated`) | `ERROR` | `3 AGREE, 2 IDLE` | [0xbb828994…](https://explorer-studio.genlayer.com/tx/0xbb828994020e190d4228fa0908ebd4d8c7004743e0b9d3aeba8f80a148c12c78) |
| **EXPECTED FAILURE:** Duplicate reversed pair `(P2, P1)` | Blocked (`already been adjudicated`) | `ERROR` | `3 AGREE, 2 IDLE` | [0x36cc38f5…](https://explorer-studio.genlayer.com/tx/0x36cc38f52f6de11b6630b278f5c0157e4802a47874f313c5090bc479e309415b) |
| **EXPECTED FAILURE:** Replay `withdraw()` by `P1` | Blocked (`already been withdrawn`) | `ERROR` | `4 AGREE, 1 IDLE` | [0xc79baed0…](https://explorer-studio.genlayer.com/tx/0xc79baed0c5dfc4012c2a96f9b709ba32cad33053f08d333b9bf401224efdf4d7) |

Final on-chain accounting readback (`LATEST_FINAL`): `deposits_in = 290`, `vcg_revenue_units = 70`, `refunded_units = 220`, `held_for_refund_units = 0`, `conserved = true`.

## Local Reproduction

Pinned direct-test toolchain: Python 3.14.2, `genlayer-test==0.30.0rc2`, `genvm-linter==0.11.1rc2`, `pytest==9.1.1`.

```powershell
$env:GENVM_VERSION = "v0.6.0-rc19"
genvm-lint check contracts/semantic_conflict_vcg.py --json
python -B -m pytest -vv --tb=short
```

Saved local verification: **3/3 lint PASS** ([verification/lint.txt](verification/lint.txt)) and **16/16 adversarial direct tests PASS** ([verification/tests.txt](verification/tests.txt)).

## Documentation

[Design](docs/DESIGN.md) · [Distinctiveness](docs/DISTINCTIVENESS.md) · [Security Notes](docs/SECURITY_NOTES.md) · [Test Matrix](docs/TEST_MATRIX.md) · [Submission Draft](SUBMISSION_DRAFT.md)
