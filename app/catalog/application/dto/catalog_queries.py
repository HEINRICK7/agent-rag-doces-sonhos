"""Transport-independent read models and queries for external catalog access."""

from dataclasses import dataclass

from app.catalog.domain.entities.product import Product


@dataclass(frozen=True, slots=True)
class CatalogCategory:
    """Public catalog category metadata returned by the configured source."""

    external_id: str
    name: str
    is_active: bool
    position: int | None = None


@dataclass(frozen=True, slots=True)
class CatalogSubcategory:
    """Subcategory identity needed to validate a category filter."""

    external_id: str
    category_external_id: str
    name: str


@dataclass(frozen=True, slots=True)
class CatalogProductFilters:
    """Filters supported by the external products endpoint."""

    query: str | None = None
    category_id: str | None = None
    subcategory_id: str | None = None


@dataclass(frozen=True, slots=True)
class ProductSearchPage:
    """One page sliced from a complete direct-list source response."""

    items: tuple[Product, ...]
    limit: int
    offset: int
    total: int
    has_more: bool
