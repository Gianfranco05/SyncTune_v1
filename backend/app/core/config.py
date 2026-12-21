from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Spotify (required)
    spotify_client_id: str
    spotify_client_secret: str
    spotify_redirect_uri: str

    # YouTube Data API v3 (required) — API key, used for public video/
    # playlist metadata lookups that don't need a signed-in user.
    youtube_api_key: str

    # Signs the session cookie AND derives the Fernet key that encrypts
    # OAuth tokens at rest (see core/crypto.py). Keep this secret.
    secret_key: str

    # Frontend origin, for CORS and post-login redirect.
    frontend_origin: str

    # PostgreSQL, psycopg2 driver, e.g.:
    # postgresql+psycopg2://synctune:synctune@localhost:5434/synctune
    database_url: str

    # Google OAuth (FASE 5) — optional: only "Conectar YouTube" needs these.
    # Everything else (Spotify, video/playlist lookups via youtube_api_key)
    # works fine if they're left unset.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None

    # On when the app is reachable from the internet (docs/DEPLOY.md): the
    # session cookie only travels over HTTPS, /docs is off and security
    # headers are sent.
    production: bool = False

    # Comma-separated Spotify user ids allowed to log in. Empty: anyone
    # Spotify lets through (its own allowlist, up to 5 users).
    allowed_spotify_ids: str = ""

    # Folder with the built frontend, to serve it from this same server.
    # Unset in local development, where Vite serves it.
    static_dir: str | None = None

    @property
    def allowed_spotify_id_set(self) -> set[str]:
        return {i.strip() for i in self.allowed_spotify_ids.split(",") if i.strip()}

    @model_validator(mode="after")
    def _production_is_safe(self) -> "Settings":
        if self.production:
            if len(self.secret_key) < 32:
                raise ValueError("SECRET_KEY debe tener al menos 32 caracteres en producción.")
            if not self.frontend_origin.startswith("https://"):
                raise ValueError("FRONTEND_ORIGIN debe empezar con https:// en producción.")
        return self


settings = Settings()
