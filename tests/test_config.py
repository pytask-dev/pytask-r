from __future__ import annotations

import json
import textwrap
import tomllib
import warnings
from typing import Any
from typing import cast

import pytest
from pytask import ExitCode
from pytask import LegacyConfigDict
from pytask import OptionKey
from pytask import PytaskWarning
from pytask import build
from pytask import cli

import pytask_r.config as r_config


def test_marker_is_configured(tmp_path):
    session = build(paths=tmp_path)
    assert "r" in session.config["markers"]


def test_default_plugin_config(tmp_path):
    session = build(paths=tmp_path)
    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.serializer"] == "json"
    assert session.config["plugins.r.suffix"] == ".json"
    assert session.config["plugins.r.options"] is None

    view = cast("LegacyConfigDict", session.config).for_plugin("r")
    serializer = OptionKey("serializer", namespace="r")
    assert serializer == "plugins.r.serializer"
    assert view.get_value(serializer) == "json"
    origin = view.get_origin(serializer)
    assert origin is not None
    assert origin.layer == "default"
    config_value = view.get_config_value("options")
    assert config_value.key == "plugins.r.options"
    assert config_value.value is None


def test_canonical_plugin_config(tmp_path):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.r]
            serializer = "json"
            suffix = ".custom"
            options = ["--vanilla", 1]
            """
        )
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.serializer"] == "json"
    assert session.config["plugins.r.suffix"] == ".custom"
    assert session.config["plugins.r.options"] == ["--vanilla", "1"]

    view = cast("LegacyConfigDict", session.config).for_plugin("r")
    assert view.get_value("serializer") == "json"
    assert view.get_value("suffix") == ".custom"
    assert view.get_value("options") == ["--vanilla", "1"]
    origin = view.get_origin("options")
    assert origin is not None
    assert origin.layer == "file"


def test_legacy_flat_aliases_warn_and_mirror_into_compat_dict(tmp_path):
    default_session = build(paths=tmp_path)
    assert default_session.exit_code == ExitCode.OK
    assert default_session.config["r_serializer"] == "json"
    assert default_session.config["r_suffix"] == ".json"
    assert default_session.config["r_options"] is None

    legacy_dir = tmp_path / "legacy"
    legacy_dir.mkdir()
    legacy_dir.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask]
            r_serializer = "json"
            r_suffix = ".legacy"
            r_options = ["--no-save", 2]
            """
        )
    )

    with pytest.warns(PytaskWarning) as records:
        session = build(paths=legacy_dir)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.serializer"] == "json"
    assert session.config["plugins.r.suffix"] == ".legacy"
    assert session.config["plugins.r.options"] == ["--no-save", "2"]
    assert session.config["r_serializer"] == "json"
    assert session.config["r_suffix"] == ".legacy"
    assert session.config["r_options"] == ["--no-save", "2"]
    messages = [str(record.message) for record in records]
    assert any("plugins.r.serializer" in message for message in messages)
    assert any("plugins.r.suffix" in message for message in messages)
    assert any("plugins.r.options" in message for message in messages)


def test_invalid_serializer_is_rejected(tmp_path, runner):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.r]
            serializer = "unknown"
            """
        )
    )

    result = runner.invoke(cli, [tmp_path.as_posix()])
    assert result.exit_code == ExitCode.CONFIGURATION_FAILED
    assert "plugins.r.serializer" in result.output
    assert "not one of" in result.output


def test_invalid_options_are_rejected(tmp_path, runner):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.r]
            options = "--vanilla"
            """
        )
    )

    result = runner.invoke(cli, [tmp_path.as_posix()])
    assert result.exit_code == ExitCode.CONFIGURATION_FAILED
    assert "plugins.r.options" in result.output
    assert "not a list" in result.output


