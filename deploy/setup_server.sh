#!/usr/bin/env bash
# Prepares a fresh Ubuntu 24.04 or Debian 12/13 server to run the demo. Run once, as root, after deploy.sh has copied the project to
# /srv/booking-assistant (deploy.sh --setup does both). Running it again is safe: each step checks what is already done.
#
# Works on Hetzner's ARM servers (CAX) and x86 ones (CX, CPX): 4 CPUs and 8 GB of memory is the size this is tuned for.
set -euo pipefail

DOMAIN="${DOMAIN:-pivix.app}"
NODE_VERSION="v24.24.0"        # Node 24 LTS. The clinic server needs 24 or later, for its built-in SQLite
LLAMA_TAG="b13368"             # one exact llama.cpp release, the same one serving/export_gguf.sh converts with
APP=/srv/booking-assistant

[ "$(id -u)" = 0 ] || { echo "Run this as root."; exit 1; }
[ -f "$APP/web.py" ] || { echo "$APP/web.py is missing. Run deploy.sh first, which copies the project here."; exit 1; }
. /etc/os-release
case "$ID" in ubuntu|debian) ;; *) echo "Warning: written for Ubuntu 24.04 or Debian 12/13, this is $PRETTY_NAME." ;; esac
export DEBIAN_FRONTEND=noninteractive
export NEEDRESTART_MODE=a        # restart updated services without asking
step() { printf '\n==> %s\n' "$*"; }

step "System updates, and automatic security updates from now on"
apt-get update -q
apt-get upgrade -yq
apt-get install -yq unattended-upgrades ufw rsync curl ca-certificates gnupg xz-utils git build-essential cmake \
  libcurl4-openssl-dev python3 python3-jinja2 debian-keyring debian-archive-keyring apt-transport-https
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

step "SSH: keys only, no passwords"
# You logged in with a key to run this, so nothing you need is switched off.
cat > /etc/ssh/sshd_config.d/10-keys-only.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
EOF
systemctl reload ssh || systemctl reload sshd || true

step "Firewall: only SSH and the website"
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp              # HTTP/3, which Caddy offers
ufw --force enable

step "A little swap, so a short burst of memory use slows things down rather than stopping a program"
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

step "A user for the services, with no login and no special rights"
id booking >/dev/null 2>&1 || useradd --system --home-dir /nonexistent --shell /usr/sbin/nologin booking
mkdir -p /srv/models

step "Node.js $NODE_VERSION, checked against the published checksum"
case "$(dpkg --print-architecture)" in
  amd64) NODE_ARCH=x64 ;;
  arm64) NODE_ARCH=arm64 ;;
  *) echo "Unsupported processor: $(dpkg --print-architecture)"; exit 1 ;;
esac
if [ "$(node --version 2>/dev/null || true)" != "$NODE_VERSION" ]; then
  tmp=$(mktemp -d)
  file="node-$NODE_VERSION-linux-$NODE_ARCH.tar.xz"
  curl -fsSL "https://nodejs.org/dist/$NODE_VERSION/SHASUMS256.txt" -o "$tmp/SHASUMS256.txt"
  curl -fsSL "https://nodejs.org/dist/$NODE_VERSION/$file" -o "$tmp/$file"
  # Stop here if the download is not exactly the file nodejs.org published.
  (cd "$tmp" && grep " $file\$" SHASUMS256.txt | sha256sum -c -)
  rm -rf /usr/local/lib/nodejs && mkdir -p /usr/local/lib/nodejs
  tar -xJf "$tmp/$file" -C /usr/local/lib/nodejs --strip-components=1
  ln -sf /usr/local/lib/nodejs/bin/node /usr/local/bin/node
  rm -rf "$tmp"
fi
node -e "require('node:sqlite'); console.log('node', process.version, 'with SQLite: ok')"

step "llama.cpp $LLAMA_TAG, built for this server's own processor"
if [ ! -x /opt/llama.cpp/build/bin/llama-server ] || [ "$(cat /opt/llama.cpp/.built-tag 2>/dev/null)" != "$LLAMA_TAG" ]; then
  rm -rf /opt/llama.cpp
  git clone --quiet --depth 1 --branch "$LLAMA_TAG" https://github.com/ggml-org/llama.cpp /opt/llama.cpp
  # GGML_NATIVE: use every instruction this CPU has. The build only runs here, so that is safe and faster.
  cmake -S /opt/llama.cpp -B /opt/llama.cpp/build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON
  cmake --build /opt/llama.cpp/build --target llama-server -j "$(nproc)"
  echo "$LLAMA_TAG" > /opt/llama.cpp/.built-tag
fi
/opt/llama.cpp/build/bin/llama-server --version 2>&1 | head -2 || true

step "Caddy, from its official package repository"
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get install -yq caddy
fi
sed "s/DOMAIN/$DOMAIN/g" "$APP/deploy/Caddyfile" > /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

step "The two services, started now and at every boot"
install -m 644 "$APP/deploy/llama-server.service" /etc/systemd/system/llama-server.service
install -m 644 "$APP/deploy/booking-web.service" /etc/systemd/system/booking-web.service
systemctl daemon-reload
systemctl enable --now llama-server booking-web
systemctl reload caddy || systemctl restart caddy

step "Done"
[ -f /srv/models/assistant.gguf ] || echo "No model yet at /srv/models/assistant.gguf. Send one with deploy.sh; until then the website cannot start."
echo "Check:  systemctl status llama-server booking-web caddy"
echo "        curl -s http://127.0.0.1:8000/api/health"
