#!/usr/bin/env python3
"""Create the MCP production env file without displaying its service token."""

from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path

ENV_PATH = Path("/etc/agent-rag-doces-sonhos/catalog-mcp.env")
PUBLIC_HOST = "api.doces-sonhos.otimizanegocio.com"
CONFIG = {
    "APP_ENV": "production",
    "DOCS_ENABLED": "false",
    "EXTERNAL_API_DOCKER_BASE_URL": "http://host.docker.internal:4000",
    "EXTERNAL_API_AUTH_MODE": "none",
    "EXTERNAL_API_PAGINATION_MODE": "none",
    "CATALOG_MCP_IMAGE_SITE_BASE_URL": "https://doces-sonhos.otimizanegocio.com",
    "CATALOG_MCP_ALLOWED_HOSTS": f"localhost,127.0.0.1,{PUBLIC_HOST}",
    "CATALOG_MCP_ALLOWED_ORIGINS": "",
    "CATALOG_MCP_PORT": "8001",
    "LOG_LEVEL": "INFO",
}


def read_values(lines: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def main() -> None:
    if os.geteuid() != 0:
        raise SystemExit("Run this script as root on the VPS.")

    ENV_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(ENV_PATH.parent, 0o700)
    original = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    values = read_values(original)

    token = values.get("CATALOG_MCP_BEARER_TOKEN", "")
    generated = len(token) < 32 or any(character.isspace() for character in token)
    if generated:
        token = secrets.token_hex(32)

    desired = {**CONFIG, "CATALOG_MCP_BEARER_TOKEN": token}
    written: set[str] = set()
    lines: list[str] = []
    for line in original:
        key = line.split("=", 1)[0].strip() if "=" in line else ""
        if key in desired:
            if key not in written:
                lines.append(f"{key}={desired[key]}")
                written.add(key)
            continue
        lines.append(line)

    lines.extend(f"{key}={value}" for key, value in desired.items() if key not in written)
    content = "\n".join(lines) + "\n"
    fd, temporary_name = tempfile.mkstemp(prefix="catalog-mcp-", dir=ENV_PATH.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as temporary:
            temporary.write(content)
        os.replace(temporary_name, ENV_PATH)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)

    print(
        "Production environment ready; "
        f"token_generated={str(generated).lower()} token_length={len(token)} "
        f"allowed_host={PUBLIC_HOST} source_api_port=4000"
    )


if __name__ == "__main__":
    main()
