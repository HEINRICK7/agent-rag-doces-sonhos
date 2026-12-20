#!/usr/bin/env bash
set -euo pipefail

original_command="${SSH_ORIGINAL_COMMAND:-}"
if [[ ! "$original_command" =~ ^deploy\ ([0-9a-f]{40})$ ]]; then
  echo "Rejected deployment command." >&2
  exit 64
fi

exec /usr/bin/sudo -n /usr/local/sbin/deploy-agent-rag-doces-sonhos "${BASH_REMATCH[1]}"
