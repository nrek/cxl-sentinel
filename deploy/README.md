# Systemd units (standalone OSS)

| Unit | Role |
|------|------|
| [`sentinel-api.service`](sentinel-api.service) | Central FastAPI on `127.0.0.1:8400` (flat checkout under `/var/www/cxl-sentinel`) |
| [`../../agent/sentinel-agent.service`](../../agent/sentinel-agent.service) | Per-host agent (installed by `agent/install.sh`) |

Hosted craftxlogic.com release layout (`current` symlink + shared config) is owned by `cxl-sentinel-saas/deploy.sh` — do not copy that dual-app script into this public repo.

## Install (standalone)

```bash
sudo cp deploy/systemd/sentinel-api.service /etc/systemd/system/
# Edit WorkingDirectory / SENTINEL_CONFIG / ExecStart if your path differs
sudo systemctl daemon-reload
sudo systemctl enable --now sentinel-api
curl -fsS http://127.0.0.1:8400/api/v1/health
```

Validate config before relying on email:

```bash
cd /var/www/cxl-sentinel
source .venv/bin/activate
export SENTINEL_CONFIG=/var/www/cxl-sentinel/api/config.yaml
python api/manage.py doctor
```
