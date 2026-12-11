"""The CLI is the Settings class plus subcommands, so every setting is also a flag."""

from pydantic import BaseModel
from pydantic_settings import CliApp, CliSubCommand, get_subcommand

from yourpkg.settings import Settings


class Run(BaseModel):
    """Run once."""

    seed: int = 0


class Cli(Settings, cli_prog_name="yourpkg", cli_kebab_case=True):
    """Global flags are the Settings fields (--source, --store.timeout-s)."""

    run: CliSubCommand[Run]

    def cli_cmd(self) -> None:
        cmd = get_subcommand(self)
        if isinstance(cmd, Run):
            ...  # build the app from self (the settings) and run it


def main() -> None:
    CliApp.run(Cli)
