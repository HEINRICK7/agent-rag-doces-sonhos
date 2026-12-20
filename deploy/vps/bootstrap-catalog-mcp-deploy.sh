#!/usr/bin/env bash
set -euo pipefail

if [[ "$EUID" -ne 0 || "$#" -ne 2 ]]; then
  echo "Run as root: $0 <path-to-deploy-gate> <path-to-public-key>" >&2
  exit 64
fi

gate_source="$1"
public_key_file="$2"
deploy_user="catalog-mcp-deploy"
deploy_home="/home/$deploy_user"

read -r key_type key_body _ < "$public_key_file"
if [[ "$key_type" != "ssh-ed25519" || ! "$key_body" =~ ^[A-Za-z0-9+/=]+$ ]]; then
  echo "Expected one valid Ed25519 public key." >&2
  exit 1
fi

if ! id "$deploy_user" >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash "$deploy_user"
fi
passwd --lock "$deploy_user" >/dev/null 2>&1 || true

install -o root -g root -m 0755 "$gate_source" /usr/local/sbin/catalog-mcp-deploy-gate
install -o root -g root -m 0755 "$(dirname "$0")/catalog-mcp-deploy-root.sh" /usr/local/sbin/deploy-agent-rag-doces-sonhos

install -d -o "$deploy_user" -g "$deploy_user" -m 0700 "$deploy_home/.ssh"
printf 'restrict,command="/usr/local/sbin/catalog-mcp-deploy-gate" %s %s github-actions-catalog-mcp\n' \
  "$key_type" "$key_body" > "$deploy_home/.ssh/authorized_keys"
chown "$deploy_user:$deploy_user" "$deploy_home/.ssh/authorized_keys"
chmod 0600 "$deploy_home/.ssh/authorized_keys"

printf '%s ALL=(root) NOPASSWD: /usr/local/sbin/deploy-agent-rag-doces-sonhos *\n' "$deploy_user" \
  > /etc/sudoers.d/catalog-mcp-deploy
chmod 0440 /etc/sudoers.d/catalog-mcp-deploy
visudo -cf /etc/sudoers.d/catalog-mcp-deploy >/dev/null
sshd -t
echo "Restricted catalog MCP deploy account installed."
