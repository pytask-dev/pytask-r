from __future__ import annotations

import json
import textwrap
import tomllib
import warnings

import pytest
from pytask import ExitCode
from pytask import PytaskWarning
from pytask import build
from pytask import cli


def test_marker_is_configured(tmp_path):
    session = build(paths=tmp_path)
    assert "r" in session.config["markers"]


def test_default_plugin_config(tmp_path):
    session = build(paths=tmp_path)
    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.r_serializer"] == "json"
    assert session.config["plugins.r.r_suffix"] == ".json"
    assert session.config["plugins.r.r_options"] is None

    view = session.config.for_plugin("r")  # ty: ignore[missing-attribute]
    assert view.get_value("r_serializer") == "json"
    assert view.get_origin("r_serializer").layer == "default"
    config_value = view.get_config_value("r_options")
    assert config_value.key == "plugins.r.r_options"
    assert config_value.value is None


def test_canonical_plugin_config(tmp_path):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.r]
            r_serializer = "json"
            r_suffix = ".custom"
            r_options = ["--vanilla", 1]
            """
        )
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.r_serializer"] == "json"
    assert session.config["plugins.r.r_suffix"] == ".custom"
    assert session.config["plugins.r.r_options"] == ["--vanilla", "1"]

    view = session.config.for_plugin("r")  # ty: ignore[missing-attribute]
    assert view.get_value("r_serializer") == "json"
    assert view.get_value("r_suffix") == ".custom"
    assert view.get_value("r_options") == ["--vanilla", "1"]
    assert view.get_origin("r_options").layer == "file"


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
    assert session.config["plugins.r.r_serializer"] == "json"
    assert session.config["plugins.r.r_suffix"] == ".legacy"
    assert session.config["plugins.r.r_options"] == ["--no-save", "2"]
    assert session.config["r_serializer"] == "json"
    assert session.config["r_suffix"] == ".legacy"
    assert session.config["r_options"] == ["--no-save", "2"]
    messages = [str(record.message) for record in records]
    assert any("plugins.r.r_serializer" in message for message in messages)
    assert any("plugins.r.r_suffix" in message for message in messages)
    assert any("plugins.r.r_options" in message for message in messages)


def test_invalid_serializer_is_rejected(tmp_path, runner):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.r]
            r_serializer = "unknown"
            """
        )
    )

    result = runner.invoke(cli, [tmp_path.as_posix()])
    assert result.exit_code == ExitCode.CONFIGURATION_FAILED
    assert "r_serializer" in result.output
    assert "not one of" in result.output


def test_invalid_options_are_rejected(tmp_path, runner):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.r]
            r_options = "--vanilla"
            """
        )
    )

    result = runner.invoke(cli, [tmp_path.as_posix()])
    assert result.exit_code == ExitCode.CONFIGURATION_FAILED
    assert "r_options" in result.output
    assert "not a list" in result.output


def test_override_updates_canonical_plugin_config(runner):
    result = runner.invoke(
        cli,
        [
            "config",
            "show",
            "plugins.r.r_options",
            "-O",
            'plugins.r.r_options=["--vanilla"]',
            "--origin",
            "--format",
            "json",
        ],
    )
    assert result.exit_code == ExitCode.OK, result.output
    entries = json.loads(result.output)["values"]
    assert entries[0]["key"] == "plugins.r.r_options"
    assert entries[0]["value"] == ["--vanilla"]
    assert entries[0]["origin"].startswith("override:")


def test_describe_r_plugin_options(runner):
    result = runner.invoke(
        cli,
        ["config", "describe", "--plugin", "r", "--format", "json"],
    )
    assert result.exit_code == ExitCode.OK, result.output
    options = {option["key"]: option for option in json.loads(result.output)["options"]}
    assert set(options) == {
        "plugins.r.r_serializer",
        "plugins.r.r_suffix",
        "plugins.r.r_options",
    }
    serializer = options["plugins.r.r_serializer"]
    assert serializer["default"] == "json"
    assert serializer["commands"] == ["*"]
    assert serializer["aliases"] == ["r_serializer"]
    assert serializer["plugin"] == "r"
    assert serializer["cli_option"] is None
    suffix = options["plugins.r.r_suffix"]
    assert suffix["default"] == ".json"
    assert suffix["aliases"] == ["r_suffix"]
    options_ = options["plugins.r.r_options"]
    assert options_["default"] is None
    assert options_["aliases"] == ["r_options"]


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
        "r_serializer": "json",
        "r_suffix": ".json",
        "r_options": ["--vanilla"],
    }

    build_result = runner.invoke(cli, [str(tmp_path), "-c", str(path)])
    assert build_result.exit_code == ExitCode.OK, build_result.output

    second = runner.invoke(cli, ["config", "migrate", "-c", str(path)])
    assert second.exit_code == ExitCode.OK, second.output
    assert "Nothing to migrate." in second.output
