"""Tests for defensive image download and MinIO object naming."""

import unittest
from uuid import UUID

import httpx
from app.catalog.application.exceptions import ImageStorageError
from app.catalog.domain.entities.product_image import ProductImage
from app.catalog.infrastructure.storage.minio_image_storage import MinioImageStorage


class FakeMinio:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.put_count = 0

    def stat_object(self, bucket: str, key: str) -> object:
        del bucket
        if key not in self.objects:
            raise FileNotFoundError(key)
        return object()

    def put_object(
        self,
        bucket: str,
        key: str,
        data: object,
        length: int,
        content_type: str,
    ) -> None:
        del bucket, content_type
        self.put_count += 1
        content = data.read()  # type: ignore[attr-defined]
        assert isinstance(content, bytes)
        assert len(content) == length
        self.objects[key] = content


class MinioImageStorageTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_validates_download_hashes_and_deduplicates_object(self) -> None:
        content = b"fake-png-content"
        requests: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                headers={"content-type": "image/png", "content-length": str(len(content))},
                content=content,
                request=request,
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        minio = FakeMinio()
        storage = MinioImageStorage(
            minio,  # type: ignore[arg-type]
            "products",
            http_client=client,
        )
        image = ProductImage("https://cdn.example.com/product.png", 0, True)

        first = await storage.store(UUID(int=1), image, "corr-1")
        second = await storage.store(UUID(int=1), image, "corr-2")
        await storage.close()

        self.assertEqual(first, second)
        self.assertEqual(first.content_type, "image/png")
        self.assertEqual(first.size_bytes, len(content))
        self.assertEqual(len(first.checksum_sha256), 64)
        self.assertEqual(minio.put_count, 1)
        self.assertEqual(requests[0].headers["X-Correlation-ID"], "corr-1")
        self.assertEqual(requests[1].headers["X-Correlation-ID"], "corr-2")

    async def test_rejects_unsupported_content_type_and_oversized_content(self) -> None:
        def unsupported(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, headers={"content-type": "text/html"}, content=b"html")

        client = httpx.AsyncClient(transport=httpx.MockTransport(unsupported))
        storage = MinioImageStorage(FakeMinio(), "products", http_client=client, max_bytes=3)  # type: ignore[arg-type]
        image = ProductImage("https://cdn.example.com/product.png", 0, True)

        with self.assertRaises(ImageStorageError):
            await storage.store(UUID(int=1), image, "corr")
        await storage.close()

        def oversized(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"content-type": "image/png", "content-length": "4"},
                content=b"1234",
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(oversized))
        storage = MinioImageStorage(FakeMinio(), "products", http_client=client, max_bytes=3)  # type: ignore[arg-type]
        with self.assertRaises(ImageStorageError):
            await storage.store(UUID(int=1), image, "corr")
        await storage.close()
