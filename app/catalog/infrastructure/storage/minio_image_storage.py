"""MinIO-backed product image storage with defensive HTTP downloads."""

from __future__ import annotations

import asyncio
import hashlib
import io
from collections.abc import Iterable
from uuid import UUID

import httpx
from minio import Minio
from minio.error import S3Error

from app.catalog.application.exceptions import ImageStorageError
from app.catalog.application.ports.image_storage import ImageStorage, StoredImage
from app.catalog.domain.entities.product_image import ProductImage


class MinioImageStorage(ImageStorage):
    """Copy valid remote images to a deterministic object key in MinIO."""

    def __init__(
        self,
        minio: Minio,
        bucket: str,
        *,
        timeout_seconds: float = 10.0,
        max_bytes: int = 10_000_000,
        allowed_content_types: Iterable[str] = (
            "image/gif",
            "image/jpeg",
            "image/png",
            "image/webp",
        ),
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._minio = minio
        self._bucket = bucket
        self._max_bytes = max_bytes
        self._allowed_content_types = {item.strip().lower() for item in allowed_content_types}
        self._http_client = http_client or httpx.AsyncClient(
            timeout=timeout_seconds,
            follow_redirects=True,
        )
        self._owns_http_client = http_client is None

    async def store(
        self,
        product_id: UUID,
        image: ProductImage,
        correlation_id: str,
    ) -> StoredImage:
        try:
            content_type, content, checksum = await self._download(image, correlation_id)
            storage_key = _storage_key(product_id, checksum, content_type)
            if not await asyncio.to_thread(self._exists, storage_key):
                await asyncio.to_thread(
                    self._minio.put_object,
                    self._bucket,
                    storage_key,
                    io.BytesIO(content),
                    len(content),
                    content_type,
                )
            return StoredImage(
                storage_key=storage_key,
                content_type=content_type,
                size_bytes=len(content),
                checksum_sha256=checksum,
            )
        except ImageStorageError:
            raise
        except Exception as error:
            raise ImageStorageError("Falha ao armazenar imagem do produto.") from error

    async def _download(self, image: ProductImage, correlation_id: str) -> tuple[str, bytes, str]:
        try:
            async with self._http_client.stream(
                "GET",
                image.source_url,
                headers={"X-Correlation-ID": correlation_id},
            ) as response:
                if response.status_code >= 400:
                    raise ImageStorageError(
                        f"Origem da imagem respondeu HTTP {response.status_code}."
                    )
                content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
                if content_type not in self._allowed_content_types:
                    raise ImageStorageError("Content type de imagem não permitido.")
                content_length = response.headers.get("content-length")
                if content_length is not None and _content_length(content_length) > self._max_bytes:
                    raise ImageStorageError("Imagem excede o tamanho máximo permitido.")

                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > self._max_bytes:
                        raise ImageStorageError("Imagem excede o tamanho máximo permitido.")
                    chunks.append(chunk)
        except ImageStorageError:
            raise
        except httpx.HTTPError as error:
            raise ImageStorageError("Não foi possível baixar a imagem.") from error
        content = b"".join(chunks)
        if not content:
            raise ImageStorageError("Imagem vazia não pode ser armazenada.")
        return content_type, content, hashlib.sha256(content).hexdigest()

    def _exists(self, storage_key: str) -> bool:
        try:
            self._minio.stat_object(self._bucket, storage_key)
        except (FileNotFoundError, S3Error) as error:
            if isinstance(error, FileNotFoundError) or getattr(error, "code", "") in {
                "NoSuchKey",
                "NoSuchObject",
                "NotFound",
            }:
                return False
            raise
        return True

    async def close(self) -> None:
        if self._owns_http_client:
            await self._http_client.aclose()


def _content_length(value: str) -> int:
    try:
        length = int(value)
    except ValueError as error:
        raise ImageStorageError("Content-Length da imagem inválido.") from error
    if length < 0:
        raise ImageStorageError("Content-Length da imagem inválido.")
    return length


def _storage_key(product_id: UUID, checksum: str, content_type: str) -> str:
    extension = {
        "image/gif": ".gif",
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }[content_type]
    return f"products/{product_id}/{checksum}{extension}"
