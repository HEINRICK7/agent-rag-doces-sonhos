"""HTTP boundary tests for MCP authentication and request origin controls."""

import unittest

import httpx
from app.catalog.entrypoints.mcp.server import create_app
from app.shared.configuration.settings import Settings

from tests.fixtures.fake_catalog_reader import FakeCatalogReader

TOKEN = "mcp-security-test-token-that-is-long-enough"


class CatalogMcpSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_health_is_host_checked_but_does_not_require_bearer(self) -> None:
        app = create_app(
            Settings(
                _env_file=None,
                catalog_mcp_bearer_token=TOKEN,
                catalog_mcp_allowed_hosts="localhost",
            ),
            reader=FakeCatalogReader(),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost",
        ) as client:
            allowed = await client.get("/healthz")
            blocked = await client.get("/healthz", headers={"Host": "attacker.example"})
            malformed = await client.get("/healthz", headers={"Host": "user@localhost"})

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(blocked.status_code, 421)
        self.assertEqual(blocked.json()["error"]["data"]["code"], "INVALID_HOST")
        self.assertEqual(malformed.status_code, 421)

    async def test_mcp_rejects_unapproved_browser_origins_and_bad_credentials(self) -> None:
        app = create_app(
            Settings(
                _env_file=None,
                catalog_mcp_bearer_token=TOKEN,
                catalog_mcp_allowed_hosts="localhost",
                catalog_mcp_allowed_origins="https://crm.example.test",
            ),
            reader=FakeCatalogReader(),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost",
        ) as client:
            wrong_origin = await client.post(
                "/mcp",
                headers={"Origin": "https://attacker.example", "Authorization": f"Bearer {TOKEN}"},
                json={},
            )
            missing_token = await client.post("/mcp", json={})
            wrong_token = await client.post(
                "/mcp",
                headers={"Authorization": "Bearer wrong-token"},
                json={},
            )

        self.assertEqual(wrong_origin.status_code, 403)
        self.assertEqual(wrong_origin.json()["error"]["data"]["code"], "INVALID_ORIGIN")
        self.assertEqual(missing_token.status_code, 401)
        self.assertEqual(wrong_token.status_code, 401)

    async def test_rate_limit_bounds_unauthenticated_requests_per_peer(self) -> None:
        app = create_app(
            Settings(
                _env_file=None,
                catalog_mcp_bearer_token=TOKEN,
                catalog_mcp_allowed_hosts="localhost",
                catalog_mcp_rate_limit_per_minute=1,
            ),
            reader=FakeCatalogReader(),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost",
        ) as client:
            first = await client.post("/mcp", json={})
            second = await client.post("/mcp", json={})

        self.assertEqual(first.status_code, 401)
        self.assertEqual(second.status_code, 429)
        self.assertEqual(second.headers["retry-after"], "60")

    async def test_mcp_request_body_is_capped_by_the_sdk_transport(self) -> None:
        app = create_app(
            Settings(
                _env_file=None,
                catalog_mcp_bearer_token=TOKEN,
                catalog_mcp_allowed_hosts="localhost",
                catalog_mcp_max_request_body_bytes=1_024,
            ),
            reader=FakeCatalogReader(),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://localhost",
            headers={"Authorization": f"Bearer {TOKEN}"},
        ) as client:
            response = await client.post(
                "/mcp",
                headers={"content-type": "application/json"},
                content=b'{"payload":"' + (b"x" * 2_048) + b'"}',
            )

        self.assertEqual(response.status_code, 413)
