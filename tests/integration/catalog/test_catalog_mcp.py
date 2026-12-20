"""Protocol-level test for the official MCP Streamable HTTP client/server."""

import asyncio
import json
import socket
import threading
import time
import unittest
from contextlib import AsyncExitStack
from typing import Any

import httpx
import uvicorn
from app.catalog.entrypoints.mcp.server import create_app
from app.shared.configuration.settings import Settings
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tests.fixtures.fake_catalog_reader import FakeCatalogReader, make_product

TOKEN = "mcp-test-token-that-is-long-enough-for-validation"


class CatalogMcpStreamableHttpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]

        settings = Settings(
            _env_file=None,
            catalog_mcp_bearer_token=TOKEN,
            catalog_mcp_allowed_hosts="127.0.0.1,localhost",
        )
        reader = FakeCatalogReader(products=(make_product(),))
        self.app = create_app(settings, reader=reader)
        config = uvicorn.Config(
            self.app,
            host="127.0.0.1",
            port=self.port,
            log_level="error",
            lifespan="on",
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        await asyncio.to_thread(self._wait_until_ready)

    async def asyncTearDown(self) -> None:
        self.server.should_exit = True
        await asyncio.to_thread(self.thread.join, 5)
        self.assertFalse(self.thread.is_alive(), "uvicorn test server did not stop")

    async def test_official_client_lists_and_calls_all_read_only_tools(self) -> None:
        url = f"http://127.0.0.1:{self.port}/mcp"
        async with AsyncExitStack() as stack:
            client = await stack.enter_async_context(
                httpx.AsyncClient(headers={"Authorization": f"Bearer {TOKEN}"})
            )
            read_stream, write_stream, _ = await stack.enter_async_context(
                streamable_http_client(url, http_client=client)
            )
            session = await stack.enter_async_context(ClientSession(read_stream, write_stream))
            await session.initialize()
            tools = await session.list_tools()

            self.assertEqual(
                {tool.name for tool in tools.tools},
                {"listar_categorias", "buscar_produtos", "detalhes_produto"},
            )
            tools_by_name = {tool.name: tool for tool in tools.tools}
            for tool in tools.tools:
                self.assertTrue(tool.annotations.readOnlyHint)
                self.assertTrue(tool.annotations.openWorldHint)
            self.assertEqual(
                set(tools_by_name["buscar_produtos"].inputSchema["properties"]),
                {"query", "category_id", "subcategory_id", "limit", "offset"},
            )
            self.assertEqual(
                tools_by_name["detalhes_produto"].inputSchema["required"],
                ["product_id"],
            )

            invalid_search = await session.call_tool("buscar_produtos", {})
            self.assertTrue(invalid_search.isError)
            self.assertIn("SEARCH_CRITERIA_REQUIRED", invalid_search.content[0].text)

            categories = await session.call_tool("listar_categorias", {})
            self.assertFalse(categories.isError)
            category_data = _structured_content(categories.structuredContent)
            self.assertEqual(
                category_data["items"][0]["id"],
                "00000000-0000-0000-0000-000000000001",
            )
            self.assertEqual(category_data["source"], "external_api")
            self.assertIsNone(category_data["last_synced_at"])
            category_text = next(block.text for block in categories.content if block.type == "text")
            self.assertEqual(json.loads(category_text), category_data)

            products = await session.call_tool("buscar_produtos", {"query": "bolo"})
            self.assertFalse(products.isError)
            product_data = _structured_content(products.structuredContent)
            product = product_data["items"][0]
            self.assertEqual(product["id"], "00000000-0000-0000-0000-000000000003")
            self.assertEqual(product["availability"], "unknown")
            self.assertEqual(product["allergen_information"], "not_provided")
            self.assertEqual(product["price_options"][0]["amount"], "42.50")

            detail = await session.call_tool(
                "detalhes_produto",
                {"product_id": "00000000-0000-0000-0000-000000000003"},
            )
            self.assertFalse(detail.isError)
            detail_data = _structured_content(detail.structuredContent)
            self.assertEqual(detail_data["name"], "Bolo de Milho")
            self.assertEqual(detail_data["allergen_information"], "not_provided")

            missing = await session.call_tool(
                "detalhes_produto",
                {"product_id": "00000000-0000-0000-0000-000000000099"},
            )
            self.assertTrue(missing.isError)
            self.assertIn("PRODUCT_NOT_FOUND", missing.content[0].text)

        async with httpx.AsyncClient() as anonymous_client:
            response = await anonymous_client.get(url)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["data"]["code"], "AUTHENTICATION_REQUIRED")

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.server.started:
                return
            if not self.thread.is_alive():
                break
            time.sleep(0.01)
        raise AssertionError("uvicorn test server did not start")


def _structured_content(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise AssertionError(f"Expected structuredContent object, received {value!r}")
    return value
