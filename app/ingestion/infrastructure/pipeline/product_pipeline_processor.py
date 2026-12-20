"""Concrete mapped-product pipeline assembled from application stages."""

import logging
from collections.abc import Mapping
from dataclasses import replace

from app.catalog.application.exceptions import ImageStorageError
from app.catalog.application.ports.image_storage import ImageStorage
from app.catalog.application.usecases.build_product_from_import import (
    BuildProductFromImportUseCase,
)
from app.catalog.domain.entities.product_sync import ProductUpsertResult
from app.catalog.domain.repositories.product_repository import ProductRepository
from app.ingestion.application.ports.catalog_item_processor import CatalogItemProcessor
from app.ingestion.application.usecases.normalize_product import NormalizeProductUseCase
from app.ingestion.infrastructure.external_api.mapper import map_external_product

logger = logging.getLogger(__name__)


class ProductPipelineProcessor(CatalogItemProcessor):
    """Map and normalize one product before future persistence and indexing stages."""

    def __init__(
        self,
        normalizer: NormalizeProductUseCase,
        product_builder: BuildProductFromImportUseCase,
        products: ProductRepository,
        image_storage: ImageStorage | None = None,
    ) -> None:
        self._normalizer = normalizer
        self._product_builder = product_builder
        self._products = products
        self._image_storage = image_storage

    async def process(
        self,
        payload: Mapping[str, object],
        correlation_id: str,
    ) -> ProductUpsertResult:
        mapped = map_external_product(payload)
        normalized = self._normalizer.execute(mapped)
        product = self._product_builder.execute(normalized)
        result = await self._products.upsert_incremental(product)
        if self._image_storage is None or result.change.value == "unchanged":
            return result

        stored_images = []
        for image in result.product.images:
            try:
                stored = await self._image_storage.store(
                    result.product.id,
                    image,
                    correlation_id,
                )
            except ImageStorageError as error:
                logger.warning(
                    "image storage fallback external_url=%s product=%s reason=%s",
                    image.source_url,
                    result.product.external_id,
                    error,
                )
                stored_images.append(image)
            else:
                stored_images.append(
                    replace(
                        image,
                        storage_key=stored.storage_key,
                        content_type=stored.content_type,
                        size_bytes=stored.size_bytes,
                        checksum_sha256=stored.checksum_sha256,
                    )
                )

        stored_product = replace(result.product, images=tuple(stored_images))
        persisted = await self._products.upsert_incremental(stored_product)
        return replace(
            persisted,
            change=result.change,
            previous_fingerprint=result.previous_fingerprint,
            current_fingerprint=result.current_fingerprint,
        )
