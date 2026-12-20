"""Build the canonical text and metadata consumed by search and RAG."""

import hashlib
import json
from decimal import Decimal

from app.catalog.domain.entities.product import Product
from app.catalog.domain.entities.product_document import ProductDocument
from app.catalog.domain.services.product_fingerprint import fingerprint_product


class BuildProductDocumentUseCase:
    """Generate deterministic product documents without external dependencies."""

    def execute(self, product: Product) -> ProductDocument:
        source_fingerprint = fingerprint_product(product)
        metadata = _metadata(product)
        content = _content(product)
        canonical = json.dumps(
            {"content": content, "metadata": metadata, "version": 1},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        document_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return ProductDocument(
            product_id=product.id,
            external_id=product.external_id,
            content=content,
            metadata=metadata,
            version=1,
            source_fingerprint=source_fingerprint,
            document_hash=document_hash,
        )


def _content(product: Product) -> str:
    prices = "\n".join(
        f"- {_text(option.label or 'Opção')}: {_decimal(option.quantity)} {option.unit} — "
        f"{_decimal(option.price.amount)} {option.price.currency or 'moeda não informada'}"
        for option in product.price_options
    )
    category = product.category_external_id or "Categoria não informada"
    return "\n".join(
        (
            f"Produto: {product.name}",
            f"Descrição: {product.description}",
            f"Categoria: {category}",
            f"Disponibilidade: {product.availability.value}",
            "Opções de preço:",
            prices,
        )
    )


def _metadata(product: Product) -> dict[str, str | int | bool]:
    amounts = [option.price.amount for option in product.price_options]
    return {
        "external_id": product.external_id,
        "category_external_id": product.category_external_id or "",
        "subcategory_external_id": product.subcategory_external_id or "",
        "availability": product.availability.value,
        "is_active": product.is_active,
        "price_min": _decimal(min(amounts)),
        "price_max": _decimal(max(amounts)),
        "image_count": len(product.images),
    }


def _decimal(value: Decimal) -> str:
    return format(value, "f")


def _text(value: str) -> str:
    return " ".join(value.split())
