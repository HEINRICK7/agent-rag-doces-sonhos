"""Tests for canonical product document generation."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from app.catalog.application.usecases.build_product_document import (
    BuildProductDocumentUseCase,
)
from app.catalog.domain.entities.product import Product
from app.catalog.domain.entities.product_document import ProductDocument
from app.catalog.domain.entities.product_price_option import ProductPriceOption
from app.catalog.domain.exceptions import InvalidCatalogValueError
from app.catalog.domain.value_objects.money import Money
from app.catalog.domain.value_objects.product_availability import ProductAvailability


class BuildProductDocumentTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 7, 26, 16, 0, tzinfo=UTC)
        self.product = Product(
            id=UUID("00000000-0000-0000-0000-000000000001"),
            external_id="product-1",
            name="Bolo artesanal",
            description="Bolo de chocolate",
            category_external_id="category-1",
            subcategory_external_id=None,
            is_active=True,
            availability=ProductAvailability.AVAILABLE,
            price_options=(
                ProductPriceOption(
                    external_id="price-1",
                    label="1 unidade",
                    quantity=Decimal("1"),
                    unit="UN",
                    price=Money(Decimal("10"), None),
                    is_default=True,
                ),
            ),
            images=(),
            created_at=self.now,
            updated_at=self.now,
            last_synced_at=self.now,
        )

    def test_builds_deterministic_content_and_filterable_metadata(self) -> None:
        use_case = BuildProductDocumentUseCase()

        document = use_case.execute(self.product)
        repeated = use_case.execute(self.product)

        self.assertEqual(document.content, repeated.content)
        self.assertEqual(document.document_hash, repeated.document_hash)
        self.assertEqual(document.version, 1)
        self.assertEqual(document.metadata["availability"], "available")
        self.assertEqual(document.metadata["price_min"], "10.00")
        self.assertIn("Bolo artesanal", document.content)
        self.assertIn("moeda não informada", document.content)

    def test_relevant_product_change_changes_document_hash(self) -> None:
        use_case = BuildProductDocumentUseCase()
        changed = replace(self.product, description="Bolo de chocolate com morango")

        self.assertNotEqual(
            use_case.execute(self.product).document_hash,
            use_case.execute(changed).document_hash,
        )

    def test_rejects_empty_document_and_invalid_hash(self) -> None:
        with self.assertRaises(InvalidCatalogValueError):
            ProductDocument(
                product_id=self.product.id,
                external_id="product-1",
                content=" ",
                metadata={},
                version=1,
                source_fingerprint="a" * 64,
                document_hash="b" * 64,
            )
        with self.assertRaises(InvalidCatalogValueError):
            ProductDocument(
                product_id=self.product.id,
                external_id="product-1",
                content="Produto",
                metadata={},
                version=1,
                source_fingerprint="invalid",
                document_hash="b" * 64,
            )
