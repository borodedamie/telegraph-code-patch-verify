# Question pairs for CODE_PATCH_VERIFY_GENERAL

57 preference pairs for the judgment intent `CODE_PATCH_VERIFY_GENERAL`, built from the
development set in `../benchmark/benchmark.jsonl`. The held-out set is not used, so it can test
an evaluator adapter later.

## How they are made

1. `collect_evidence.py` fetches the CI record behind each development commit: GitHub workflow
   runs and jobs, GitLab pipeline jobs, Codeberg status contexts. Output: `evidence.jsonl`.
2. Commits whose record changed after the benchmark was built (re-runs, later workflows) are left out.
3. Two kinds of question:
   - **Interpretation** (`draft_interpretation.yaml`, 30 pairs): the prompt includes the CI record.
     The better answer reads it correctly. The worse answer misreads it: counting a workflow that
     failed before starting any job as a pass, treating skipped or manual jobs as failures,
     treating an allowed failure as a red pipeline, or reading a re-run as a hidden failure.
   - **Plain** (`draft_plain.yaml`, 27 pairs): the prompt names a commit the way a user would.
     The better answer gives the verdict with evidence about that commit. The worse answer repeats
     a failure mode measured in `../benchmark/MINERS.md`: checking another branch, returning
     metadata or a diff, a sandbox exit code, or claiming tests passed when none ran.
4. `rebalance.yaml` and `rebalance_chosen.yaml` adjust wording and length so neither answer
   length nor vocabulary gives the better answer away. `assemble.py` combines everything into
   `pairs.yaml`.

## Checks

The telegraph-wasm-baseline dataset gate passes:

| Check | Result | Limit |
|---|---|---|
| Unique worse answers | 100% | at least 80% |
| Largest single worse answer | 1.8% | at most 2% |
| "Pick the longer answer" | 51.7% | at most 65% |
| Bag-of-words probe without the prompt | 61.3% | at most 65% |
| Held-out leakage | 0% | at most 10% |

No two prompts are 75% similar or more; the pool rejects prompts at 85%.

## Provenance

Every pair's facts come from public CI records, linked in `source_url`. The answers were drafted
with an AI assistant, so rows carry `source_kind: llm`. Change that only for rows a person has
rewritten and checked.

## Reproduce

```bash
GH_TOKEN=$(gh auth token) python pairs/collect_evidence.py
python pairs/assemble.py
python <telegraph-wasm-baseline>/work/pairs.py --intent CODE_PATCH_VERIFY_GENERAL \
  --drafts pairs/pairs.yaml --out pairs/pairs.jsonl --check-gate
```

## JSON pairs (r9, r10)

Most rows in the node's evaluation pool are JSON answers (`{"conclusion","passed","commit","pipeline"}`)
that differ in one field, not prose. [`json_pairs.py`](json_pairs.py) builds pairs in that format
from the GitHub commits in `evidence.jsonl` and `expand_evidence.jsonl`:

- `pairs_json.jsonl` (313 pairs, r9): the better answer names the run, commit and attempt the prompt
  asks about; the worse one names another run (193), another commit (105) or another attempt (15).
  Both answers carry the run's real conclusion.
- `pairs_json_flips.jsonl` (456 pairs, r10): the same, plus 143 verdict swaps (`--flips 150`). The
  better answer is the run's real conclusion and the worse one is the opposite. The prompt does not
  contain the CI record, so these teach a prior: they are sampled 60% failure to match the pool
  (see the main README, "How it got there").

`node_public/` holds the three 15-pair public samples the node sent to our runnable URL for
registrations #318, #320 and #342, better answer first, re-rendered to the node's exact token ids.
`test_holdout.jsonl` is `test_holdout.yaml` as JSONL. Neither is used for training.
