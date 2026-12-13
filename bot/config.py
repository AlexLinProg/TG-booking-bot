from zoneinfo import ZoneInfo

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

TOKEN_PLACEHOLDER = "your_token_here"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8",
                                      extra="ignore", populate_by_name=True)

    bot_token: str = ""
    admin_ids_raw: str = Field("", alias="ADMIN_IDS")
    tz_name: str = Field("Europe/Moscow", alias="TZ")
    database_url: str = "sqlite+aiosqlite:///data/bot.db"
    catalog_path: str = "config/business.yaml"
    payments_enabled: bool = False
    log_level: str = "INFO"

    @property
    def admin_ids(self) -> set[int]:
        ids = set()
        for part in self.admin_ids_raw.replace(";", ",").split(","):
            part = part.strip()
            if part.lstrip("-").isdigit():
                ids.add(int(part))
        return ids

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.tz_name)


class ConfigError(Exception):
    pass


def check_settings(settings: Settings) -> None:
    """Падаем сразу и понятно, а не где-то в глубине aiogram."""
    token = settings.bot_token.strip()
    if not token or token == TOKEN_PLACEHOLDER:
        raise ConfigError("Не задан BOT_TOKEN. Скопируйте .env.example в .env и впишите токен от @BotFather")
    if ":" not in token:
        raise ConfigError("BOT_TOKEN выглядит неправильно, должен быть вида 123456:ABC...")
    if not settings.admin_ids:
        raise ConfigError("Не задан ADMIN_IDS: без админов некому подтверждать записи")
    try:
        settings.tz
    except Exception:
        raise ConfigError(f"Неизвестный часовой пояс TZ={settings.tz_name}, пример: Europe/Moscow")
