"""The only module that reads configuration: CLI flags, env vars, .env and a TOML file."""

from pathlib import Path
from typing import Literal, override

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)


class StoreSettings(BaseModel):
    path: Path = Field(
        default=Path("data/app.db"), description="SQLite file for results."
    )
    timeout_s: float = Field(default=5.0, description="Seconds to wait for a lock.")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="YOURPKG_",  # YOURPKG_SOURCE=jsonl
        env_nested_delimiter="__",  # YOURPKG_STORE__TIMEOUT_S=3
        env_file=".env",  # git-ignored; for local secrets
        toml_file="yourpkg.toml",  # checked-in defaults
        extra="forbid",  # a typo in config fails at startup
    )

    # More adapters can be added, so this is a Literal. A setting that can only ever have two
    # values is a bool named for what true means: layout_is_horizontal: bool, set with
    # YOURPKG_LAYOUT_IS_HORIZONTAL=true, never a Literal["horizontal", "vertical"]. Use the
    # verb that reads true (is_, has_, uses_, allows_, requires_, skips_, sends_, causes_).
    source: Literal["fake", "jsonl"] = Field(
        default="fake", description="Which ItemSource adapter to use."
    )
    api_key: SecretStr | None = Field(
        default=None, description="Never logged; read with .get_secret_value()."
    )
    store: StoreSettings = StoreSettings()

    @classmethod
    @override  # ty's missing-override-decorator rule requires it
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Highest priority first. With CliApp.run, CLI flags arrive as init args, so they win.
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            TomlConfigSettingsSource(settings_cls),
            file_secret_settings,
        )
