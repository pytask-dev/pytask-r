"""Configure pytask."""

from __future__ import annotations

from typing import Any

from pytask import Config
from pytask import ConfigSchema
from pytask import Option
from pytask import hookimpl

from pytask_r.serialization import SERIALIZERS


def _convert_r_serializer(value: Any) -> str:
    """Validate the configured default serializer."""
    if not isinstance(value, str) or value not in SERIALIZERS:
        msg = f"'plugins.r.serializer' is {value} and not one of {list(SERIALIZERS)}."
        raise ValueError(msg)
    return value


def _convert_options(value: Any) -> list[str] | None:
    """Validate and normalize the default Rscript options."""
    if value is None:
        return None
    if isinstance(value, list):
        for index, item in enumerate(value):
            if not isinstance(item, (str, int, float)):
                msg = f"Expected a string or number at index {index}."
                raise TypeError(msg)
        return list(map(str, value))
    msg = f"'plugins.r.options' is {value} and not a list."
    raise ValueError(msg)


SERIALIZER = Option[str](
    "plugins.r.serializer",
    default="json",
    converter=_convert_r_serializer,
    help="Default serializer for serialized R task data.",
    deprecated_aliases=("r_serializer",),
)
SUFFIX = Option[str](
    "plugins.r.suffix",
    default=".json",
    help="Default suffix for serialized R task data.",
    deprecated_aliases=("r_suffix",),
)
OPTIONS = Option[list[str] | None](
    "plugins.r.options",
    default=None,
    converter=_convert_options,
    help="Default command-line options passed to Rscript.",
    deprecated_aliases=("r_options",),
)


@hookimpl
def pytask_register_config_options(schema: ConfigSchema) -> None:
    """Register typed configuration options for pytask-r."""
    schema.register(SERIALIZER, SUFFIX, OPTIONS)


@hookimpl
def pytask_parse_config(config: Config) -> None:
    """Register the r marker."""
    config["markers"]["r"] = "Tasks which are executed with Rscript."
