"""Configure pytask."""

from __future__ import annotations

from typing import Any

from pytask import Config
from pytask import ConfigSchema
from pytask import Option
from pytask import hookimpl

from pytask_r.serialization import SERIALIZERS


def _convert_r_serializer(value: Any, _layer: str) -> str:
    """Validate the configured default serializer."""
    if not isinstance(value, str) or value not in SERIALIZERS:
        msg = f"'plugins.r.serializer' is {value} and not one of {list(SERIALIZERS)}."
        raise ValueError(msg)
    return value


def _convert_r_options(value: Any, _layer: str) -> list[str] | None:
    """Validate and normalize the default Rscript options."""
    if value is None:
        return None
    if isinstance(value, list):
        return list(map(str, value))
    msg = f"'plugins.r.options' is {value} and not a list."
    raise ValueError(msg)


SERIALIZER = Option[str](
    "plugins.r.serializer",
    default="json",
    type=str,
    converter=_convert_r_serializer,
    help="Default serializer for serialized R task data.",
    aliases=("r_serializer",),
)
SUFFIX = Option[str](
    "plugins.r.suffix",
    default=".json",
    type=str,
    help="Default suffix for serialized R task data.",
    aliases=("r_suffix",),
)
OPTIONS = Option[list[str] | None](
    "plugins.r.options",
    default=None,
    type=list,
    converter=_convert_r_options,
    help="Default command-line options passed to Rscript.",
    aliases=("r_options",),
)


@hookimpl
def pytask_config_schema(schema: ConfigSchema) -> None:
    """Register typed configuration options for pytask-r."""
    schema.register(SERIALIZER, SUFFIX, OPTIONS)


@hookimpl
def pytask_parse_config(config: Config) -> None:
    """Register the r marker."""
    config["markers"]["r"] = "Tasks which are executed with Rscript."
