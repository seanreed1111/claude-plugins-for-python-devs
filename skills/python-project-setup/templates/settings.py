"""The only module that reads configuration: CLI flags, env vars, .env and a TOML file.

Priority, highest first (the waterfall):

1. CLI flags (with ``CliApp.run``).
2. Real process environment variables (a secret store or CI wins over a file).
3. The nearest ``.env``, found by pydantic-settings' own ``env_file_depth``: the
   current directory, then its parent, then the parent's parent, one at a time, up
   to ``DOTENV_SEARCH_DEPTH`` parents. The first one found is used on its own
   (files are never merged). A value in ``.env`` always beats a value passed in
   code, as ``Settings(...)`` arguments.
4. Arguments passed to ``Settings(...)`` in code.
5. The checked-in TOML file (read from the current directory only; it is not
   searched upward like ``.env``).
6. A secrets directory, if one is configured.
7. The field defaults.

A missing ``.env`` is not an error, and an empty value counts as unset, so it falls
through to the next level.
"""

from pathlib import Path
from typing import Literal, override

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

# How many parent folders of the current directory to search for ".env"
# (pydantic-settings' env_file_depth). Large enough to reach the filesystem root.
DOTENV_SEARCH_DEPTH = 100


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
        env_file_depth=DOTENV_SEARCH_DEPTH,  # then the parent, its parent, ...
        # utf-8-sig also accepts a BOM written by some Windows editors.
        env_file_encoding="utf-8-sig",
        toml_file="yourpkg.toml",  # checked-in defaults
        # "ignore", not "forbid": a shared .env holds other tools' keys, and "forbid"
        # would fail startup on them. The cost: a typo such as YOURPKG_SOURSE is
        # silently ignored, so check variable names against the fields below.
        extra="ignore",
        env_ignore_empty=True,  # an empty variable means "unset"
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
        # Highest priority first. With CliApp.run, pydantic-settings puts the CLI flags
        # above everything returned here, so flags still win. Putting dotenv_settings
        # ahead of init_settings is what makes .env beat values passed in code.
        return (
            env_settings,
            dotenv_settings,
            init_settings,
            TomlConfigSettingsSource(settings_cls),
            file_secret_settings,
        )
