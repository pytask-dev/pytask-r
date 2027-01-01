from __future__ import annotations

import json
import textwrap
import tomllib
import warnings
from dataclasses import replace
from typing import Any

import pytest
from pytask import Config
from pytask import ExitCode
from pytask import PytaskWarning
from pytask import build
from pytask import cli

import pytask_r.config as r_config
from pytask_r.config import SERIALIZER


def test_marker_is_configured(tmp_path):
    session = build(paths=tmp_path)
    assert "r" in session.config["markers"]


def test_default_plugin_config(tmp_path):
    session = build(paths=tmp_path)
    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.serializer"] == "json"
    assert session.config["plugins.r.suffix"] == ".json"
    assert session.config["plugins.r.options"] is None

    view = session.config.settings
    assert view[SERIALIZER] == "json"
    origin = view.get_origin(SERIALIZER)
    assert origin is not None
    assert origin.layer == "default"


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

    origin = session.config.get_origin(r_config.OPTIONS)
    assert origin is not None
    assert origin.layer == "file"


def test_legacy_flat_aliases_warn_and_mirror_into_compat_dict(tmp_path):
    tmp_path.joinpath("pyproject.toml").write_text(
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
        session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.r.serializer"] == "json"
    assert session.config["plugins.r.suffix"] == ".legacy"
    assert session.config["plugins.r.options"] == ["--no-save", "2"]
    for option in (r_config.SERIALIZER, r_config.SUFFIX, r_config.OPTIONS):
        assert any(option.key in str(record.message) for record in records)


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


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ('"--vanilla"', "not a list"),
        ("[{oops = 3}]", "index 0"),
        ('["--vanilla", [2]]', "index 1"),
    ],
)
def test_invalid_options_are_rejected(tmp_path, runner, value, reason):
    tmp_path.joinpath("pyproject.toml").write_text(
        textwrap.dedent(
            f"""
            [tool.pytask.plugins.r]
            options = {value}
            """
        )
    )

    result = runner.invoke(cli, [tmp_path.as_posix()])
    assert result.exit_code == ExitCode.CONFIGURATION_FAILED
    assert "plugins.r.options" in result.output
    assert reason in result.output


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
    expected = {"serializer": "json", "suffix": ".json", "options": None}
    assert set(options) == {f"plugins.r.{key}" for key in expected}
    for key, default in expected.items():
        option = options[f"plugins.r.{key}"]
        assert option["default"] == default
        assert option["deprecated_aliases"] == [f"r_{key}"]
        assert option["cli_option"] is None


def test_options_are_converted_once(tmp_path, monkeypatch):
    calls: list[Any] = []
    convert = r_config.OPTIONS.converter
    assert convert is not None

    def counting_converter(value: Any) -> list[str] | None:
        calls.append(value)
        return convert(value)

    monkeypatch.setattr(
        r_config, "OPTIONS", replace(r_config.OPTIONS, converter=counting_converter)
    )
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
    config = Config({"markers": {}})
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


def test_suffix_rejects_non_string_values(tmp_path):
    session = build(paths=tmp_path, **{"plugins.r.suffix": 123})
    assert session.exit_code == ExitCode.CONFIGURATION_FAILED
