"""MCP server lifecycle and owned source-pool tests."""

import asyncio
import socket
import threading
import time
import unittest
from contextlib import AsyncExitStack
from unittest.mock import AsyncMock, patch

import httpx
import uvicorn
from app.catalog.entrypoints.mcp import server
from app.shared.configuration.settings import Settings
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from tests.fixtures.fake_catalog_reader import FakeCatalogReader

TOKEN = "mcp-lifecycle-test-token-long-enough-for-configuration"


class CatalogMcpLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_closes_the_owned_product_api_client_on_shutdown(self) -> None:
        settings = Settings(
            _env_file=None,
            external_api_base_url="https://catalog.example.test",
            catalog_mcp_bearer_token=TOKEN,
        )
        source = AsyncMock()
        reader = FakeCatalogReader()

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]

        with (
            patch.object(server, "ProductApiClient", return_value=source) as source_factory,
            patch.object(server, "ProductApiCatalogReader", return_value=reader),
        ):
            app = server.create_app(settings)
            self.server = uvicorn.Server(
                uvicorn.Config(
                    app,
                    host="127.0.0.1",
                    port=port,
                    log_level="error",
                    lifespan="on",
                )
            )
            thread = threading.Thread(target=self.server.run, daemon=True)
            thread.start()
            await asyncio.to_thread(self._wait_until_ready, thread)
            try:
                async with AsyncExitStack() as stack:
                    http_client = await stack.enter_async_context(
                        httpx.AsyncClient(headers={"Authorization": f"Bearer {TOKEN}"})
                    )
                    read_stream, write_stream, _ = await stack.enter_async_context(
                        streamable_http_client(
                            f"http://127.0.0.1:{port}/mcp",
                            http_client=http_client,
                        )
                    )
                    session = await stack.enter_async_context(
                        ClientSession(read_stream, write_stream)
                    )
                    await session.initialize()
                    await session.list_tools()
            finally:
                self.server.should_exit = True
                await asyncio.to_thread(thread.join, 5)

        source_factory.assert_called_once_with(settings, follow_redirects=False)
        source.close.assert_awaited_once()

    def _wait_until_ready(self, thread: threading.Thread) -> None:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.server.started:
                return
            if not thread.is_alive():
                break
            time.sleep(0.01)
        raise AssertionError("uvicorn test server did not start")
