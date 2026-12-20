#!/usr/bin/env bash
set -euo pipefail

if [[ "$#" -ne 1 || ! "$1" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Expected one full lowercase Git commit SHA." >&2
  exit 64
fi

sha="$1"
repo="/opt/agent-rag-doces-sonhos"
repo_url="https://github.com/HEINRICK7/agent-rag-doces-sonhos.git"
env_file="/etc/agent-rag-doces-sonhos/catalog-mcp.env"
nginx_link="/etc/nginx/sites-enabled/api.doces-sonhos.otimizanegocio.com.conf"
compose=(docker compose --project-name agent-rag-doces-sonhos --env-file "$env_file" -f "$repo/compose.yml")

if [[ "${CATALOG_MCP_DEPLOY_SOURCE_SHA:-}" != "$sha" ]]; then
  install -d -o root -g root -m 0755 "$repo"
  if [[ ! -d "$repo/.git" ]]; then
    if [[ -n "$(find "$repo" -mindepth 1 -maxdepth 1 -print -quit)" ]]; then
      echo "Deployment directory exists and is not an empty Git checkout." >&2
      exit 1
    fi
    git clone --no-checkout "$repo_url" "$repo"
  fi

  git -C "$repo" fetch --no-tags --depth=1 origin main
  main_sha="$(git -C "$repo" rev-parse FETCH_HEAD)"
  if [[ "$main_sha" != "$sha" ]]; then
    echo "Requested commit is not the current main commit; refusing stale deployment." >&2
    exit 1
  fi
  git -C "$repo" checkout --force --detach "$sha"

  echo "Running deployment source from main commit $sha."
  CATALOG_MCP_DEPLOY_SOURCE_SHA="$sha" exec /usr/bin/bash "$repo/deploy/vps/catalog-mcp-deploy-root.sh" "$sha"
fi

if [[ ! -f "$env_file" ]]; then
  echo "Missing production environment file: $env_file" >&2
  exit 1
fi
python3 - "$env_file" <<'PY'
import sys
from pathlib import Path

values = {}
for raw_line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw_line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    values[key.strip()] = value.strip().strip("\"'")

token = values.get("CATALOG_MCP_BEARER_TOKEN", "")
if len(token) < 32 or any(character.isspace() for character in token):
    raise SystemExit("CATALOG_MCP_BEARER_TOKEN must be at least 32 non-space characters.")
hosts = {item.strip() for item in values.get("CATALOG_MCP_ALLOWED_HOSTS", "").split(",")}
if "api.doces-sonhos.otimizanegocio.com" not in hosts:
    raise SystemExit("CATALOG_MCP_ALLOWED_HOSTS must include the public MCP host.")
if values.get("DOCS_ENABLED", "true").lower() != "false":
    raise SystemExit("DOCS_ENABLED must be false in production.")
if values.get("EXTERNAL_API_AUTH_MODE", "none") != "none":
    raise SystemExit("The catalog source is configured without authentication.")
PY

# Refresh the managed production settings while preserving the existing token.
python3 "$repo/deploy/vps/configure-catalog-mcp-env.py"

services="$("${compose[@]}" config --services)"
if ! grep -Fxq "catalog-mcp" <<<"$services"; then
  echo "The checked-out main commit does not define the catalog-mcp service." >&2
  exit 1
fi

"${compose[@]}" up -d --build --no-deps catalog-mcp
ready=false
for attempt in {1..45}; do
  if curl --fail --silent http://127.0.0.1:8001/healthz >/dev/null; then
    ready=true
    break
  fi
  sleep 2
done
if [[ "$ready" != true ]]; then
  echo "catalog-mcp did not pass its local health check; the public Nginx route was not changed." >&2
  exit 1
fi

"${compose[@]}" exec -T catalog-mcp python -m scripts.check_catalog_source

nginx_file="$(readlink -f "$nginx_link")"
if [[ ! -f "$nginx_file" ]]; then
  echo "Missing Nginx site configuration for the public MCP host." >&2
  exit 1
fi
nginx_backup=""
if ! grep -Fq "proxy_pass http://127.0.0.1:8001/mcp;" "$nginx_file"; then
  backup_dir="/etc/nginx/backups"
  install -d -o root -g root -m 0700 "$backup_dir"
  backup="$backup_dir/api.doces-sonhos.otimizanegocio.com.$(date -u +%Y%m%dT%H%M%SZ).conf"
  nginx_backup="$backup"
  cp -p "$nginx_file" "$backup"

  python3 - "$nginx_file" <<'PY'
import os
import re
import stat
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
matches = list(re.finditer(r"(?m)^\s*location\s*=\s*/mcp\s*\{.*?^\s*\}", text, re.S))
if len(matches) != 1:
    raise SystemExit("Expected exactly one active Nginx location for /mcp.")

match = matches[0]
old_block = match.group(0)
if "proxy_pass http://127.0.0.1:4005/mcp;" not in old_block:
    raise SystemExit("The existing /mcp route changed; refusing an unreviewed Nginx rewrite.")

new_block = """    location = /mcp {
        proxy_pass http://127.0.0.1:8001/mcp;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_read_timeout 60s;
        proxy_send_timeout 60s;
    }

    location = /healthz {
        proxy_pass http://127.0.0.1:8001/healthz;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 15s;
    }"""

updated = text[:match.start()] + new_block + text[match.end():]
temp = path.with_name(path.name + ".catalog-mcp.tmp")
temp.write_text(updated, encoding="utf-8")
os.chmod(temp, stat.S_IMODE(path.stat().st_mode))
os.replace(temp, path)
PY

  if ! nginx -t; then
    cp -p "$backup" "$nginx_file"
    echo "Nginx validation failed; previous configuration restored." >&2
    exit 1
  fi
  if ! systemctl reload nginx; then
    cp -p "$backup" "$nginx_file"
    nginx -t && systemctl reload nginx || true
    echo "Nginx reload failed; previous configuration restored." >&2
    exit 1
  fi
fi

check_public_health() {
  local attempts="$1"
  local attempt
  local status

  for ((attempt = 1; attempt <= attempts; attempt++)); do
    status="$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' \
      --connect-timeout 3 --max-time 5 --noproxy '*' \
      --resolve api.doces-sonhos.otimizanegocio.com:443:127.0.0.1 \
      https://api.doces-sonhos.otimizanegocio.com/healthz || true)"
    if [[ "$status" == "200" ]]; then
      echo "Public health check passed on attempt $attempt/$attempts."
      return 0
    fi

    echo "Public health check attempt $attempt/$attempts returned HTTP ${status:-000}."
    sleep 1
  done

  return 1
}

public_ready=false
if check_public_health 10; then
  public_ready=true
else
  echo "Public route is still not ready; retrying one graceful Nginx reload."
  if nginx -t && systemctl reload nginx && check_public_health 20; then
    public_ready=true
  fi
fi

if [[ "$public_ready" != true ]]; then
  if [[ -n "$nginx_backup" ]]; then
    cp -p "$nginx_backup" "$nginx_file"
    nginx -t && systemctl reload nginx || true
  fi
  echo "Public health check failed; the previous Nginx route was restored when available." >&2
  exit 1
fi
echo "Deployed catalog-mcp commit $sha and verified the public health endpoint."
