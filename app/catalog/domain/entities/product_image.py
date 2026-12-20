"""Product image metadata independent from its future storage adapter."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.catalog.domain.exceptions import InvalidCatalogValueError


@dataclass(frozen=True, slots=True)
class ProductImage:
    """External image reference and optional metadata from internal storage."""

    source_url: str
    position: int
    is_primary: bool
    storage_key: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    checksum_sha256: str | None = None

    def __post_init__(self) -> None:
        normalized_url = self.source_url.strip()
        try:
            parts = urlsplit(normalized_url)
        except ValueError as error:
            raise InvalidCatalogValueError(
                "product_image.source_url",
                "URL inválida.",
            ) from error
        if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
            raise InvalidCatalogValueError(
                "product_image.source_url",
                "URL absoluta HTTP(S) obrigatória.",
            )
        if self.position < 0:
            raise InvalidCatalogValueError(
                "product_image.position",
                "posição não pode ser negativa.",
            )
        normalized_key = self.storage_key.strip() if self.storage_key else None
        normalized_content_type = self.content_type.strip().lower() if self.content_type else None
        if normalized_content_type is not None and not normalized_content_type.startswith("image/"):
            raise InvalidCatalogValueError(
                "product_image.content_type",
                "content type de imagem obrigatório.",
            )
        if self.size_bytes is not None and self.size_bytes < 0:
            raise InvalidCatalogValueError(
                "product_image.size_bytes",
                "tamanho não pode ser negativo.",
            )
        normalized_checksum = self.checksum_sha256.lower() if self.checksum_sha256 else None
        if normalized_checksum is not None and not re.fullmatch(
            r"[0-9a-f]{64}", normalized_checksum
        ):
            raise InvalidCatalogValueError(
                "product_image.checksum_sha256",
                "checksum SHA-256 inválido.",
            )
        object.__setattr__(self, "source_url", normalized_url)
        object.__setattr__(self, "storage_key", normalized_key or None)
        object.__setattr__(self, "content_type", normalized_content_type or None)
        object.__setattr__(self, "checksum_sha256", normalized_checksum or None)
