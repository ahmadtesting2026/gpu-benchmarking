#!/usr/bin/env bash
# [VM] Start the pinned vLLM server for one model config, bound to 127.0.0.1:8000.
#   ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml --check   # verify image digest + flags, print command; no GPU load
#   ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml           # download weights (pinned revision) and start
#   ops/scripts/serve_model.sh configs/models/qwen3.5-9b.yaml --stop    # stop the container, mark model_stopped
set -euo pipefail
cd "$(dirname "$0")/../.."
CFG="${1:?model config yaml}"; MODE="${2:-start}"
PY=.venv/bin/python
WEIGHTS_ROOT="${WEIGHTS_ROOT:-$HOME/weights}"
SESSION="${SESSION_DIR:-results/session}"
eval "$($PY - "$CFG" <<'PYEOF'
import shlex, sys, yaml
m = yaml.safe_load(open(sys.argv[1]))
s = m["serving"]
print(f"ID={shlex.quote(m['id'])}")
print(f"REPO={shlex.quote(m['hf_repo'])}")
print(f"REV={shlex.quote(m['revision'])}")
print(f"NAME={shlex.quote(m['served_model_name'])}")
print(f"IMAGE={shlex.quote(s['image'])}")
print(f"DIGEST={shlex.quote(s['image_amd64_digest'])}")
print(f"MAXLEN={int(s['max_model_len'])}")
print("ARGS=(" + " ".join(shlex.quote(a) for a in s["args"]) + ")")
print("ALLOW=(" + " ".join(shlex.quote(a) for a in m["weights"]["allow_patterns"]) + ")")
PYEOF
)"
CNAME="vllm-$ID"
IMG_REF="${IMAGE%%:*}@${DIGEST}"
WDIR="$WEIGHTS_ROOT/$ID-$REV"

if [[ "$MODE" == "--stop" ]]; then
  docker stop "$CNAME" && docker rm "$CNAME" || true
  .venv/bin/cbench hosting mark model_stopped --model "$ID"
  exit 0
fi

echo "== image: $IMG_REF"
docker pull "$IMG_REF"
GOT=$(docker image inspect "$IMG_REF" --format '{{join .RepoDigests " "}}')
[[ "$GOT" == *"$DIGEST"* ]] || { echo "digest mismatch: $GOT"; exit 1; }

CMD=(docker run -d --name "$CNAME" --gpus all --ipc=host -p 127.0.0.1:8000:8000
     -v "$WDIR:/model:ro" -e HF_HUB_OFFLINE=1 "$IMG_REF"
     --model /model --served-model-name "$NAME" --max-model-len "$MAXLEN" --host 0.0.0.0 --port 8000 "${ARGS[@]}")

if [[ "$MODE" == "--check" ]]; then
  echo "== checking every serve flag exists in this vLLM build"
  # --gpus all is required: without it vLLM cannot import its compiled extension and even --help crashes
  HELP=$(docker run --rm --gpus all --entrypoint vllm "$IMG_REF" serve --help=all 2>&1 || true)
  ok=1
  for a in "${ARGS[@]}"; do f="${a%%=*}"; grep -q -- "$f" <<<"$HELP" || { echo "MISSING FLAG: $f"; ok=0; }; done
  docker run --rm --gpus all --entrypoint python3 "$IMG_REF" -c "import vllm, importlib.metadata as m; print('vllm', vllm.__version__); print('mistral_common', m.version('mistral_common'))" || true
  echo "== command:"; printf '%q ' "${CMD[@]}"; echo
  [[ $ok == 1 ]] && echo "flags OK" || { echo "flag check FAILED"; exit 1; }
  exit 0
fi

if [[ ! -f "$WDIR/.complete" ]]; then
  .venv/bin/cbench hosting mark weights_download_start --model "$ID"
  INC=(); for a in "${ALLOW[@]}"; do INC+=(--include "$a"); done   # one --include per pattern (extra args after one flag are treated as filenames)
  .venv/bin/hf download "$REPO" --revision "$REV" --local-dir "$WDIR" "${INC[@]}"
  # Verify the download before declaring it complete: config (or Mistral params) and at least one weight file.
  { [[ -f "$WDIR/config.json" || -f "$WDIR/params.json" ]] && ls "$WDIR"/*.safetensors >/dev/null 2>&1; } \
    || { echo "weights download incomplete: no config.json/params.json or no *.safetensors in $WDIR"; exit 1; }
  touch "$WDIR/.complete"
  .venv/bin/cbench hosting mark weights_download_end --model "$ID"
  .venv/bin/cbench storage-snapshot "after_weights_$ID"
fi
.venv/bin/cbench hosting mark model_launch --model "$ID"
docker rm -f "$CNAME" >/dev/null 2>&1 || true
"${CMD[@]}"
echo "waiting for http://127.0.0.1:8000/v1/models ..."
for i in $(seq 1 180); do
  if curl -sf http://127.0.0.1:8000/v1/models >/dev/null; then
    .venv/bin/cbench hosting mark endpoint_ready --model "$ID"
    docker logs "$CNAME" 2>&1 | grep -iE "dtype|kv cache|quantiz|max_model_len" | head -20 > "$SESSION/server_${ID}_precision.log" || true
    docker logs "$CNAME" 2>&1 | grep -iE "weights took|loading model|model loading|GPU KV cache size|Maximum concurrency|Memory profiling|compil|graph|Available KV|took [0-9.]+ s" | head -40 > "$SESSION/server_${ID}_load.log" || true
    .venv/bin/cbench storage-snapshot "after_launch_$ID"
    echo "endpoint ready; precision lines in $SESSION/server_${ID}_precision.log, load timing lines in $SESSION/server_${ID}_load.log"; exit 0
  fi
  docker ps -q -f name="$CNAME" | grep -q . || { echo "container exited:"; docker logs --tail 80 "$CNAME"; exit 1; }
  sleep 5
done
echo "timed out waiting for the endpoint"; docker logs --tail 80 "$CNAME"; exit 1
