"""Catalog read adapter that reuses the existing Doces Sonhos API client."""

from collections.abc import Mapping
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

from app.catalog.application.dto.catalog_queries import (
    CatalogCategory,
    CatalogProductFilters,
    CatalogSubcategory,
)
from app.catalog.application.ports.catalog_reader import CatalogReader
from app.catalog.application.usecases.build_product_from_import import (
    BuildProductFromImportUseCase,
)
from app.catalog.application.usecases.catalog_queries import CatalogSourceError
from app.catalog.domain.entities.product import Product
from app.ingestion.application.dto.external_product_page import ProductFilters, ProductPageRequest
from app.ingestion.application.exceptions import (
    ExternalProductMappingError,
    InvalidProductSourcePayloadError,
    ProductNormalizationError,
    ProductSourceAuthenticationError,
    ProductSourceConfigurationError,
    ProductSourceError,
    ProductSourceRateLimitError,
    ProductSourceResponseError,
    ProductSourceUnavailableError,
)
from app.ingestion.application.usecases.normalize_product import NormalizeProductUseCase
from app.ingestion.infrastructure.external_api.mapper import (
    map_external_category,
    map_external_product,
    map_external_subcategory,
)
from app.ingestion.infrastructure.external_api.product_api_client import ProductApiClient
from app.shared.configuration.settings import Settings


class ProductApiCatalogReader(CatalogReader):
    """Read live source values and map them through the existing catalog domain."""

    def __init__(
        self,
        source: ProductApiClient,
        settings: Settings,
        *,
        normalize_product: NormalizeProductUseCase | None = None,
        build_product: BuildProductFromImportUseCase | None = None,
    ) -> None:
        if settings.external_api_pagination_mode != "none":
            raise CatalogSourceError(
                "CATALOG_SOURCE_PAGINATION_UNSUPPORTED",
                "A consulta MCP requer a lista direta sem paginação da origem.",
            )
        self._source = source
        self._settings = settings
        self._normalize_product = normalize_product or NormalizeProductUseCase()
        self._build_product = build_product or BuildProductFromImportUseCase()

    async def list_categories(self, correlation_id: str) -> tuple[CatalogCategory, ...]:
        try:
            payloads = await self._source.fetch_categories(correlation_id)
            if len(payloads) > self._settings.catalog_mcp_max_source_categories:
                raise CatalogSourceError(
                    "CATALOG_SOURCE_RESULT_SET_TOO_LARGE",
                    "A origem retornou mais categorias do que o limite operacional.",
                )
            mapped = (map_external_category(payload) for payload in payloads)
            return tuple(
                CatalogCategory(
                    external_id=category.external_id,
                    name=category.name,
                    is_active=category.is_active,
                    position=category.position,
                )
                for category in mapped
            )
        except CatalogSourceError:
            raise
        except (ProductSourceError, ExternalProductMappingError, ValueError) as error:
            raise _safe_source_error(error) from error

    async def list_products(
        self,
        filters: CatalogProductFilters,
        correlation_id: str,
    ) -> tuple[Product, ...]:
        try:
            page = await self._source.fetch_page(
                ProductPageRequest(
                    limit=500,
                    filters=ProductFilters(
                        search=filters.query,
                        category_id=filters.category_id,
                        subcategory_id=filters.subcategory_id,
                    ),
                ),
                correlation_id,
            )
            if page.next_request is not None:
                raise CatalogSourceError(
                    "CATALOG_SOURCE_PAGINATION_UNSUPPORTED",
                    "A origem sinalizou paginação que não faz parte do contrato validado.",
                )
            if len(page.items) > self._settings.catalog_mcp_max_source_products:
                raise CatalogSourceError(
                    "CATALOG_SOURCE_RESULT_SET_TOO_LARGE",
                    "A origem retornou mais produtos do que o limite operacional.",
                )
            return tuple(self._to_domain_product(payload) for payload in page.items)
        except CatalogSourceError:
            raise
        except (
            ProductSourceError,
            ExternalProductMappingError,
            ProductNormalizationError,
            ValueError,
        ) as error:
            raise _safe_source_error(error) from error

    async def list_subcategories(
        self,
        category_id: str,
        correlation_id: str,
    ) -> tuple[CatalogSubcategory, ...]:
        try:
            payloads = await self._source.fetch_subcategories(category_id, correlation_id)
            if len(payloads) > self._settings.catalog_mcp_max_source_categories:
                raise CatalogSourceError(
                    "CATALOG_SOURCE_RESULT_SET_TOO_LARGE",
                    "A origem retornou mais subcategorias do que o limite operacional.",
                )
            mapped = (map_external_subcategory(payload) for payload in payloads)
            return tuple(
                CatalogSubcategory(
                    external_id=subcategory.external_id,
                    category_external_id=subcategory.category_external_id,
                    name=subcategory.name,
                )
                for subcategory in mapped
            )
        except CatalogSourceError:
            raise
        except (ProductSourceError, ExternalProductMappingError, ValueError) as error:
            raise _safe_source_error(error) from error

    async def get_product(self, product_id: str, correlation_id: str) -> Product | None:
        try:
            payload = await self._source.fetch_product(product_id, correlation_id)
        except ProductSourceResponseError as error:
            if error.status_code == 404:
                return None
            raise _safe_source_error(error) from error
        except ProductSourceError as error:
            raise _safe_source_error(error) from error
        return self._to_domain_product(payload)

    def _to_domain_product(self, payload: Mapping[str, object]) -> Product:
        try:
            mapped = map_external_product(
                _payload_with_resolved_image_url(
                    payload,
                    api_base_url=self._settings.external_api_base_url,
                    site_base_url=self._settings.catalog_mcp_image_site_base_url,
                )
            )
            normalized = self._normalize_product.execute(mapped)
            return self._build_product.execute(normalized)
        except (ExternalProductMappingError, ProductNormalizationError, ValueError) as error:
            raise CatalogSourceError(
                "CATALOG_SOURCE_INVALID_PRODUCT",
                "A origem retornou um produto fora do contrato esperado.",
            ) from error


