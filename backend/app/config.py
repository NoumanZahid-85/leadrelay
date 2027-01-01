from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    business_id: str = Field(default="demo", pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    database_url: str = "sqlite:///./leadrelay.db"
    internal_signing_key: str = Field(min_length=32)
    n8n_signing_key: str = Field(min_length=32)
    n8n_ingest_url: str = ""
    allowed_origin: str = "http://127.0.0.1:5173"
    demo_enabled: bool = True
    crm_mode: str = "mock"
    messaging_mode: str = "mock"
    daily_session_limit: int = Field(default=50, ge=1, le=50)
    session_seconds: int = Field(default=900, ge=60, le=900)

    @model_validator(mode="after")
    def mock_only(self):
        if self.crm_mode != "mock" or self.messaging_mode != "mock":
            raise ValueError("This public demo supports mock providers only")
        if self.internal_signing_key == self.n8n_signing_key:
            raise ValueError("Use separate signing keys for each direction")
        if self.n8n_ingest_url and not self.n8n_ingest_url.startswith("https://"):
            raise ValueError("n8n ingest requires HTTPS")
        return self
