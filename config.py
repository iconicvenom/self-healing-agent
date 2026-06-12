from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    GITHUB_TOKEN: str
    GITHUB_REPO: str
    ANTHROPIC_API_KEY: str
    SLACK_WEBHOOK_URL: str
    WEBHOOK_SECRET: str
    BASE_BRANCH: str = "main"


settings = Settings()
