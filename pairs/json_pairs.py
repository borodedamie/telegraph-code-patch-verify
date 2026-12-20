#!/usr/bin/env python3
"""Preference pairs in the eval pool's JSON answer format, built from our CI evidence.

The node's public pairs are mostly JSON answers ({"conclusion","passed","commit","pipeline"}) that
differ in one field. Only some of those differences can be settled from the prompt: the run id, the
commit and the attempt the prompt names. This writes pairs of exactly that kind: the better answer
reports the run the prompt asks about; the worse one names another run, another commit or another
attempt. Both answers carry the same (true) conclusion, so no verdict prior is taught.

--truth adds a reference answer to every pair (the node shows it to the judge since the ec915083
foundation); with a reference the verdict swaps are decidable, so use --fail-share 0.5 with it.

--flips N adds verdict-swap pairs (better = the run's real conclusion, worse = the opposite),
sampled --fail-share failure. Those do teach a prior, on purpose: see the main README.

    python pairs/json_pairs.py pairs/evidence.jsonl pairs/expand_evidence.jsonl --out pairs/pairs_json.jsonl
    python pairs/json_pairs.py pairs/evidence.jsonl pairs/expand_evidence.jsonl --out pairs/pairs_json_flips.jsonl --flips 150
"""
import argparse, json, random, re

TEMPLATES = [
    'Did the CI checks pass for commit {s8} of {repo}? Pipeline: {url}',
    'Did the "{wf}" workflow pass for this patch? Repository {repo}, commit {s10} ("{msg}"), run {rid} attempt 1.',
    'Mechanical check for {repo}: commit {s10}, "{msg}". What was the conclusion of Actions run {rid}?',
    'For a historical release audit, establish the check outcome of {url}, attempt 1. It belongs to {repo}: {wf}, "{msg}". Include the commit SHA and pipeline URL. Revision: {sha}.',
    'Patch-verification request for {repo}: "{msg}"; {wf} run {url}/attempts/1. Did that run pass? Preserve the exact conclusion and identify the tested commit and pipeline. Revision: {sha}.',
    'What result did {wf} record for {repo}, "{msg}", at {url}/attempts/1? Include the CI conclusion, boolean passed, commit SHA and pipeline URL. Revision: {sha}.',
    'I am auditing {repo} change "{msg}". Read attempt 1 of {url}, workflow {wf}, and report whether its checks passed together with the checked SHA and pipeline. Revision: {sha}.',
    'pass or fail? {repo} {s8}, {wf} run {rid}',
]


def answer(c, sha, pipe):
    return json.dumps({"conclusion": c, "passed": c == "success", "commit": sha, "pipeline": pipe},
                      separators=(",", ":"))


def reference(repo, wf, url, sha, c):
    return f'{repo} commit {sha}: workflow "{wf}", run {url} (attempt 1), concluded {c}.'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("evidence", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--per-commit", type=int, default=2)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--flips", type=int, default=0,
                    help="also write N verdict-flip pairs (better = the run's real conclusion, worse = the opposite)")
    ap.add_argument("--truth", action="store_true",
                    help="give every pair a reference answer (`truth`): the run's real result in words, "
                         "as the node shows the judge since the ec915083 foundation")
    ap.add_argument("--fail-share", type=float, default=0.6,
                    help="share of flip pairs whose real conclusion is failure (the pool's mix: 9 of 15 seen)")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    rows = [json.loads(l) for f in a.evidence for l in open(f) if l.strip()]
    gh = [r for r in rows if r["provider"] == "github"]
    by_repo = {}
    for r in gh:
        for w in r["workflows"]:
            by_repo.setdefault(r["repo"], []).append((r["sha"], w["url"]))
    out, seen = [], set()
    for r in gh:
        wfs = [w for w in r["workflows"] if w["conclusion"] in ("success", "failure") and "/runs/" in w["url"]]
        rnd.shuffle(wfs)
        for w in wfs[: a.per_commit]:
            url, sha, c = w["url"], r["sha"], w["conclusion"]
            rid = url.rsplit("/", 1)[1]
            t = rnd.choice(TEMPLATES)
            msg = (r.get("message") or "update").splitlines()[0][:90].replace('"', "'")
            prompt = t.format(repo=r["repo"], sha=sha, s8=sha[:8], s10=sha[:10], url=url, rid=rid, wf=w["name"], msg=msg)
            attempts = "/attempts/1" in t or "attempt 1" in t and rnd.random() < 0.5
            pipe = url + "/attempts/1" if attempts else url
            others = [(s, u) for s, u in by_repo[r["repo"]] if s != sha and u != url]
            kind = rnd.choices(["run", "commit", "attempt"], [0.5, 0.35, 0.15 if attempts else 0])[0]
            if kind == "run" or not others and kind == "commit":
                if others:
                    bad_id = rnd.choice(others)[1].rsplit("/", 1)[1]
                else:  # a nearby id that is not this run
                    bad_id = str(int(rid) + rnd.choice([-1, 1]) * rnd.randint(1_000, 9_000_000))
                bad = answer(c, sha, pipe.replace(f"/runs/{rid}", f"/runs/{bad_id}"))
            elif kind == "commit":
                bad = answer(c, rnd.choice(others)[0], pipe)
            else:
                bad = answer(c, sha, url + "/attempts/2")
            good = answer(c, sha, pipe)
            if prompt in seen or bad == good:
                continue
            seen.add(prompt)
            row = {"prompt": prompt, "chosen": good, "rejected": bad,
                   "provenance": {"source_url": url, "mutation": kind}}
            if a.truth:
                row["truth"] = reference(r["repo"], w["name"], url, sha, c)
            out.append(row)
    if a.flips:
        # ponytail: the prompt cannot settle these; they teach the pool's verdict prior, measured on 15 public pairs
        runs = [(r, w) for r in gh for w in r["workflows"]
                if w["conclusion"] in ("success", "failure") and "/runs/" in w["url"]]
        fails = [x for x in runs if x[1]["conclusion"] == "failure"]
        oks = [x for x in runs if x[1]["conclusion"] == "success"]
        rnd.shuffle(fails); rnd.shuffle(oks)
        nf = min(len(fails), round(a.flips * a.fail_share))
        for r, w in fails[:nf] + oks[: round(nf * (1 - a.fail_share) / a.fail_share)]:
            url, sha, c = w["url"], r["sha"], w["conclusion"]
            rid = url.rsplit("/", 1)[1]
            msg = (r.get("message") or "update").splitlines()[0][:90].replace('"', "'")
            prompt = rnd.choice(TEMPLATES).format(repo=r["repo"], sha=sha, s8=sha[:8], s10=sha[:10], url=url, rid=rid, wf=w["name"], msg=msg)
            if prompt in seen:
                continue
            seen.add(prompt)
            other = "success" if c == "failure" else "failure"
            row = {"prompt": prompt, "chosen": answer(c, sha, url), "rejected": answer(other, sha, url),
                   "provenance": {"source_url": url, "mutation": "flip"}}
            if a.truth:
                row["truth"] = reference(r["repo"], w["name"], url, sha, c)
            out.append(row)
    with open(a.out, "w") as f:
        for o in out:
            f.write(json.dumps(o) + "\n")
    print(f"wrote {len(out)} pairs to {a.out}")


if __name__ == "__main__":
    main()
