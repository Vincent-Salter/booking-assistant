#!/usr/bin/env bash
# Sends the project (and, when you name one, the model) from this Mac to the server, then restarts the demo.
#
#   deploy/deploy.sh ubuntu@SERVER_IP --setup path/to/model.gguf    the first time: also prepares the server
#   deploy/deploy.sh ubuntu@SERVER_IP path/to/model.gguf             a new model, and any code changes
#   deploy/deploy.sh ubuntu@SERVER_IP                                code changes only
#
# Log in as root, or as a user with passwordless sudo (OVH and most clouds give you 'ubuntu' or 'debian').
# Run it from anywhere; it finds the project from its own location.
set -euo pipefail

usage() { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
[ $# -ge 1 ] || usage
SERVER="$1"; shift
SETUP=0; MODEL=""
for arg in "$@"; do
  case "$arg" in
    --setup) SETUP=1 ;;
    *.gguf) MODEL="$arg" ;;
    *) usage ;;
  esac
done
[ -z "$MODEL" ] || [ -f "$MODEL" ] || { echo "No such file: $MODEL"; exit 1; }
HERE="$(cd "$(dirname "$0")/.." && pwd)"
step() { printf '\n==> %s\n' "$*"; }
# Not root: every command on the server goes through sudo, and so does rsync's end of the copy.
if [ "${SERVER%%@*}" = root ]; then AS=""; RSYNC_PATH="rsync"; else AS="sudo -n"; RSYNC_PATH="sudo -n rsync"; fi
run() { ssh "$SERVER" "$AS bash -c $(printf '%q' "$1")"; }

step "Checking the server answers"
ssh -o ConnectTimeout=10 "$SERVER" true
[ -z "$AS" ] || ssh "$SERVER" 'sudo -n true' || { echo "$SERVER can't use sudo without a password. Log in as root instead."; exit 1; }
run 'command -v rsync >/dev/null || (apt-get update -q && apt-get install -yq rsync)'

step "Copying the project"
# Only what the website needs. Never the Python environment, the downloaded models, the training material or
# anyone's conversations: none of it is needed there, and some of it is private to this Mac.
rsync -az --delete --rsync-path="$RSYNC_PATH" \
  --exclude='.git/' --exclude='.venv/' --exclude='models/' --exclude='drafts/' --exclude='conversations/' \
  --exclude='good_conversations/' --exclude='adapter*/' --exclude='tune_data/' --exclude='fused/' \
  --exclude='*.gguf' --exclude='*.safetensors' --exclude='practice-diary/' --exclude='test-diary/' \
  --exclude='demo-diary/' --exclude='clinic_server/data/' --exclude='__pycache__/' --exclude='.DS_Store' \
  "$HERE/" "$SERVER:/srv/booking-assistant/"
# The Mac's own user number comes across with the files. Make root the owner; the service only needs to read them.
run 'chown -R root:root /srv/booking-assistant && chmod -R u+rwX,go+rX,go-w /srv/booking-assistant'

if [ -n "$MODEL" ]; then
  step "Copying the model ($(du -h "$MODEL" | cut -f1)). This is the slow part"
  run 'mkdir -p /srv/models'
  # Copy to a temporary name first, so a broken connection never leaves half a model where the server expects one.
  rsync --partial --progress --rsync-path="$RSYNC_PATH" "$MODEL" "$SERVER:/srv/models/assistant.gguf.part"
  run 'chown root:root /srv/models/assistant.gguf.part && chmod 644 /srv/models/assistant.gguf.part && mv /srv/models/assistant.gguf.part /srv/models/assistant.gguf'
fi

if [ "$SETUP" = 1 ]; then
  step "Preparing the server (about 10 minutes the first time: llama.cpp is compiled there)"
  run 'bash /srv/booking-assistant/deploy/setup_server.sh'
else
  step "Restarting"
  if [ -n "$MODEL" ]; then run 'systemctl restart llama-server'; fi
  run 'systemctl restart booking-web'
fi

step "Waiting for the demo to answer (loading the model can take a minute)"
for _ in $(seq 1 40); do
  if ssh "$SERVER" 'curl -sf http://127.0.0.1:8000/api/health' 2>/dev/null; then echo; echo "It's up."; exit 0; fi
  sleep 5
done
echo "No answer after a few minutes. Look at:  ssh $SERVER 'journalctl -u llama-server -u booking-web -n 50'"
exit 1
