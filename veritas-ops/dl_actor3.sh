#!/bin/bash
# Resume the actor-3 (Qwen3-8B, same base as SWE-Lego) weights (pinned revision) until every shard is present AND its sha256
# matches the LFS hash. Old partial files (written on 2026-11-22 by another huggingface_hub
# version, which appends a random suffix) are renamed so the current version resumes them; the
# hash check catches any partial that was not written sequentially.
set -u
export PATH="$HOME/.local/bin:$PATH" HF_HUB_DISABLE_XET=1 HF_HUB_DOWNLOAD_TIMEOUT=60
M=$HOME/models/Qwen3-8B
D=$M/.cache/huggingface/download
cd "$D"
for f in *.incomplete; do  # NAME.SHA.SUFFIX.incomplete -> NAME.SHA.incomplete
  base=$(echo "$f" | sed -E 's/^(.*\.[0-9a-f]{64})\.[0-9a-f]{8}\.incomplete$/\1.incomplete/')
  if [ "$base" != "$f" ]; then
    [ -e "$base" ] && [ ! -s "$base" ] && rm -f "$base"
    [ -e "$base" ] || { mv "$f" "$base"; echo "renamed $f -> $base"; }
  fi
done
verify() {  # print shards whose sha256 does not match the LFS hash recorded in .metadata
  "$HOME/.venvs/veritas/bin/python" - <<PY
import hashlib, json, os
M = "$M"; D = "$D"
idx = json.load(open(f"{M}/model.safetensors.index.json"))
for f in sorted(set(idx["weight_map"].values())):
    meta = f"{D}/{f}.metadata"
    if not os.path.exists(f"{M}/{f}") or not os.path.exists(meta):
        print("MISSING", f); continue
    etag = open(meta).read().split()[1]
    h = hashlib.sha256()
    with open(f"{M}/{f}", "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 24), b""):
            h.update(chunk)
    print("OK" if h.hexdigest() == etag else "BAD", f)
PY
}
for attempt in $(seq 1 200); do
  missing=$("$HOME/.venvs/veritas/bin/python" -c "
import json, os
idx = json.load(open('$M/model.safetensors.index.json'))
print(len([f for f in set(idx['weight_map'].values()) if not os.path.exists('$M/' + f)]))")
  echo "$(date -Is) attempt=$attempt missing_shards=$missing partial=$(du -sm $D | cut -f1)MB"
  if [ "$missing" -eq 0 ]; then
    report=$(verify); echo "$report"
    if echo "$report" | grep -q "^BAD"; then
      for f in $(echo "$report" | awk '/^BAD/{print $2}'); do rm -f "$M/$f" "$D/$f.metadata"; done
      echo "$(date -Is) removed corrupt shards; downloading them again"; continue
    fi
    echo "$(date -Is) DL_OK actor3 (all shards sha256-verified)"; exit 0
  fi
  timeout 1800 "$HOME/.venvs/veritas/bin/python" -c "
from huggingface_hub import snapshot_download
snapshot_download('Qwen/Qwen3-8B', revision='b968826d9c46dd6066d109eabc6255188de91218',
                  local_dir='$M', allow_patterns=['*.safetensors', 'tokenizer.json'], max_workers=2)
" 2>&1 | tail -2
  sleep 20
done