def test_override_updates_canonical_plugin_config(runner):
    result = runner.invoke(
        cli,
        [
            "config",
            "show",
            "plugins.r.options",
            "-O",
            'plugins.r.options=["--vanilla"]',
            "--origin",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == ExitCode.OK, result.output
    entries = json.loads(result.output)["values"]
    assert entries[0]["key"] == "plugins.r.options"
    assert entries[0]["value"] == ["--vanilla"]
    assert entries[0]["origin"].startswith("override:")


def test_programmatic_canonical_and_legacy_values(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(
            paths=tmp_path,
            **{
                "plugins.r.options": ["--no-save"],
                "plugins.r.suffix": ".custom",
            },
        )

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.options"] == ["--no-save"]
    assert session.config["plugins.r.suffix"] == ".custom"

    with pytest.warns(PytaskWarning, match="plugins.r.suffix"):
        legacy_session = build(paths=tmp_path, r_suffix=".legacy")

    assert legacy_session.exit_code == ExitCode.OK
    assert legacy_session.config["plugins.r.suffix"] == ".legacy"
    assert legacy_session.config["r_suffix"] == ".legacy"


def test_describe_r_plugin_options(runner):
    result = runner.invoke(
        cli,
        ["config", "describe", "--plugin", "r", "--format", "json"],
    )
    assert result.exit_code == ExitCode.OK, result.output
    options = {option["key"]: option for option in json.loads(result.output)["options"]}
    assert set(options) == {
        "plugins.r.serializer",
        "plugins.r.suffix",
        "plugins.r.options",
    }
    serializer = options["plugins.r.serializer"]
    assert serializer["default"] == "json"
    assert serializer["commands"] == ["*"]
    assert serializer["aliases"] == ["r_serializer"]
    assert serializer["plugin"] == "r"
    assert serializer["cli_option"] is None
    suffix = options["plugins.r.suffix"]
    assert suffix["default"] == ".json"
    assert suffix["aliases"] == ["r_suffix"]
    options_ = options["plugins.r.options"]
    assert options_["default"] is None
    assert options_["aliases"] == ["r_options"]


def test_options_are_converted_once(tmp_path, monkeypatch):
    calls: list[tuple[Any, str]] = []
    convert = r_config._convert_r_options  # noqa: SLF001

    def counting_converter(value: Any, layer: str) -> list[str] | None:
        calls.append((value, layer))
        return convert(value, layer)

    monkeypatch.setattr(r_config, "_convert_r_options", counting_converter)
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.r]
            options = ["--vanilla", 1]
            """
        )
    )

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.options"] == ["--vanilla", "1"]
    assert len(calls) == 1


def test_parse_config_does_not_rewrite_resolved_values():
    config = LegacyConfigDict({"markers": {}})
    options = ["--vanilla"]
    config["plugins.r.options"] = options

    r_config.pytask_parse_config(config)

    assert config["markers"]["r"] == "Tasks which are executed with Rscript."
    assert config["plugins.r.options"] is options


def test_config_migrate_moves_r_options_into_plugin_table(tmp_path, runner):
    path = tmp_path / "pyproject.toml"
    path.write_text(
        textwrap.dedent(
            """
            [tool.pytask.ini_options]
            r_serializer = "json"
            r_suffix = ".json"
            r_options = ["--vanilla"]
            """
        ),
        encoding="utf-8",
    )

    result = runner.invoke(cli, ["config", "migrate", "-c", str(path)])
    assert result.exit_code == ExitCode.OK, result.output

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    pytask = data["tool"]["pytask"]
    assert "ini_options" not in pytask
    assert "r_serializer" not in pytask
    assert "r_suffix" not in pytask
    assert "r_options" not in pytask
    assert pytask["plugins"]["r"] == {
        "serializer": "json",
        "suffix": ".json",
        "options": ["--vanilla"],
    }

    build_result = runner.invoke(cli, [str(tmp_path), "-c", str(path)])
    assert build_result.exit_code == ExitCode.OK, build_result.output

    second = runner.invoke(cli, ["config", "migrate", "-c", str(path)])
    assert second.exit_code == ExitCode.OK, second.output
    assert "Nothing to migrate." in second.output
