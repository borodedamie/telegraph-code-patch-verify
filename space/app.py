"""CODE_PATCH_VERIFY evaluator executor, as a Hugging Face Gradio Space.

At startup it downloads, and checks by sha256 before use:
  - the shared Foundation Model and engine from the official telegraph-foundation release (hashes pinned below);
  - the adapter package and the kit's executor binary (cmd/adapterexec) from the adapter Worker (config.json).
Then it runs the executor on 127.0.0.1:8088 and forwards every POST to it unchanged. Validators POST the
batch request to the Space URL (the wasmRunnableUrl); GET shows a small status page.
"""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

import gradio as gr
import httpx
from fastapi import Request, Response

try:  # ZeroGPU hardware refuses to start without one @spaces.GPU function; the executor is CPU-only
    import spaces

    @spaces.GPU
    def _unused_gpu_hook():
        pass
except ImportError:
    pass

HERE = Path(__file__).resolve().parent
CFG = json.loads((HERE / "config.json").read_text())
DATA = Path(os.environ.get("CPV_DATA", "/tmp/cpv"))
RELEASE = "https://github.com/telegraphprotocol/telegraph-foundation/releases/download/minicheck-deberta-v3-large-512-with-ref-v1/"
# from the release's SHA256SUMS; the foundation hash is the sha256 of foundation.json (the manifest)
FOUNDATION_SHA256 = "ec915083f2861de46875bfafee1a9c93070d81d71a91cb22689a4adb4705b726"
FOUNDATION_VERSION = "minicheck-deberta-v3-large"
GRAPH_SHA256 = "d59b85650bd3a31f4b29e6c23693336bd5a30674dc6431ea86905b9274b4f46f"
WEIGHTS_SHA256 = "fe6cc0ab8bd5edf2c83537f8578131bddb83376af55c04e84c50ca82c6ad761f"
HEAD_SHA256 = "23ce7d5588acea643b4bb7f2f2aae0dd5821b1f219ceb4807793d931728c9aff"
ENGINE_SHA256 = "7927d9c857e575ac21b3f2a7b6d5b2fa0d1af8f2c8dd68ef75078ff56ef9a5e8"
EXEC = "http://127.0.0.1:8088/"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, want: str, name: str) -> Path:
    """Download url to DATA/name unless a copy with the right sha256 is already there; refuse any other bytes."""
    p = DATA / name
    if p.exists() and sha256(p) == want:
        return p
    part = p.with_suffix(p.suffix + ".part")
    # Cloudflare answers 403 to Python's default "Python-urllib" user agent
    req = urllib.request.Request(url, headers={"User-Agent": "cpv-evaluator-space/1.0"})
    with urllib.request.urlopen(req, timeout=600) as r, open(part, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    got = sha256(part)
    if got != want:
        part.unlink()
        raise SystemExit(f"{url}: sha256 {got}, expected {want}")
    part.rename(p)
    return p


DATA.mkdir(parents=True, exist_ok=True)
# the manifest names the graph, weights and head files, so they must sit together under their release names
manifest = fetch(RELEASE + "foundation.json", FOUNDATION_SHA256, "foundation.json")
fetch(RELEASE + "foundation.onnx", GRAPH_SHA256, "foundation.onnx")
fetch(RELEASE + "foundation.onnx.data", WEIGHTS_SHA256, "foundation.onnx.data")  # 1.7 GB
fetch(RELEASE + "head.safetensors", HEAD_SHA256, "head.safetensors")
engine = fetch(RELEASE + "foundation_engine.wasm", ENGINE_SHA256, "foundation_engine.wasm")
package = fetch(CFG["base_url"] + "/CODE_PATCH_VERIFY.safetensors", CFG["adapter_sha256"], "CODE_PATCH_VERIFY.safetensors")
gz = fetch(CFG["base_url"] + "/adapterexec-linux-amd64.gz", CFG["executor_sha256"], "adapterexec.gz")
binary = DATA / "adapterexec"
with gzip.open(gz, "rb") as src, open(binary, "wb") as dst:
    shutil.copyfileobj(src, dst, 1 << 20)
binary.chmod(0o755)

proc = subprocess.Popen(
    [str(binary), "--package", str(package), "--listen", "127.0.0.1:8088", "--dump", str(DATA / "dump.jsonl")],
    env={**os.environ, "FOUNDATION_MODEL_PATH": str(manifest), "FOUNDATION_MODEL_HASH": FOUNDATION_SHA256,
         "FOUNDATION_MODEL_VERSION": FOUNDATION_VERSION,
         "FOUNDATION_ENGINE_WASM_PATH": str(engine), "FOUNDATION_ENGINE_WASM_HASH": ENGINE_SHA256})
for _ in range(300):  # the executor loads the foundation before it listens
    try:
        httpx.post(EXEC, content=b"{}", timeout=5)
        break
    except httpx.TransportError:
        if proc.poll() is not None:
            raise SystemExit(f"executor exited with {proc.returncode}")
        time.sleep(1)

client = httpx.AsyncClient(timeout=None)  # a full batch takes minutes; the validator sets the budget


async def score(request: Request) -> Response:
    r = await client.post(EXEC, content=await request.body(), headers={"Content-Type": "application/json"})
    return Response(r.content, status_code=r.status_code, media_type="application/json")


with gr.Blocks(title="CODE_PATCH_VERIFY evaluator") as demo:
    gr.Markdown(
        "# CODE_PATCH_VERIFY evaluator executor\n\n"
        "Runs the Telegraph kit's reference executor (`cmd/adapterexec`) on the shared Foundation Model "
        "with the CODE_PATCH_VERIFY adapter. Validators POST batch requests to this Space's URL.\n\n"
        f"- adapter package sha256: `{CFG['adapter_sha256']}`\n"
        f"- foundation sha256: `{FOUNDATION_SHA256}`\n"
        f"- executor running: `{proc.poll() is None}`")

# Launch through Gradio (ZeroGPU only detects @spaces.GPU functions on launch()), then add the batch route.
# Starlette tries routes in order, so these POST routes only catch paths Gradio's own routes do not.
app, _, _ = demo.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)),
                        prevent_thread_lock=True)
async def dump(_: Request) -> Response:
    """The token ids of every batch the executor has scored (the node's public pairs), as JSONL."""
    f = DATA / "dump.jsonl"
    return Response(f.read_bytes() if f.exists() else b"", media_type="application/x-ndjson")


app.add_api_route("/gradio_api/dump", dump, methods=["GET"])
app.add_api_route("/", score, methods=["POST"])
app.add_api_route("/{path:path}", score, methods=["POST"])
demo.block_thread()
