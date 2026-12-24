import os


class Settings:
    """Runtime configuration, read from environment variables."""

    def __init__(self) -> None:
        url = os.getenv("DATABASE_URL", "sqlite:///./supportdesk.db")
        # Hosts like Render hand out postgres:// URLs; SQLAlchemy wants an explicit driver.
        if url.startswith("postgres://"):
            url = "postgresql+psycopg2://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg2://" + url[len("postgresql://"):]
        self.database_url: str = url
        # Folder with the built frontend (frontend/dist). When set, the API also serves the UI.
        self.static_dir: str = os.getenv("STATIC_DIR", "")
        self.jwt_secret: str = os.getenv("JWT_SECRET", "dev-only-secret-change-me-in-production-0123456789")
        self.jwt_expire_minutes: int = int(os.getenv("JWT_EXPIRE_MINUTES", str(60 * 24 * 7)))
        self.cors_origins: list[str] = [
            o.strip()
            for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
            if o.strip()
        ]

        # Assistant chat. Without a key and model it runs in command mode.
        self.llm_api_key: str = os.getenv("LLM_API_KEY", "")
        self.llm_model: str = os.getenv("LLM_MODEL", "")
        self.llm_base_url: str = os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1"
        self.assistant_rate_per_minute: int = int(os.getenv("ASSISTANT_RATE_PER_MINUTE", "20"))


settings = Settings()
