"""Configure pytask."""

from __future__ import annotations

from typing import Any

from pytask import hookimpl

from pytask_r.serialization import SERIALIZERS


def _convert_r_serializer(value: Any, _layer: str) -> str:
    """Validate the configured default serializer."""
    if not isinstance(value, str) or value not in SERIALIZERS:
        msg = f"'r_serializer' is {value} and not one of {list(SERIALIZERS)}."
        raise ValueError(msg)
    return value


def _convert_r_options(value: Any, _layer: str) -> list[str] | None:
    """Validate and normalize the default Rscript options."""
    return _parse_value_or_whitespace_option(value)


@hookimpl
def pytask_config_schema(schema: Any) -> None:
    """Register typed configuration options for pytask-r."""
    schema.add_option(
        "plugins.r.r_serializer",
        default="json",
        type=str,
        converter=_convert_r_serializer,
        help="Default serializer for serialized R task data.",
        commands=("*",),
        aliases=("r_serializer",),
        plugin="r",
    )
    schema.add_option(
        "plugins.r.r_suffix",
        default=".json",
        type=str,
        help="Default suffix for serialized R task data.",
        commands=("*",),
        aliases=("r_suffix",),
        plugin="r",
    )
    schema.add_option(
        "plugins.r.r_options",
        default=None,
        type=list,
        converter=_convert_r_options,
        help="Default command-line options passed to Rscript.",
        commands=("*",),
        aliases=("r_options",),
        plugin="r",
    )


@hookimpl
def pytask_parse_config(config: dict[str, Any]) -> None:
    """Register the r marker."""
    config["markers"]["r"] = "Tasks which are executed with Rscript."
    view = config.for_plugin("r")  # ty: ignore[missing-attribute]
    serializer = _convert_r_serializer(view.get_value("r_serializer"), "parse")
    suffix = str(view.get_value("r_suffix"))
    options = _parse_value_or_whitespace_option(view.get_value("r_options"))
    view.set_value("r_serializer", serializer)
    view.set_value("r_suffix", suffix)
    view.set_value("r_options", options)


def _parse_value_or_whitespace_option(value: Any) -> list[str] | None:
    """Parse option which can hold a single value or values separated by new lines."""
    if value is None:
        return None
    if isinstance(value, list):
        return list(map(str, value))
    msg = f"'r_options' is {value} and not a list."
    raise ValueError(msg)
