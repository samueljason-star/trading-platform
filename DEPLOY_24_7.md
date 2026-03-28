# 24/7 VPS Setup (systemd)

## 1) Create a Linux VPS
Use Ubuntu 24.04 on any provider (DigitalOcean, Linode, AWS Lightsail, etc).

## 2) SSH into the server
```bash
ssh <user>@<server-ip>
```

## 3) Run the bootstrap script
```bash
git clone <your-repo-url> trading-platform
cd trading-platform
bash deploy/setup_vps.sh <your-repo-url>
```

## 4) Add secrets
```bash
nano ~/trading-platform/.env
```

Set:
```bash
ALPACA_API_KEY=...
ALPACA_SECRET_KEY=...
NEWS_API_KEY=...
ALPACA_PAPER=true
MODE=paper
```

## 5) Start and verify
```bash
sudo systemctl start trading-engine
sudo systemctl status trading-engine
sudo journalctl -u trading-engine -f
```

## 6) Useful maintenance
```bash
# Restart after code/config changes
sudo systemctl restart trading-engine

# Stop
sudo systemctl stop trading-engine

# Check logs (last 200 lines)
sudo journalctl -u trading-engine -n 200 --no-pager
```
