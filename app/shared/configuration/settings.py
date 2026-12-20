"""Validated application settings."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration loaded from environment variables and optional .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "agent-rag-doces-sonhos"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_debug: bool = True
    api_prefix: str = "/api/v1"
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/app"
    redis_url: str = "redis://localhost:6379/0"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minio"
    minio_secret_key: str = "minio-secret"
    minio_secure: bool = False
    minio_bucket: str = "products"
    image_download_timeout_seconds: float = 10.0
    image_max_bytes: int = 10_000_000
    image_allowed_content_types: str = "image/gif,image/jpeg,image/png,image/webp"
    external_api_base_url: str | None = None
    external_api_products_path: str = "/products"
    external_api_auth_mode: Literal["none", "bearer", "api_key"] = "none"
    external_api_token: SecretStr | None = None
    external_api_api_key_header: str = "X-API-Key"
    external_api_timeout_seconds: float = 10.0
    external_api_retry_attempts: int = 3
    external_api_retry_backoff_seconds: float = 0.25
    external_api_max_retry_delay: float = 5.0
    external_api_pagination_mode: Literal["none", "page", "offset", "cursor", "link"] = "none"
    external_api_page_size: int = 100
    external_api_max_pages: int = 1000
    external_api_page_param: str = "page"
    external_api_offset_param: str = "offset"
    external_api_limit_param: str = "limit"
    external_api_cursor_param: str = "cursor"
    external_api_items_key: str = "items"
    external_api_has_more_key: str = "has_more"
    external_api_next_cursor_key: str = "next_cursor"
    external_api_total_key: str = "total"
    external_api_infer_has_more_from_page_size: bool = False
    external_api_max_response_bytes: int = 5_000_000
    catalog_mcp_image_site_base_url: str = "https://doces-sonhos.otimizanegocio.com"
    catalog_mcp_bearer_token: SecretStr | None = None
    catalog_mcp_allowed_hosts: str = "localhost,127.0.0.1"
    catalog_mcp_allowed_origins: str = ""
    catalog_mcp_default_limit: int = 10
    catalog_mcp_max_limit: int = 50
    catalog_mcp_categories_default_limit: int = 100
    catalog_mcp_categories_max_limit: int = 200
    catalog_mcp_max_source_products: int = 5_000
    catalog_mcp_max_source_categories: int = 1_000
    catalog_mcp_max_request_body_bytes: int = 1_048_576
    catalog_mcp_max_response_bytes: int = 131_072
    catalog_mcp_request_timeout_seconds: float = 45.0
    catalog_mcp_rate_limit_per_minute: int = 120
    catalog_mcp_max_concurrent_tools: int = 8
    log_level: str = "INFO"
    cors_origins: list[str] = Field(default_factory=list)
    docs_enabled: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("catalog_mcp_bearer_token", mode="before")
    @classmethod
    def normalize_catalog_mcp_token(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("catalog_mcp_bearer_token")
    @classmethod
    def validate_catalog_mcp_token(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            token = value.get_secret_value()
            if len(token) < 32:
                raise ValueError("CATALOG_MCP_BEARER_TOKEN deve ter ao menos 32 caracteres")
            if not token.isascii() or any(character.isspace() for character in token):
                raise ValueError("CATALOG_MCP_BEARER_TOKEN deve ser ASCII e não conter espaços")
        return value

    @field_validator("catalog_mcp_allowed_hosts")
    @classmethod
    def validate_catalog_mcp_allowed_hosts(cls, value: str) -> str:
        hosts = [host.strip().lower().rstrip(".") for host in value.split(",") if host.strip()]
        if not hosts or any("/" in host or "@" in host for host in hosts):
            raise ValueError(
                "CATALOG_MCP_ALLOWED_HOSTS deve conter hostnames separados por vírgula"
            )
        return ",".join(dict.fromkeys(hosts))

    @field_validator("catalog_mcp_allowed_origins")
    @classmethod
    def validate_catalog_mcp_allowed_origins(cls, value: str) -> str:
        origins = [
            origin.strip().lower().rstrip("/") for origin in value.split(",") if origin.strip()
        ]
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError("CATALOG_MCP_ALLOWED_ORIGINS contém uma origem inválida")
        return ",".join(dict.fromkeys(origins))

    @field_validator("api_prefix")
    @classmethod
    def validate_api_prefix(cls, value: str) -> str:
        if not value.startswith("/"):
            raise ValueError("API_PREFIX deve começar com '/'")
        return value.rstrip("/")

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL inválido")
        return normalized

    @field_validator("database_url", "redis_url")
    @classmethod
    def validate_connection_url(cls, value: str) -> str:
        if "://" not in value or not value.split("://", 1)[1]:
            raise ValueError("URL de conexão inválida")
        return value

    @field_validator("minio_endpoint", "minio_access_key", "minio_secret_key", "minio_bucket")
    @classmethod
    def validate_required_infrastructure_value(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Configuração de infraestrutura obrigatória")
        return normalized

    @field_validator("image_allowed_content_types")
    @classmethod
    def validate_image_content_types(cls, value: str) -> str:
        values = [item.strip().lower() for item in value.split(",") if item.strip()]
        if not values or any(not item.startswith("image/") for item in values):
            raise ValueError("IMAGE_ALLOWED_CONTENT_TYPES deve conter apenas imagens")
        return ",".join(dict.fromkeys(values))

    @field_validator("image_download_timeout_seconds")
    @classmethod
    def validate_image_timeout(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("IMAGE_DOWNLOAD_TIMEOUT_SECONDS deve ser positiva")
        return value

    @field_validator("image_max_bytes")
    @classmethod
    def validate_image_max_bytes(cls, value: int) -> int:
        if value < 1:
            raise ValueError("IMAGE_MAX_BYTES deve ser positivo")
        return value

    @field_validator("external_api_base_url", "external_api_token", mode="before")
    @classmethod
    def normalize_optional_external_value(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("external_api_base_url")
    @classmethod
    def validate_external_api_base_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("http://", "https://")):
            raise ValueError("EXTERNAL_API_BASE_URL deve usar http ou https")
        return value.rstrip("/") if value else None

    @field_validator("catalog_mcp_image_site_base_url")
    @classmethod
    def validate_catalog_mcp_image_site_base_url(cls, value: str) -> str:
        normalized = value.strip().rstrip("/")
        parsed = urlsplit(normalized)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("CATALOG_MCP_IMAGE_SITE_BASE_URL deve ser uma origem HTTP(S)")
        return normalized

    @field_validator("external_api_products_path")
    @classmethod
    def validate_external_api_path(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("EXTERNAL_API_PRODUCTS_PATH não pode ser vazio")
        return f"/{normalized.lstrip('/')}"

    @field_validator(
        "external_api_api_key_header",
        "external_api_page_param",
        "external_api_offset_param",
        "external_api_limit_param",
        "external_api_cursor_param",
        "external_api_items_key",
        "external_api_has_more_key",
        "external_api_next_cursor_key",
        "external_api_total_key",
    )
    @classmethod
    def validate_external_api_field_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Nome de campo da API externa não pode ser vazio")
        return normalized

    @field_validator(
        "external_api_timeout_seconds",
        "external_api_retry_backoff_seconds",
        "external_api_max_retry_delay",
    )
    @classmethod
    def validate_positive_external_duration(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("Duração da API externa deve ser positiva")
        return value

    @field_validator(
        "external_api_retry_attempts", "external_api_page_size", "external_api_max_pages"
    )
    @classmethod
    def validate_positive_external_count(cls, value: int) -> int:
        if value < 1:
            raise ValueError("Contagem da API externa deve ser positiva")
        return value

    @field_validator("external_api_page_size")
    @classmethod
    def validate_external_page_size(cls, value: int) -> int:
        if value > 500:
            raise ValueError("EXTERNAL_API_PAGE_SIZE não pode exceder 500")
        return value

    @field_validator("external_api_max_response_bytes")
    @classmethod
    def validate_external_api_max_response_bytes(cls, value: int) -> int:
        if not 1_024 <= value <= 50_000_000:
            raise ValueError("EXTERNAL_API_MAX_RESPONSE_BYTES deve ficar entre 1024 e 50000000")
        return value

    @field_validator(
        "catalog_mcp_default_limit",
        "catalog_mcp_max_limit",
        "catalog_mcp_categories_default_limit",
        "catalog_mcp_categories_max_limit",
        "catalog_mcp_max_source_products",
        "catalog_mcp_max_source_categories",
        "catalog_mcp_rate_limit_per_minute",
        "catalog_mcp_max_concurrent_tools",
    )
    @classmethod
    def validate_catalog_mcp_positive_limits(cls, value: int) -> int:
        if value < 1:
            raise ValueError("Os limites operacionais do MCP devem ser positivos")
        return value

    @field_validator("catalog_mcp_request_timeout_seconds")
    @classmethod
    def validate_catalog_mcp_timeout(cls, value: float) -> float:
        if not 0 < value <= 60:
            raise ValueError("CATALOG_MCP_REQUEST_TIMEOUT_SECONDS deve estar entre 0 e 60")
        return value

    @field_validator("catalog_mcp_max_response_bytes", "catalog_mcp_max_request_body_bytes")
    @classmethod
    def validate_catalog_mcp_positive_bytes(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Os limites de bytes do MCP devem ser positivos")
        return value

    @field_validator("catalog_mcp_max_request_body_bytes")
    @classmethod
    def validate_catalog_mcp_body_limit(cls, value: int) -> int:
        if value > 4_194_304:
            raise ValueError("CATALOG_MCP_MAX_REQUEST_BODY_BYTES não pode exceder 4 MiB")
        return value

    @field_validator("catalog_mcp_max_response_bytes")
    @classmethod
    def validate_catalog_mcp_response_limit(cls, value: int) -> int:
        if value > 1_048_576:
            raise ValueError("CATALOG_MCP_MAX_RESPONSE_BYTES não pode exceder 1 MiB")
        return value

    @model_validator(mode="after")
    def validate_catalog_mcp_range(self) -> "Settings":
        if (
            self.catalog_mcp_max_limit > 50
            or self.catalog_mcp_default_limit > self.catalog_mcp_max_limit
        ):
            raise ValueError("CATALOG_MCP_MAX_LIMIT deve ser até 50 e cobrir o limite padrão")
        if (
            self.catalog_mcp_categories_max_limit > 1_000
            or self.catalog_mcp_categories_default_limit > self.catalog_mcp_categories_max_limit
        ):
            raise ValueError(
                "CATALOG_MCP_CATEGORIES_MAX_LIMIT deve ser até 1000 e cobrir o limite padrão"
            )
        if self.catalog_mcp_max_source_products > 50_000:
            raise ValueError("CATALOG_MCP_MAX_SOURCE_PRODUCTS não pode exceder 50000")
        if self.catalog_mcp_max_source_categories > 10_000:
            raise ValueError("CATALOG_MCP_MAX_SOURCE_CATEGORIES não pode exceder 10000")
        if self.catalog_mcp_rate_limit_per_minute > 10_000:
            raise ValueError("CATALOG_MCP_RATE_LIMIT_PER_MINUTE não pode exceder 10000")
        if self.catalog_mcp_max_concurrent_tools > 128:
            raise ValueError("CATALOG_MCP_MAX_CONCURRENT_TOOLS não pode exceder 128")
        return self

    @field_validator("app_debug")
    @classmethod
    def validate_debug_in_production(cls, value: bool, info: ValidationInfo) -> bool:
        data = info.data
        if data.get("app_env") == "production" and value:
            raise ValueError("APP_DEBUG não pode ser true em produção")
        return value

    @field_validator("docs_enabled")
    @classmethod
    def validate_docs_in_production(cls, value: bool, info: ValidationInfo) -> bool:
        data = info.data
        if data.get("app_env") == "production" and value:
            raise ValueError("DOCS_ENABLED deve ser false em produção")
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-level settings instance."""

    return Settings()
