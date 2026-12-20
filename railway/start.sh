#!/bin/sh
# Fetch the foundation (official release) and the adapter package + executor (our Worker), each
# checked by sha256 before use, then run the executor on Railway's $PORT. Files live on the volume
# at $DATA, so a restart reuses them instead of downloading 1.7 GB again.
set -eu
D=${DATA:-/data}
REL=https://github.com/telegraphprotocol/telegraph-foundation/releases/download/minicheck-deberta-v3-large-512-with-ref-v1
FOUNDATION_SHA256=ec915083f2861de46875bfafee1a9c93070d81d71a91cb22689a4adb4705b726
ENGINE_SHA256=7927d9c857e575ac21b3f2a7b6d5b2fa0d1af8f2c8dd68ef75078ff56ef9a5e8
cfg() { grep -o "\"$1\": *\"[^\"]*\"" /app/config.json | cut -d'"' -f4; }
BASE=$(cfg base_url); PKG_SHA=$(cfg adapter_sha256); EXE_SHA=$(cfg executor_sha256)

fetch() {  # url sha256 name: download unless a copy with that sha256 is already there
  if [ -f "$D/$3" ] && echo "$2  $D/$3" | sha256sum -c --status; then return; fi
  echo "fetching $3"
  curl -fsSL --retry 3 -A cpv-evaluator/1.0 -o "$D/$3.part" "$1"
  echo "$2  $D/$3.part" | sha256sum -c --status || { echo "sha256 mismatch for $1"; rm -f "$D/$3.part"; exit 1; }
  mv "$D/$3.part" "$D/$3"
}

mkdir -p "$D"
fetch "$REL/foundation.json" "$FOUNDATION_SHA256" foundation.json
fetch "$REL/foundation.onnx" d59b85650bd3a31f4b29e6c23693336bd5a30674dc6431ea86905b9274b4f46f foundation.onnx
fetch "$REL/foundation.onnx.data" fe6cc0ab8bd5edf2c83537f8578131bddb83376af55c04e84c50ca82c6ad761f foundation.onnx.data
fetch "$REL/head.safetensors" 23ce7d5588acea643b4bb7f2f2aae0dd5821b1f219ceb4807793d931728c9aff head.safetensors
fetch "$REL/foundation_engine.wasm" "$ENGINE_SHA256" foundation_engine.wasm
fetch "$BASE/CODE_PATCH_VERIFY.safetensors" "$PKG_SHA" CODE_PATCH_VERIFY.safetensors
fetch "$BASE/adapterexec-linux-amd64.gz" "$EXE_SHA" adapterexec.gz
gunzip -c "$D/adapterexec.gz" > "$D/adapterexec" && chmod +x "$D/adapterexec"

export FOUNDATION_MODEL_PATH="$D/foundation.json" FOUNDATION_MODEL_HASH="$FOUNDATION_SHA256" \
       FOUNDATION_MODEL_VERSION=minicheck-deberta-v3-large \
       FOUNDATION_ENGINE_WASM_PATH="$D/foundation_engine.wasm" FOUNDATION_ENGINE_WASM_HASH="$ENGINE_SHA256" \
       FOUNDATION_LANES="${FOUNDATION_LANES:-4}"  # items scored in parallel; same bits, ~3x faster at 4
# POST any path = score a batch (the runnable URL); GET = the recorded batches (health check)
exec "$D/adapterexec" --package "$D/CODE_PATCH_VERIFY.safetensors" --listen "0.0.0.0:${PORT:-8080}" \
     --dump "$D/dump.jsonl"
