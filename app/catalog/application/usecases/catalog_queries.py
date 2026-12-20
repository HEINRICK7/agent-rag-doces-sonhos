"""Validated read use cases for the external product catalog."""

from app.catalog.application.dto.catalog_queries import (
    CatalogCategory,
    CatalogProductFilters,
    ProductSearchPage,
)
from app.catalog.application.ports.catalog_reader import CatalogReader
from app.catalog.domain.entities.product import Product


class CatalogQueryError(ValueError):
    """Expected catalog query failure with a stable, safe code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class CatalogSourceError(RuntimeError):
    """Safe wrapper for an unavailable or invalid authoritative source."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class ListCatalogCategoriesUseCase:
    """List active categories from the configured source with bounded paging."""

    def __init__(
        self,
        reader: CatalogReader,
        *,
        default_limit: int = 100,
        max_limit: int = 200,
    ) -> None:
        self._reader = reader
        self._default_limit = default_limit
        self._max_limit = max_limit

    async def execute(
        self,
        *,
        limit: int | None = None,
        offset: int = 0,
        correlation_id: str,
    ) -> tuple[tuple[CatalogCategory, ...], int, int, int, bool]:
        page_limit = self._validate_page(limit, offset, self._default_limit, self._max_limit)
        categories = await self._reader.list_categories(correlation_id)
        active = sorted(
            (category for category in categories if category.is_active),
            key=lambda category: (
                category.position is None,
                category.position if category.position is not None else 0,
                category.name.casefold(),
            ),
        )
        page = tuple(active[offset : offset + page_limit])
        return page, page_limit, offset, len(active), offset + len(page) < len(active)

    @staticmethod
    def _validate_page(
        limit: int | None,
        offset: int,
        default_limit: int,
        max_limit: int,
    ) -> int:
        if offset < 0 or offset > 100_000:
            raise CatalogQueryError("INVALID_OFFSET", "O deslocamento informado é inválido.")
        page_limit = default_limit if limit is None else limit
        if page_limit < 1 or page_limit > max_limit:
            raise CatalogQueryError(
                "INVALID_LIMIT",
                "O limite solicitado está fora da faixa permitida.",
            )
        return page_limit


class SearchCatalogProductsUseCase:
    """Validate filters, enforce hierarchy, then page direct-list source results."""

    def __init__(
        self,
        reader: CatalogReader,
        *,
        default_limit: int = 10,
        max_limit: int = 50,
    ) -> None:
        self._reader = reader
        self._default_limit = default_limit
        self._max_limit = max_limit

    async def execute(
        self,
        *,
        query: str | None = None,
        category_id: str | None = None,
        subcategory_id: str | None = None,
        limit: int | None = None,
        offset: int = 0,
        correlation_id: str,
    ) -> ProductSearchPage:
        normalized_query = _normalize_query(query)
        normalized_category = _normalize_identifier(category_id, "category_id")
        normalized_subcategory = _normalize_identifier(subcategory_id, "subcategory_id")
        page_limit = ListCatalogCategoriesUseCase._validate_page(
            limit,
            offset,
            self._default_limit,
            self._max_limit,
        )

        if (
            normalized_query is None
            and normalized_category is None
            and normalized_subcategory is None
        ):
            raise CatalogQueryError(
                "SEARCH_CRITERIA_REQUIRED",
                "Informe um texto, uma categoria ou uma subcategoria para pesquisar.",
            )
        if normalized_subcategory is not None and normalized_category is None:
            raise CatalogQueryError(
                "CATEGORY_REQUIRED_FOR_SUBCATEGORY",
                "Informe a categoria junto com a subcategoria.",
            )

        if normalized_subcategory is not None and normalized_category is not None:
            subcategories = await self._reader.list_subcategories(
                normalized_category,
                correlation_id,
            )
            if not any(
                subcategory.external_id == normalized_subcategory
                and subcategory.category_external_id == normalized_category
                for subcategory in subcategories
            ):
                raise CatalogQueryError(
                    "SUBCATEGORY_CATEGORY_MISMATCH",
                    "A subcategoria não pertence à categoria informada.",
                )

        filters = CatalogProductFilters(
            query=normalized_query,
            category_id=normalized_category,
            subcategory_id=normalized_subcategory,
        )
        products = await self._reader.list_products(filters, correlation_id)
        active = tuple(
            product
            for product in products
            if product.is_active
            and (normalized_category is None or product.category_external_id == normalized_category)
            and (
                normalized_subcategory is None
                or product.subcategory_external_id == normalized_subcategory
            )
        )
        items = active[offset : offset + page_limit]
        return ProductSearchPage(
            items=items,
            limit=page_limit,
            offset=offset,
            total=len(active),
            has_more=offset + len(items) < len(active),
        )


class GetCatalogProductUseCase:
    """Fetch one active product by its stable external ID."""

    def __init__(self, reader: CatalogReader) -> None:
        self._reader = reader

    async def execute(self, product_id: str, *, correlation_id: str) -> Product:
        identifier = _normalize_identifier(product_id, "product_id")
        assert identifier is not None
        product = await self._reader.get_product(identifier, correlation_id)
        if product is None or not product.is_active:
            raise CatalogQueryError("PRODUCT_NOT_FOUND", "Produto ativo não encontrado.")
        return product


def _normalize_query(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.split())
    if not normalized:
        return None
    if len(normalized) > 100:
        raise CatalogQueryError("QUERY_TOO_LONG", "O texto de busca excede 100 caracteres.")
    return normalized


def _normalize_identifier(value: str | None, field: str) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    is_safe_path_segment = (
        normalized
        and len(normalized) <= 128
        and normalized[0].isascii()
        and normalized[0].isalnum()
        and normalized.isascii()
        and all(char.isalnum() or char in "._~-" for char in normalized)
    )
    if not is_safe_path_segment:
        raise CatalogQueryError(
            "INVALID_IDENTIFIER",
            f"O identificador {field} é inválido.",
        )
    return normalized