def _payload_with_resolved_image_url(
    payload: Mapping[str, object],
    *,
    api_base_url: str | None,
    site_base_url: str,
) -> Mapping[str, object]:
    """Resolve source-relative images against the same public hosts as the catalog UI."""

    image = payload.get("image")
    if image is None:
        return payload
    if not isinstance(image, str) or not image.strip():
        return {**payload, "image": None}

    normalized = image.strip()
    try:
        parsed = urlsplit(normalized)
    except ValueError:
        return {**payload, "image": None}

    if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
        return {**payload, "image": normalized}
    if normalized.startswith("//"):
        return {**payload, "image": f"https:{normalized}"}
    if normalized.startswith("/imagens/"):
        base_url = site_base_url
    elif api_base_url:
        api_parts = urlsplit(api_base_url)
        base_url = f"{api_parts.scheme}://{api_parts.netloc}"
    else:
        return {**payload, "image": None}

    resolved = urljoin(f"{base_url.rstrip('/')}/", normalized.lstrip("/"))
    resolved_parts = urlsplit(resolved)
    if resolved_parts.scheme not in {"http", "https"} or not resolved_parts.netloc:
        return {**payload, "image": None}
    return {**payload, "image": resolved}


def _safe_source_error(error: Exception) -> CatalogSourceError:
    if isinstance(error, ProductSourceAuthenticationError):
        return CatalogSourceError(
            "CATALOG_SOURCE_AUTHENTICATION_FAILED",
            "A autenticação da origem do catálogo foi rejeitada.",
        )
    if isinstance(error, ProductSourceRateLimitError):
        return CatalogSourceError(
            "CATALOG_SOURCE_RATE_LIMITED",
            "A origem do catálogo limitou as consultas. Tente novamente mais tarde.",
        )
    if isinstance(error, ProductSourceConfigurationError):
        return CatalogSourceError(
            "CATALOG_SOURCE_NOT_CONFIGURED",
            "A origem do catálogo não está configurada.",
        )
    if isinstance(error, ProductSourceUnavailableError):
        return CatalogSourceError(
            "CATALOG_SOURCE_UNAVAILABLE",
            "A origem do catálogo está temporariamente indisponível.",
        )
    if isinstance(error, ProductSourceResponseError):
        return CatalogSourceError(
            "CATALOG_SOURCE_REQUEST_FAILED",
            "A origem do catálogo não concluiu a consulta.",
        )
    if isinstance(error, InvalidProductSourcePayloadError | ExternalProductMappingError):
        return CatalogSourceError(
            "CATALOG_SOURCE_INVALID_RESPONSE",
            "A resposta da origem não corresponde ao contrato do catálogo.",
        )
    if isinstance(error, ProductSourceError | ProductNormalizationError):
        return CatalogSourceError(
            "CATALOG_SOURCE_INVALID_RESPONSE",
            "A resposta da origem não pôde ser convertida em dados confiáveis.",
        )
    return CatalogSourceError(
        "CATALOG_SOURCE_INVALID_RESPONSE",
        "A resposta da origem não pôde ser convertida em dados confiáveis.",
    )


def source_checked_at() -> datetime:
    """Return the UTC timestamp for one authoritative API read."""

    return datetime.now(UTC)
