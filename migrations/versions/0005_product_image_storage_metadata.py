"""Persist metadata for images copied to object storage."""

from typing import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0005_product_image_storage_metadata"
down_revision: str | None = "0004_incremental_sync_evidence"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("product_images", sa.Column("content_type", sa.String(length=100)))
    op.add_column("product_images", sa.Column("size_bytes", sa.Integer()))
    op.add_column("product_images", sa.Column("checksum_sha256", sa.String(length=64)))


def downgrade() -> None:
    op.drop_column("product_images", "checksum_sha256")
    op.drop_column("product_images", "size_bytes")
    op.drop_column("product_images", "content_type")
