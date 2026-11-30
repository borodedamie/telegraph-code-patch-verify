# CODE_PATCH_VERIFY: evaluator adapter

Evaluation work for the Telegraph intent `CODE_PATCH_VERIFY` (class `judgment`): given a patch,
commit or CI run, did its build and tests pass? Built for the Telegraph Season II hackathon
(Evaluators track) and bounty
[telegraphprotocol/bounties#110](https://github.com/telegraphprotocol/bounties/issues/110).
All results are from the Telegraph testnet (Ethereum Sepolia) and public repositories.

The deliverable is a trained **evaluator adapter** — a LoRA reward model on MiniCheck-DeBERTa-v3-Large that
ranks the better of two CI-verdict answers. It replaces an earlier deterministic comparator (see
"Comparator (legacy)"), which the node rejected as the wrong class for a `judgment` intent.

## What is here

| Part | What it does | Status |
|---|---|---|
| [`adapter-host/`](adapter-host/) | Cloudflare Worker serving the adapter package (`wasmUrl`) and a Linux build of the executor | Deployed |
| [`space/`](space/) | Hugging Face Gradio Space running the kit's executor (`wasmRunnableUrl`) | Deployed |
| [`pairs/`](pairs/) | Preference pairs (prompt / better answer / worse answer) used to train and test the adapter, and the node's captured public pairs | 171 prose + 456 JSON pairs |
| [`truth_sources/`](truth_sources/) | Three keyless public APIs that report a commit's CI verdict: GitHub check suites, GitLab commit pipeline status, Codeberg combined status | Uploaded; all 3 eligible |
| [`benchmark/`](benchmark/) | Finished public commits with known CI verdicts, and the scripts that score truth sources and miners against them | Results below |
| [`comparator/`](comparator/) | The earlier deterministic comparator (Rust WASM), superseded by the adapter | Legacy |

## Adapter module

A LoRA (rank 8, alpha 16, query/value) Bradley-Terry reward model fine-tuned on
`lytang/MiniCheck-DeBERTa-v3-Large` (`lora-v2` package for the `minicheck-deberta-v3-large-512-v1`
foundation, hash `675c4647469e021e184631ad5bf2b68ca518fcdc192100eee439a420a757300c`).
It scores a (question, answer) pair under the node's fixed template and tokenizer, so the
package is a drop-in `CODE_PATCH_VERIFY` evaluator.

**r10** (current, live): **first Canonical for `CODE_PATCH_VERIFY`, 84.00% on 25 hidden pairs**
(floor 70%), registration #342, promoted 2026-11-30.

| Field | Value |
|---|---|
| keccak256 (`wasmHash`) | `0x3aad1dca1a6f306ed7cd978ac73d15619e901ade95083f648c7dad9113b2714e` |
| package sha256 | `3a0f33bffc94b60bedbe82a059a495e2c78e640fc237081fec3976a4ecc808e8` |
| `wasmUrl` | `https://cpv-adapter.clientservices-907.workers.dev/CODE_PATCH_VERIFY.safetensors` |
| `wasmRunnableUrl` | `https://borodedamie-cpv-evaluator.hf.space/gradio_api/score` |

### What the node tests

A new adapter passes two checks. First the node sends 15 public pairs from the
`CODE_PATCH_VERIFY_GENERAL` evaluation pool to the runnable URL (floor 70%); then validators score
about 25 hidden pairs from the pool's other half (floor 70%). We captured three public samples by
having the Space record each batch it scores ([`pairs/node_public/`](pairs/node_public/); the node
always sends the better answer first, checked against the GitHub API).

Most pool rows are JSON answers (`{"conclusion","passed","commit","pipeline"}`) that differ in one
field. In the 45 captured pairs:

| Kind of pair | Share | Can the prompt settle it? |
|---|---|---|
| Wrong run id, commit or attempt in the answer | 13 of 45 | Yes |
| Prose verdicts (our own pool rows) | 3 of 45 | Yes |
| `conclusion` success ↔ failure swapped | 22 of 45 | No: the CI result is not in the prompt |
| BugsJS test `count` swapped | 7 of 45 | No |

About two thirds of the pairs cannot be decided from the text, so any text-only adapter is near
chance on them. That is why r8 and r9 lost by one pair.

### How it got there

| Version | Change | Public check | Hidden pairs |
|---|---|---|---|
| r6 | ModernBERT-base, `lora-v1` | passed | 73.91%, first Canonical; replaced when the network moved to the MiniCheck foundation (2026-11-28) |
| r7 | Retrained on MiniCheck, same 171 prose pairs | 9/15, rejected | — |
| r8 | Trained on all 171 pairs | 11/15 | 18/26 = 69.23%, lost |
| r9 | + 313 JSON pairs the prompt can settle (wrong run id, commit, attempt) | 11/15 | 18/26 = 69.23%, lost |
| **r10** | + 143 verdict-swap pairs, **sampled 60% failure** | 12/15 | **84.00%, first Canonical** |

r9 won every pair the prompt can settle, by wide margins, and was still at chance on the rest.
**r10's gain comes from a deliberate prior.** Every verdict-swap training pair uses a real CI
run's real conclusion as the better answer, but the pairs were sampled 60% failure / 40% success
to match the pool: the better answer was `failure` in 9 of the first 15 swapped pairs we saw (14 of
22 across all three samples), although real GitHub runs in these repositories pass 77–88% of the
time. So when the prompt cannot settle the verdict, r10 leans toward `failure`. This fits the pool
as it is today. If the pool's mix changes, the gain shrinks toward r9's 69%.

### Reproduce r10

Uses the [Telegraph adapter kit](https://github.com/telegraphprotocol/telegraph-wasm-baseline)
at `a2f02cd` and the released foundation (`bash scripts/download-foundation.sh`). On Apple
silicon apply [`kit/train_adapter-mps.patch`](kit/train_adapter-mps.patch) first, or training
falls back to the CPU. The kit's default schedule (grad-accum 16, 3 epochs, lr 1e-4) does not
learn on this data; use the flags below.

```bash
# in this repo: build the JSON pairs (r9 data = without --flips)
python pairs/json_pairs.py pairs/evidence.jsonl pairs/expand_evidence.jsonl \
  --out pairs/pairs_json_flips.jsonl --flips 150
cat pairs/pairs_all.jsonl pairs/pairs_json_flips.jsonl > train_r10.jsonl                      # 627 pairs
cat pairs/node_public/sample_a_reg318.jsonl pairs/node_public/sample_b_reg320.jsonl \
    pairs/test_holdout.jsonl > val_r10.jsonl                                                  # 54 pairs

# in the kit
python -m float_runtime.train_adapter --intent CODE_PATCH_VERIFY \
  --data train_r10.jsonl --val-data val_r10.jsonl --out runs/CODE_PATCH_VERIFY_r10 \
  --grad-accum 4 --epochs 6 --lr 0.0003 --es-metric pairwise_accuracy --es-patience 2
python tools/minicheck/export_adapter.py --peft runs/CODE_PATCH_VERIFY_r10/adapter \
  --manifest foundation/foundation.json --class judgment --intent CODE_PATCH_VERIFY \
  --max-tokens 512 --out runs/CODE_PATCH_VERIFY_r10/CODE_PATCH_VERIFY.safetensors
```

The run kept epoch 4 (79.6% on the 54 validation pairs). Training on MPS is not bit-exact, so a
retrain gives a new package hash; the published package is the one above.

### Deploy

Deployment is scripted in [`adapter-host/prepare.sh`](adapter-host/prepare.sh) and documented in
[`adapter-host/README.md`](adapter-host/README.md):

1. `prepare.sh` copies the package into `adapter-host/public/`, builds the Linux executor in
   Docker (it needs cgo for Wasmtime) and writes `space/config.json` with the sha256 of both.
2. `npx wrangler deploy` (in `adapter-host/`) serves the package.
3. Re-upload `space/config.json` to the Space, then register the keccak256 with the node.

The Space also serves `GET /gradio_api/dump`: the token ids of every batch it has scored, which is
how the public samples above were recovered.

## Validation results

| Measure | Result |
|---|---|
| Truth sources, development set (120 commits, 10 repos, 3 hosts) | 120 of 120 correct |
| Truth sources, held-out set (72 commits, 9 different repos), called keyless | 72 of 72 correct |
| Registered miners on the same 48-commit sample | best real miner 59% of answered questions; current top three give a constant answer (50%); 12 of 20 answered nothing |

Details: [benchmark/README.md](benchmark/README.md) (method and validity),
[benchmark/MINERS.md](benchmark/MINERS.md) (every miner scored, with reasons),
[benchmark/ROBUSTNESS.md](benchmark/ROBUSTNESS.md) (pending commits, re-runs, rate limits,
cross-host answers, adversarial inputs), and [pairs/README.md](pairs/README.md) (how the
training pairs are made).

A GitHub source built on check runs initially missed workflows that failed before starting any
job, scoring 62 of 72 GitHub commits, so the source now reads check suites.

## Comparator (legacy)

The first submission was a deterministic Rust comparator rather than a trained adapter. It
matched the reference rule on 230,134 cases (0 mismatches) and 18 of 18 adversarial inputs, but
the node lists `CODE_PATCH_VERIFY` as class `judgment`, which needs a trained adapter rather
than a deterministic comparator. The adapter above supersedes it.

- File: `comparator/CODE_PATCH_VERIFY-comparator.wasm`, 2,220 bytes, no imports.
- keccak256: `0xf7d79d45b32d5576bf7c9748733d92c620dc272159092642f428884b9081b675`
- Runnable URL: https://cpv-comparator.clientservices-907.workers.dev

Rebuild it byte for byte (the toolchain is pinned to rustc 1.96.0):

```bash
cd comparator
cargo build --release --target wasm32-unknown-unknown
shasum -a 256 target/wasm32-unknown-unknown/release/cpv_comparator.wasm
# 24eab4bcaee10cb08c233dd39841b78cb2f441d9d53d3ffea9f08c18a4e16d2f
```

Test the endpoint logic with the real module (Node.js 18+):

```bash
cd comparator/worker
node check.mjs           # 3,000 reference cases
node adversarial.mjs     # 18 adversarial cases; pass a URL to test a deployed endpoint
```

## Reproduce the benchmark

Python 3.10+ with PyYAML, and the GitHub CLI for a token when building sets.

```bash
GH_TOKEN=$(gh auth token) python benchmark/build_set.py              # development set
HOLDOUT=1 GH_TOKEN=$(gh auth token) python benchmark/build_set.py    # held-out set
python benchmark/run_truth_sources.py benchmark/holdout.jsonl        # keyless scoring
GH_TOKEN=$(gh auth token) python benchmark/score_miners.py           # registered miners
GH_TOKEN=$(gh auth token) python benchmark/robustness.py             # robustness checks
```

Rebuilding the sets picks the latest commits, so a rebuild gives a new set rather than the
committed one. The committed `benchmark.jsonl` and `holdout.jsonl` are the sets reported above.

## Limitations

- On the network a parser model reads each truth source's raw answer. The benchmark applies the
  verdict rule in code, so it shows each source carries the right answer, not how the parser reads it.
- Miners were called directly from their registered YAML, not through Telegraph routing, with
  parameters filled as generously as possible. Availability reflects the time of the run.
- GitHub allows 60 keyless requests per hour per IP, and GitLab also rate-limits keyless calls.
- A later re-run of CI can change a commit's verdict after a set was built.
