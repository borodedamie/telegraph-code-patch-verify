#!/usr/bin/env python3
"""Score a question and two answers on the live evaluator, the way a Telegraph validator does.

    pip install tokenizers
    python3 space/demo.py pairs/node_public/sample_c_reg342.jsonl 7 [URL]

Renders each answer with the node's judgment template, tokenises it with the foundation's pinned
tokenizer (downloaded once from the release, sha256-checked), POSTs both to the runnable URL and
prints both scores. The higher score is the answer the evaluator prefers.
"""
import hashlib, json, struct, sys, urllib.request
from pathlib import Path
from tokenizers import Tokenizer

URL = sys.argv[3] if len(sys.argv) > 3 else "https://borodedamie-cpv-evaluator.hf.space/gradio_api/score"
TOK_URL = "https://github.com/telegraphprotocol/telegraph-foundation/releases/download/minicheck-deberta-v3-large-512-v1/tokenizer.json"
TOK_SHA = "8bfb874b90f3b3ea9481289bf351eef77462f0935f526ea107f53789708cc5d4"
tok_path = Path.home() / ".cache" / "cpv-tokenizer.json"
if not tok_path.exists() or hashlib.sha256(tok_path.read_bytes()).hexdigest() != TOK_SHA:
    tok_path.parent.mkdir(parents=True, exist_ok=True)
    tok_path.write_bytes(urllib.request.urlopen(TOK_URL).read())
    assert hashlib.sha256(tok_path.read_bytes()).hexdigest() == TOK_SHA, "tokenizer sha256 mismatch"
tok = Tokenizer.from_file(str(tok_path))

pair = [json.loads(l) for l in open(sys.argv[1]) if l.strip()][int(sys.argv[2])]
render = lambda a: f"### Task:\n{pair['prompt']}\n\n### Answer:\n{a}"  # the node's RenderForJudgment
batch = [{"tokens": tok.encode(render(pair[k])).ids[:512]} for k in ("chosen", "rejected")]
body = json.dumps({"batch": batch, "foundation_hash": "x", "adapter_hash": "x", "tokenizer_hash": "x"}).encode()
out = json.load(urllib.request.urlopen(urllib.request.Request(URL, body, {"Content-Type": "application/json"}), timeout=600))
s = [struct.unpack("<f", struct.pack("<I", r["score"]))[0] for r in out["results"]]

print("QUESTION:", pair["prompt"], "\n")
print(f"ANSWER A  score {s[0]:+.3f}\n  {pair['chosen']}\n")
print(f"ANSWER B  score {s[1]:+.3f}\n  {pair['rejected']}\n")
print("evaluator prefers:", "A" if s[0] > s[1] else "B")
print("adapter", out.get("adapter_hash", "")[:16], "on foundation", out.get("foundation_hash", "")[:16])
