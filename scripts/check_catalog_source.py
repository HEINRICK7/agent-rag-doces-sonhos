"""Verify that a deployed MCP container can read the official catalog source."""

import asyncio

from app.catalog.application.dto.catalog_queries import CatalogProductFilters
from app.catalog.infrastructure.external_api.product_api_catalog_reader import (
    ProductApiCatalogReader,
)
from app.ingestion.infrastructure.external_api.product_api_client import ProductApiClient
from app.shared.configuration.settings import Settings


async def main() -> None:
    settings = Settings()
    source = ProductApiClient(settings, follow_redirects=False)
    reader = ProductApiCatalogReader(source, settings)
    try:
        categories = await reader.list_categories("catalog-mcp-deployment-check")
        products = await reader.list_products(
            CatalogProductFilters(query="bolo de milho"),
            "catalog-mcp-deployment-check",
        )
        if not categories:
            raise RuntimeError("A origem do catálogo não retornou categorias ativas.")
        print(
            "Catalog source check passed: "
            f"categories={len(categories)} matching_products={len(products)}"
        )
    finally:
        await source.close()


if __name__ == "__main__":
    asyncio.run(main())
