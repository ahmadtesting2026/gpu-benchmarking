#!/usr/bin/env bash
# [VM] OPTIONAL: official SAFIM execution backend (ExecEval) for G04-G07.
#   ops/scripts/execeval.sh build   # ~15-30 min of billed VM time; image is x86-only and several GB
#   ops/scripts/execeval.sh start   # serves on 127.0.0.1:5000 (not exposed)
#   ops/scripts/execeval.sh stop
# Then pass --extra-config configs/grading.execeval.yaml (contains grading.safim_execeval_url).
# Note: ExecEval's own Dockerfile downloads the *latest* JDK and unpinned apt packages, so the
# image is not byte-reproducible; record `docker image inspect exec-eval:1.0 --format '{{.Id}}'` in the run notes.
set -euo pipefail
cd "$(dirname "$0")/../.."
H="${HARNESS_ROOT:-$HOME/harness}"; COMMIT=dd693865a99bd32448c1ff0c40922951d940a0cd
case "${1:-}" in
  build)
    [ -d "$H/ExecEval/.git" ] || git clone --filter=blob:none https://github.com/ntunlp/ExecEval "$H/ExecEval"
    git -C "$H/ExecEval" fetch --depth 1 origin "$COMMIT" && git -C "$H/ExecEval" checkout -q "$COMMIT"
    docker build -t exec-eval:1.0 "$H/ExecEval"
    docker image inspect exec-eval:1.0 --format '{{.Id}}' | tee results/session/execeval_image_id.txt
    printf 'grading:\n  safim_execeval_url: http://127.0.0.1:5000\n  safim_harness_dir: %s/safim\n' "$H" > configs/grading.execeval.yaml ;;
  start)
    docker rm -f execeval >/dev/null 2>&1 || true
    docker run -d --name execeval --privileged -p 127.0.0.1:5000:5000 -e NUM_WORKERS=2 exec-eval:1.0
    for i in $(seq 1 30); do curl -sf http://127.0.0.1:5000/api/all_runtimes >/dev/null && { echo "ExecEval up"; exit 0; }; sleep 2; done
    docker logs --tail 40 execeval; exit 1 ;;
  stop) docker rm -f execeval ;;
  *) echo "usage: $0 build|start|stop"; exit 2 ;;
esac
