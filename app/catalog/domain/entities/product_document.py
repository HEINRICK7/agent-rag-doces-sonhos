"""Canonical searchable representation of a catalog product."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from app.catalog.domain.exceptions import InvalidCatalogValueError

DocumentMetadataValue = str | int | bool


@dataclass(frozen=True, slots=True)
class ProductDocument:
    """Versioned product text and filterable metadata before embedding."""

    product_id: UUID
    external_id: str
    content: str
    metadata: Mapping[str, DocumentMetadataValue]
    version: int
    source_fingerprint: str
    document_hash: str

    def __post_init__(self) -> None:
        if not self.external_id.strip():
            raise InvalidCatalogValueError(
                "product_document.external_id",
                "identificador obrigatório.",
            )
        if not self.content.strip():
            raise InvalidCatalogValueError(
                "product_document.content",
                "documento não pode ser vazio.",
            )
        if self.version < 1:
            raise InvalidCatalogValueError("product_document.version", "versão deve ser positiva.")
        if not re.fullmatch(r"[0-9a-f]{64}", self.source_fingerprint):
            raise InvalidCatalogValueError(
                "product_document.source_fingerprint",
                "fingerprint SHA-256 inválida.",
            )
        if not re.fullmatch(r"[0-9a-f]{64}", self.document_hash):
            raise InvalidCatalogValueError(
                "product_document.document_hash",
                "hash SHA-256 inválido.",
            )
