#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${1:-}"
APP_DIR="${2:-$HOME/trading-platform}"
SERVICE_NAME="trading-engine"

if [[ -z "$REPO_URL" ]]; then
  echo "Usage: bash deploy/setup_vps.sh <git-repo-url> [app-dir]"
  exit 1
fi

sudo apt update
sudo apt install -y python3 python3-venv python3-pip git

if [[ ! -d "$APP_DIR/.git" ]]; then
  git clone "$REPO_URL" "$APP_DIR"
else
  git -C "$APP_DIR" pull --ff-only
fi

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [[ ! -f "$APP_DIR/.env" ]]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  echo "Created $APP_DIR/.env from template. Fill in API keys before starting the service."
fi

sudo cp "$APP_DIR/deploy/trading-engine.service" "/etc/systemd/system/${SERVICE_NAME}.service"
sudo sed -i "s|^User=.*|User=$(whoami)|" "/etc/systemd/system/${SERVICE_NAME}.service"
sudo sed -i "s|^WorkingDirectory=.*|WorkingDirectory=$APP_DIR|" "/etc/systemd/system/${SERVICE_NAME}.service"
sudo sed -i "s|^EnvironmentFile=.*|EnvironmentFile=$APP_DIR/.env|" "/etc/systemd/system/${SERVICE_NAME}.service"
sudo sed -i "s|^ExecStart=.*|ExecStart=$APP_DIR/.venv/bin/python $APP_DIR/engine.py|" "/etc/systemd/system/${SERVICE_NAME}.service"

sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME"

echo
echo "Setup complete. Next steps:"
echo "1) Edit $APP_DIR/.env with your real API keys"
echo "2) Start service: sudo systemctl start $SERVICE_NAME"
echo "3) Tail logs: sudo journalctl -u $SERVICE_NAME -f"
