"""Tests for the adapter that exposes the source API to catalog queries."""

import unittest
from decimal import Decimal

import httpx
from app.catalog.application.dto.catalog_queries import CatalogProductFilters
from app.catalog.application.usecases.catalog_queries import CatalogSourceError
from app.catalog.infrastructure.external_api.product_api_catalog_reader import (
    ProductApiCatalogReader,
)
from app.ingestion.infrastructure.external_api.product_api_client import ProductApiClient
from app.shared.configuration.settings import Settings

PRODUCT_ID = "00000000-0000-0000-0000-000000000003"
CATEGORY_ID = "00000000-0000-0000-0000-000000000001"
SUBCATEGORY_ID = "00000000-0000-0000-0000-000000000002"


def catalog_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "external_api_base_url": "https://catalog.example.test",
        "external_api_pagination_mode": "none",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def product_payload() -> dict[str, object]:
    return {
        "id": PRODUCT_ID,
        "name": "Bolo de Milho",
        "description": "Bolo caseiro de milho.",
        "categoryId": CATEGORY_ID,
        "subcategoryId": SUBCATEGORY_ID,
        "isActive": True,
        "priceOptions": [
            {
                "id": "unit",
                "label": "Unidade",
                "quantity": "1",
                "unit": "UN",
                "price": "42.50",
                "isDefault": True,
            },
            {
                "id": "large",
                "label": "Grande",
                "quantity": "2",
                "unit": "UN",
                "price": "79.90",
                "isDefault": False,
            },
        ],
    }


class ProductApiCatalogReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_maps_exact_prices_unknown_availability_and_source_filters(self) -> None:
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(200, json=[product_payload()])

        settings = catalog_settings()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            source = ProductApiClient(settings, http_client)
            reader = ProductApiCatalogReader(source, settings)
            products = await reader.list_products(
                CatalogProductFilters(query="bolo", category_id=CATEGORY_ID),
                "request-123",
            )

        self.assertEqual(len(products), 1)
        product = products[0]
        self.assertEqual(product.external_id, PRODUCT_ID)
        self.assertEqual(product.availability.value, "unknown")
        self.assertEqual(product.price_options[0].price.amount, Decimal("42.50"))
        self.assertIsNone(product.price_options[0].price.currency)
        self.assertEqual(product.price_options[1].price.amount, Decimal("79.90"))
        self.assertEqual(
            dict(requests[0].url.params),
            {"search": "bolo", "categoryId": CATEGORY_ID},
        )
        self.assertEqual(requests[0].headers["X-Correlation-ID"], "request-123")

    async def test_resolves_api_relative_image_paths_without_rejecting_product(self) -> None:
        payload = product_payload() | {"image": "/uploads/bolo-de-milho.jpg"}

        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[payload])

        settings = catalog_settings()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            source = ProductApiClient(settings, http_client)
            reader = ProductApiCatalogReader(source, settings)
            products = await reader.list_products(
                CatalogProductFilters(query="bolo"),
                "request-relative-image",
            )

        self.assertEqual(len(products), 1)
        self.assertEqual(
            products[0].images[0].source_url,
            "https://catalog.example.test/uploads/bolo-de-milho.jpg",
        )

    async def test_resolves_public_site_image_paths(self) -> None:
        payload = product_payload() | {"image": "/imagens/cardapio/bolo-de-milho.webp"}

        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[payload])

        settings = catalog_settings()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            source = ProductApiClient(settings, http_client)
            reader = ProductApiCatalogReader(source, settings)
            products = await reader.list_products(
                CatalogProductFilters(query="bolo"),
                "request-site-image",
            )

        self.assertEqual(len(products), 1)
        self.assertEqual(
            products[0].images[0].source_url,
            "https://doces-sonhos.otimizanegocio.com/imagens/cardapio/bolo-de-milho.webp",
        )

    async def test_preserves_non_uuid_external_ids(self) -> None:
        payload = product_payload() | {
            "id": "prod_123abc",
            "categoryId": "cat-doces",
            "subcategoryId": "sub-caseiros",
        }

        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=[payload])

        settings = catalog_settings()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            source = ProductApiClient(settings, http_client)
            reader = ProductApiCatalogReader(source, settings)
            products = await reader.list_products(
                CatalogProductFilters(query="bolo"),
                "request-opaque-id",
            )

        self.assertEqual(len(products), 1)
        self.assertEqual(products[0].external_id, "prod_123abc")
        self.assertEqual(products[0].category_external_id, "cat-doces")
        self.assertEqual(products[0].subcategory_external_id, "sub-caseiros")

    async def test_maps_missing_detail_to_not_found_and_refuses_unknown_pagination(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(404)

        settings = catalog_settings()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            source = ProductApiClient(settings, http_client)
            reader = ProductApiCatalogReader(source, settings)
            self.assertIsNone(await reader.get_product(PRODUCT_ID, "request-404"))

        page_settings = catalog_settings(external_api_pagination_mode="page")
        async with httpx.AsyncClient() as http_client:
            with self.assertRaises(CatalogSourceError) as error:
                ProductApiCatalogReader(
                    ProductApiClient(page_settings, http_client),
                    page_settings,
                )
        self.assertEqual(error.exception.code, "CATALOG_SOURCE_PAGINATION_UNSUPPORTED")

    async def test_wraps_unavailable_source_without_returning_stale_data(self) -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        settings = catalog_settings(external_api_retry_attempts=1)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            reader = ProductApiCatalogReader(ProductApiClient(settings, http_client), settings)
            with self.assertRaises(CatalogSourceError) as error:
                await reader.list_products(CatalogProductFilters(query="bolo"), "request-503")

        self.assertEqual(error.exception.code, "CATALOG_SOURCE_UNAVAILABLE")
