#!/bin/bash
# Background setup jobs for the VERITAS SWE-bench Lite study (run inside WSL Ubuntu).
# Usage: setup_jobs.sh sync|dl|pull
set -u
export PATH="$HOME/.local/bin:$PATH"
LOG="$HOME/veritas-logs"
REPO=/mnt/d/2110001/VERITAS
mkdir -p "$LOG" "$HOME/models"

case "$1" in
  sync)
    cd "$REPO"
    export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/veritas" UV_LINK_MODE=copy UV_HTTP_TIMEOUT=120
    for attempt in 1 2 3 4 5; do
      uv sync --extra dev --extra gpu --extra data && { echo SYNC_OK; break; }
      echo "sync attempt $attempt failed"; sleep 30
    done
    "$UV_PROJECT_ENVIRONMENT/bin/python" -c "import torch,transformers,bitsandbytes;print(torch.__version__, torch.version.cuda, torch.cuda.is_available(), torch.cuda.get_device_capability(), transformers.__version__, bitsandbytes.__version__)"
    ;;
  dl)
    # Pinned revisions (verified against the Hugging Face API on 2026-11-21).
    for spec in "Lego-X/SWE-Lego-Qwen3-8B 00f37992485b78e9579a2674161d512781aee21e SWE-Lego-Qwen3-8B" \
                "Qwen/Qwen2.5-Coder-14B-Instruct aedcc2d42b622764e023cf882b6652e646b95671 Qwen2.5-Coder-14B-Instruct"; do
      set -- $spec
      for attempt in 1 2 3 4 5; do
        uvx --from huggingface_hub hf download "$1" --revision "$2" --local-dir "$HOME/models/$3" \
          && { echo "DL_OK $1"; break; }
        echo "download attempt $attempt of $1 failed"; sleep 60
      done
    done
    ;;
  dl3)
    # Actor 3 (cross-label only): the base SWE-Lego was fine-tuned from (SWE-Lego model card).
    for attempt in 1 2 3 4 5; do
      HF_HUB_DISABLE_XET=1 timeout 3600 uvx --from huggingface_hub hf download Qwen/Qwen3-8B --revision b968826d9c46dd6066d109eabc6255188de91218 \
        --local-dir "$HOME/models/Qwen3-8B" && { echo "DL_OK Qwen/Qwen3-8B"; break; }
      echo "download attempt $attempt failed"; sleep 60
    done
    ;;
  pull)
    # Pull every task image; on Docker Hub rate limits (429) wait 30 min, retry the missing ones.
    cd "$REPO"
    for round in $(seq 1 40); do
      docker images --format '{{.Repository}}:{{.Tag}}' | sort > "$LOG/have.txt"
      sort images.txt | comm -23 - "$LOG/have.txt" > "$LOG/missing.txt"
      n=$(wc -l < "$LOG/missing.txt")
      echo "$(date) round=$round missing=$n"
      if [ "$n" -eq 0 ]; then echo ALL_PULLED; exit 0; fi
      xargs -P4 -n1 docker pull -q < "$LOG/missing.txt" 2>&1 | grep -c "429" | sed 's/^/rate_limited=/'
      sleep 1800
    done
    ;;
esac
