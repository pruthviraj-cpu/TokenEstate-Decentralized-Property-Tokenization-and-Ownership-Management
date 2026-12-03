"""Central application settings (env vars / backend/.env)."""
import json
import logging
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("tokenestate.settings")

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEV_JWT_SECRET = "tokenestate-dev-only-jwt-secret-do-not-use-in-production"


class Settings(BaseSettings):
    # ---- application
    app_env: str = Field(default="development", pattern="^(development|test|production)$")
    database_url: str = "postgresql+asyncpg://postgres:password@localhost:5432/tokenestate"
    jwt_secret: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    seed_demo_users: bool | None = None  # default: on outside production
    auto_migrate: bool = True
    public_app_url: str = "http://localhost:5173"

    # ---- blockchain
    blockchain_service: str = Field(default="mock", pattern="^(mock|polygon)$")
    polygon_rpc_url: str = ""
    polygon_chain_id: int = 31337
    registrar_private_key: str = ""  # backend relayer key (holds REGISTRAR/OFFICER/MINTER/RECORDER roles)
    polygon_explorer_url: str = "https://amoy.polygonscan.com"
    blockchain_confirmation_timeout: int = 120
    blockchain_poll_interval: float = 1.0
    deployment_manifest: str = ""  # default: ../contracts/deployments/<chain_id>.json
    property_registry_address: str = ""
    document_registry_address: str = ""
    title_nft_address: str = ""
    escrow_manager_address: str = ""
    lien_registry_address: str = ""
    eas_address: str = ""

    # ---- indexer
    indexer_poll_seconds: float = 3.0
    indexer_batch_blocks: int = 2000
    indexer_confirmations: int | None = None  # default: 0 on 31337, 5 elsewhere
    indexer_reorg_depth: int = 10
    indexer_embedded: bool = True  # run the indexer inside the API process (use indexer_main.py in production)

    # ---- documents / forensics
    forensics_light: bool = False  # skip CLIP + Gemini (CI / low-resource machines)
    max_upload_mb: int = 15
    required_doc_types: str = "DEED,SEVEN_TWELVE"

    # ---- geospatial
    overlap_tolerance: float = 0.02
    area_mismatch_tolerance: float = 0.10

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # ------------------------------------------------------------------ derived
    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def effective_jwt_secret(self) -> str:
        return self.jwt_secret or DEV_JWT_SECRET

    @property
    def should_seed_demo_users(self) -> bool:
        return (not self.is_production) if self.seed_demo_users is None else self.seed_demo_users

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def required_doc_type_list(self) -> list[str]:
        return [t.strip().upper() for t in self.required_doc_types.split(",") if t.strip()]

    @property
    def effective_confirmations(self) -> int:
        if self.indexer_confirmations is not None:
            return self.indexer_confirmations
        return 0 if self.polygon_chain_id == 31337 else 5

    def manifest_path(self) -> Path:
        if self.deployment_manifest:
            p = Path(self.deployment_manifest)
            return p if p.is_absolute() else (BACKEND_DIR / p).resolve()
        return (BACKEND_DIR.parent / "contracts" / "deployments" / f"{self.polygon_chain_id}.json").resolve()

    def load_manifest(self) -> dict:
        path = self.manifest_path()
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def validate_for_startup(self) -> None:
        """Refuse unsafe production configurations; warn loudly in development."""
        problems = []
        if self.is_production:
            if not self.jwt_secret or self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32:
                problems.append("JWT_SECRET must be set to a random value of at least 32 characters")
            if self.blockchain_service == "mock":
                problems.append("BLOCKCHAIN_SERVICE=mock is not allowed in production")
            if "*" in self.cors_origin_list:
                problems.append("CORS_ORIGINS must list explicit origins in production")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))
        if not self.jwt_secret:
            log.warning("JWT_SECRET is not set: using the built-in development secret.")
        if self.blockchain_service == "mock":
            log.warning("BLOCKCHAIN_SERVICE=mock: blockchain calls are simulated in memory.")


@lru_cache
def get_settings() -> Settings:
    return Settings()
