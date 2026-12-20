"""Read-only port for the authoritative catalog source."""

from typing import Protocol

from app.catalog.application.dto.catalog_queries import (
    CatalogCategory,
    CatalogProductFilters,
    CatalogSubcategory,
)
from app.catalog.domain.entities.product import Product


class CatalogReader(Protocol):
    """Read catalog records without exposing HTTP, persistence, or MCP types."""

    async def list_categories(self, correlation_id: str) -> tuple[CatalogCategory, ...]: ...

    async def list_products(
        self,
        filters: CatalogProductFilters,
        correlation_id: str,
    ) -> tuple[Product, ...]: ...

    async def list_subcategories(
        self,
        category_id: str,
        correlation_id: str,
    ) -> tuple[CatalogSubcategory, ...]: ...

    async def get_product(self, product_id: str, correlation_id: str) -> Product | None: ...
