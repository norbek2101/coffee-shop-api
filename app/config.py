from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    database_url: str
    jwt_secret: SecretStr = Field(min_length=32)
    celery_broker_url: str = "redis://localhost:6379/0"
    environment: Literal["development", "production"] = "development"
    notifier: Literal["console", "smtp"] = "console"
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_sender: str = ""
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def validate_delivery(self):
        if self.environment == "production" and self.notifier != "smtp":
            raise ValueError("Production requires SMTP")
        if self.notifier == "smtp" and not all(
            (
                self.smtp_host,
                self.smtp_sender,
                self.smtp_username,
                self.smtp_password.get_secret_value(),
            )
        ):
            raise ValueError("Missing SMTP credentials")
        return self
