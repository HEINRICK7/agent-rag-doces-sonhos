"""Small deterministic source fake used by catalog query and MCP tests."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from app.catalog.application.dto.catalog_queries import (
    CatalogCategory,
    CatalogProductFilters,
    CatalogSubcategory,
)
from app.catalog.domain.entities.product import Product
from app.catalog.domain.entities.product_price_option import ProductPriceOption
from app.catalog.domain.value_objects.money import Money
from app.catalog.domain.value_objects.product_availability import ProductAvailability

CATEGORY_ID = "00000000-0000-0000-0000-000000000001"
SUBCATEGORY_ID = "00000000-0000-0000-0000-000000000002"
PRODUCT_ID = "00000000-0000-0000-0000-000000000003"


def make_product(
    external_id: str = PRODUCT_ID,
    *,
    name: str = "Bolo de Milho",
    category_id: str | None = CATEGORY_ID,
    subcategory_id: str | None = SUBCATEGORY_ID,
    active: bool = True,
    amount: Decimal = Decimal("42.50"),
) -> Product:
    """Create a valid domain product without persistence or external services."""

    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    return Product(
        id=uuid4(),
        external_id=external_id,
        name=name,
        description="Bolo caseiro de milho.",
        category_external_id=category_id,
        subcategory_external_id=subcategory_id,
        is_active=active,
        availability=ProductAvailability.UNKNOWN if active else ProductAvailability.UNAVAILABLE,
        price_options=(
            ProductPriceOption(
                external_id="option-1",
                label="Unidade",
                quantity=Decimal("1"),
                unit="UN",
                price=Money(amount),
                is_default=True,
            ),
        ),
        images=(),
        created_at=now,
        updated_at=now,
        last_synced_at=now,
    )


class FakeCatalogReader:
    """In-memory read port with call tracking for behavior tests."""

    def __init__(
        self,
        *,
        categories: tuple[CatalogCategory, ...] | None = None,
        products: tuple[Product, ...] = (),
        subcategories: tuple[CatalogSubcategory, ...] | None = None,
    ) -> None:
        self.categories = categories or (
            CatalogCategory(CATEGORY_ID, "Bolos", True, 1),
            CatalogCategory("00000000-0000-0000-0000-000000000004", "Inativos", False, 2),
            CatalogCategory("00000000-0000-0000-0000-000000000005", "Tortas", True, 3),
        )
        self.products = products
        self.subcategories = subcategories or (
            CatalogSubcategory(SUBCATEGORY_ID, CATEGORY_ID, "Caseiros"),
        )
        self.last_filters: CatalogProductFilters | None = None
        self.product_list_calls = 0
        self.category_calls = 0
        self.subcategory_calls = 0

    async def list_categories(self, correlation_id: str) -> tuple[CatalogCategory, ...]:
        del correlation_id
        self.category_calls += 1
        return self.categories

    async def list_products(
        self,
        filters: CatalogProductFilters,
        correlation_id: str,
    ) -> tuple[Product, ...]:
        del correlation_id
        self.product_list_calls += 1
        self.last_filters = filters
        return self.products

    async def list_subcategories(
        self,
        category_id: str,
        correlation_id: str,
    ) -> tuple[CatalogSubcategory, ...]:
        del correlation_id
        self.subcategory_calls += 1
        return tuple(
            subcategory
            for subcategory in self.subcategories
            if subcategory.category_external_id == category_id
        )

    async def get_product(self, product_id: str, correlation_id: str) -> Product | None:
        del correlation_id
        return next(
            (product for product in self.products if product.external_id == product_id),
            None,
        )
