#!/bin/bash
# Gap recovery study: one arm per argument, file jobs through POST /batch.
# Throwaway container, no published port, own network and model volume (the phase5 pattern).
# subgen-next and its volume are never touched; only its compose file is READ for the settings.
#   run_study.sh v50=ref gaprec=cand
# Env: WORK (default ~/study-gaprec, holds media/ and out/), CAND_IMAGE, ARM_EXTRA_ENV (file of
# extra KEY=VALUE lines added to the candidate arm, e.g. GAP_* tunables).
set -uo pipefail
WORK=${WORK:-$HOME/study-gaprec}
MEDIA=$WORK/media
OUT=$WORK/out
NET=subgen-study-net
VOL=subgen-study-models
NAME=subgen-study
TOOLS=dspilot-deps-subgen-upstream:f1b7959
REF=ghcr.io/coaxk/subarr-subgen:2026.12.4-r1
CAND=${CAND_IMAGE:-subarr-subgen:dev-2026.12.4-9dbf9b3}
mkdir -p "$OUT"

# The settings subgen-next runs with, minus the ones that only matter to the live stack.
(cd /mnt/c/DockerContainers/subgen-next && docker compose config --format json) | python3 -c '
import json, sys
env = json.load(sys.stdin)["services"]["subgen-next"]["environment"]
keep = ["TZ", "WEBHOOKPORT", "WHISPER_THREADS", "CONCURRENT_TRANSCRIPTIONS", "TRANSCRIBE_DEVICE",
        "WHISPER_MODEL", "MODEL_PATH", "COMPUTE_TYPE", "CUDA_CACHE_PATH", "WHISPER_MAX_CONTEXT",
        "PYTHONUNBUFFERED", "SUBGEN_KWARGS", "SUBGEN_KWARGS_LANG_JA", "TRANSCRIBE_OR_TRANSLATE",
        "DEBUG", "UPDATE", "MONITOR", "CLEAR_VRAM_ON_COMPLETE", "LOG_LEVEL"]
for k in keep:
    v = " ".join(str(env[k]).split()) if k.startswith("SUBGEN_KWARGS") else str(env[k])
    print(f"{k}={v}")
' > "$WORK/arm.env" || { echo "env extraction failed"; exit 1; }
echo "settings: $(cut -d= -f1 "$WORK/arm.env" | tr '\n' ' ')"

docker network inspect $NET >/dev/null 2>&1 || docker network create $NET >/dev/null
docker volume inspect $VOL >/dev/null 2>&1 || docker volume create $VOL >/dev/null

api() { # method path -> body on stdout, via a tools container on the study network
  docker run --rm --network $NET --user 1000:1000 $TOOLS python -c '
import sys, urllib.request
req = urllib.request.Request("http://subgen-study:9000" + sys.argv[2], method=sys.argv[1])
try:
    print(urllib.request.urlopen(req, timeout=600).read().decode())
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode()); sys.exit(1)
' "$1" "$2"
}

run_arm() {
  local arm=$1 image=$2 envfile=$WORK/$1.env
  cp "$WORK/arm.env" "$envfile"
  if [ "$3" = cand ]; then
    echo "GAP_RECOVERY=1" >> "$envfile"
    [ -n "${ARM_EXTRA_ENV:-}" ] && cat "$ARM_EXTRA_ENV" >> "$envfile"
  fi
  if ls "$OUT/$arm"/*/*.srt >/dev/null 2>&1; then echo "$arm: output exists, refusing to overwrite"; return 1; fi
  if find "$MEDIA" -name '*.srt' | grep -q .; then echo "$arm: stray .srt under media, clear it first"; return 1; fi
  echo "=== $arm ($image) start $(date '+%F %T')"
  docker rm -f $NAME >/dev/null 2>&1
  docker run -d --name $NAME --network $NET --gpus 1 --device /dev/dxg:/dev/dxg \
    --cpus 2 --memory 8g --env-file "$envfile" -v $VOL:/subgen/models -v "$MEDIA":/media \
    "$image" >/dev/null || { echo "$arm: container did not start"; return 1; }
  local up=0
  for i in $(seq 1 180); do
    if api GET /status >/dev/null 2>&1; then up=1; echo "server up after $((i * 5)) s"; break; fi
    sleep 5
  done
  [ $up = 1 ] || { docker logs --tail 40 $NAME; docker rm -f $NAME >/dev/null; return 1; }
  api GET /queue > "$OUT/$arm.queue.json"
  api POST "/batch?directory=/media&bypass_skip=true&task=translate" | tee "$OUT/$arm.batch.json"
  # wait for the queue to drain: idle with nothing queued or processing, seen twice in a row
  local idle=0
  while [ $idle -lt 2 ]; do
    sleep 30
    q=$(api GET /queue) || { echo "$arm: /queue unreachable"; break; }
    if echo "$q" | python3 -c 'import json,sys; q=json.load(sys.stdin); sys.exit(0 if q["idle"] and not q["queued_count"] and not q["processing_count"] else 1)'; then
      idle=$((idle + 1))
    else
      idle=0
    fi
  done
  docker logs $NAME > "$OUT/$arm.container.log" 2>&1
  echo "$arm image id: $(docker inspect -f '{{.Image}}' $NAME)" | tee "$OUT/$arm.image.txt"
  docker rm -f $NAME >/dev/null
  # move every SRT the arm wrote out of the media tree, keeping the subfolder
  (cd "$MEDIA" && find . -name '*.srt' -print0 | while IFS= read -r -d '' f; do
     mkdir -p "$OUT/$arm/$(dirname "$f")"; mv "$f" "$OUT/$arm/$f"; done)
  echo "=== $arm end $(date '+%F %T') srt=$(find "$OUT/$arm" -name '*.srt' | wc -l)"
}

for spec in "$@"; do
  arm=${spec%%=*}; kind=${spec##*=}
  if [ "$kind" = ref ]; then img=$REF; else img=$CAND; fi
  run_arm "$arm" "$img" "$kind" || { echo "STOPPED at $arm"; exit 1; }
done
echo "ALL ARMS DONE $(date '+%F %T')"
