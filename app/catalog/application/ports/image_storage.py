"""Storage contract for product media."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.catalog.domain.entities.product_image import ProductImage


@dataclass(frozen=True, slots=True)
class StoredImage:
    """Validated metadata returned after an image is stored."""

    storage_key: str
    content_type: str
    size_bytes: int
    checksum_sha256: str


class ImageStorage(Protocol):
    """Download and persist one product image."""

    async def store(
        self,
        product_id: UUID,
        image: ProductImage,
        correlation_id: str,
    ) -> StoredImage: ...

    async def close(self) -> None: ...
