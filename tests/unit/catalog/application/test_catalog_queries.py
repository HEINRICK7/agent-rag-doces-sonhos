"""Behavior tests for bounded external catalog queries."""

import unittest

from app.catalog.application.usecases.catalog_queries import (
    CatalogQueryError,
    GetCatalogProductUseCase,
    ListCatalogCategoriesUseCase,
    SearchCatalogProductsUseCase,
)

from tests.fixtures.fake_catalog_reader import (
    CATEGORY_ID,
    PRODUCT_ID,
    SUBCATEGORY_ID,
    FakeCatalogReader,
    make_product,
)


class CatalogQueryUseCaseTests(unittest.IsolatedAsyncioTestCase):
    async def test_lists_only_active_categories_with_real_offset_metadata(self) -> None:
        reader = FakeCatalogReader()
        use_case = ListCatalogCategoriesUseCase(reader, default_limit=1, max_limit=2)

        items, limit, offset, total, has_more = await use_case.execute(
            limit=None,
            offset=1,
            correlation_id="request-1",
        )

        self.assertEqual([item.name for item in items], ["Tortas"])
        self.assertEqual((limit, offset, total, has_more), (1, 1, 2, False))
        self.assertEqual(reader.category_calls, 1)

    async def test_rejects_search_without_criteria_and_invalid_limits(self) -> None:
        reader = FakeCatalogReader(products=(make_product(),))
        use_case = SearchCatalogProductsUseCase(reader, default_limit=10, max_limit=20)

        with self.assertRaises(CatalogQueryError) as error:
            await use_case.execute(correlation_id="request-1")
        self.assertEqual(error.exception.code, "SEARCH_CRITERIA_REQUIRED")
        with self.assertRaises(CatalogQueryError) as error:
            await use_case.execute(query="bolo", limit=21, correlation_id="request-2")
        self.assertEqual(error.exception.code, "INVALID_LIMIT")
        with self.assertRaises(CatalogQueryError) as error:
            await use_case.execute(query="bolo", offset=100_001, correlation_id="request-3")
        self.assertEqual(error.exception.code, "INVALID_OFFSET")
        self.assertEqual(reader.product_list_calls, 0)

    async def test_preserves_external_ids_and_pages_only_active_category_matches(self) -> None:
        second_id = "00000000-0000-0000-0000-000000000006"
        reader = FakeCatalogReader(
            products=(
                make_product(),
                make_product(second_id, name="Broa de milho"),
                make_product(
                    "00000000-0000-0000-0000-000000000007",
                    category_id="00000000-0000-0000-0000-000000000005",
                ),
                make_product(
                    "00000000-0000-0000-0000-000000000008",
                    active=False,
                ),
            )
        )
        use_case = SearchCatalogProductsUseCase(reader)

        page = await use_case.execute(
            query="  BOLO  ",
            category_id=CATEGORY_ID,
            limit=1,
            offset=1,
            correlation_id="request-1",
        )

        self.assertEqual([product.external_id for product in page.items], [second_id])
        self.assertEqual((page.total, page.has_more), (2, False))
        self.assertEqual(reader.last_filters.query, "BOLO")
        self.assertEqual(reader.last_filters.category_id, CATEGORY_ID)

    async def test_accepts_opaque_external_product_and_category_ids(self) -> None:
        product_id = "prod_123abc"
        category_id = "doces-finos"
        reader = FakeCatalogReader(
            products=(make_product(product_id, category_id=category_id, subcategory_id=None),)
        )
        use_case = SearchCatalogProductsUseCase(reader)

        page = await use_case.execute(
            category_id=category_id,
            correlation_id="request-opaque-id",
        )

        self.assertEqual([product.external_id for product in page.items], [product_id])
        self.assertEqual(reader.last_filters.category_id, category_id)

    async def test_requires_subcategory_to_belong_to_category(self) -> None:
        reader = FakeCatalogReader(products=(make_product(),))
        use_case = SearchCatalogProductsUseCase(reader)

        with self.assertRaises(CatalogQueryError) as error:
            await use_case.execute(
                query="bolo",
                category_id="00000000-0000-0000-0000-000000000005",
                subcategory_id=SUBCATEGORY_ID,
                correlation_id="request-1",
            )
        self.assertEqual(error.exception.code, "SUBCATEGORY_CATEGORY_MISMATCH")
        self.assertEqual(reader.subcategory_calls, 1)
        self.assertEqual(reader.product_list_calls, 0)

    async def test_rejects_subcategory_without_parent_and_invalid_identifiers(self) -> None:
        reader = FakeCatalogReader()
        use_case = SearchCatalogProductsUseCase(reader)

        with self.assertRaises(CatalogQueryError) as error:
            await use_case.execute(subcategory_id=SUBCATEGORY_ID, correlation_id="request-1")
        self.assertEqual(error.exception.code, "CATEGORY_REQUIRED_FOR_SUBCATEGORY")
        with self.assertRaises(CatalogQueryError) as error:
            await use_case.execute(
                query="bolo", category_id="../products", correlation_id="request-2"
            )
        self.assertEqual(error.exception.code, "INVALID_IDENTIFIER")
        with self.assertRaises(CatalogQueryError) as error:
            await use_case.execute(query="x" * 101, correlation_id="request-3")
        self.assertEqual(error.exception.code, "QUERY_TOO_LONG")

    async def test_details_reject_missing_and_inactive_products(self) -> None:
        inactive_id = "00000000-0000-0000-0000-000000000009"
        reader = FakeCatalogReader(products=(make_product(inactive_id, active=False),))
        use_case = GetCatalogProductUseCase(reader)

        for product_id in (PRODUCT_ID, inactive_id):
            with (
                self.subTest(product_id=product_id),
                self.assertRaises(CatalogQueryError) as error,
            ):
                await use_case.execute(product_id, correlation_id="request-1")
            self.assertEqual(error.exception.code, "PRODUCT_NOT_FOUND")

    async def test_detail_uses_external_id_as_public_identifier(self) -> None:
        reader = FakeCatalogReader(products=(make_product(),))
        use_case = GetCatalogProductUseCase(reader)

        result = await use_case.execute(PRODUCT_ID, correlation_id="request-1")

        self.assertEqual(result.external_id, PRODUCT_ID)
        self.assertEqual(result.category_external_id, CATEGORY_ID)
