from __future__ import annotations

import logging
import shlex
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from pytask import ExitCode
from pytask import Mark
from pytask import Task
from pytask import build
from pytask import cli
from pytask import console

from pytask_r.collect import run_r_script
from pytask_r.execute import pytask_execute_task_setup
from tests.conftest import needs_rscript
from tests.conftest import parametrize_parse_code_serializer_suffix


def test_run_r_script_logs_quoted_command_without_printing(
    tmp_path, monkeypatch, caplog, capsys
):
    script = tmp_path / "script.r"
    serialized = tmp_path / "config.json"
    options = ["--label", "two words", "quoted 'text'"]
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))

    monkeypatch.setattr("pytask_r.collect.subprocess.run", fake_run)

    with caplog.at_level(logging.INFO, logger="pytask_r.collect"):
        run_r_script(script, options, serialized)

    expected_cmd = ["Rscript", script.as_posix(), *options, str(serialized)]
    expected_command = shlex.join(expected_cmd)
    assert expected_command != " ".join(expected_cmd)
    assert calls == [(expected_cmd, {"check": True})]
    assert caplog.record_tuples == [
        (
            "pytask_r.collect",
            logging.INFO,
            f"Executing {expected_command}.",
        )
    ]
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_run_r_script_raises_runtime_error_from_called_process_error(
    tmp_path, monkeypatch
):
    script = tmp_path / "script.r"
    serialized = tmp_path / "config.json"
    options = ["--label", "two words", "quoted 'text'"]
    original_cmd = ["Rscript", script.as_posix(), *options, str(serialized)]
    original_cmd_snapshot = list(original_cmd)
    returncode = 3
    error = subprocess.CalledProcessError(
        returncode=returncode,
        cmd=original_cmd,
        output="stdout text",
        stderr="stderr text",
    )

    def fake_run(cmd, **kwargs):
        assert cmd == original_cmd
        assert kwargs == {"check": True}
        raise error

    monkeypatch.setattr("pytask_r.collect.subprocess.run", fake_run)

    with pytest.raises(RuntimeError) as exc_info:
        run_r_script(script, options, serialized)

    expected_message = (
        f"script.r failed with exit code {returncode}.\n\n"
        f"Command:\n{shlex.join(original_cmd)}"
    )
    assert str(exc_info.value) == expected_message
    assert exc_info.value.__cause__ is error
    assert error.returncode == returncode
    assert error.cmd is original_cmd
    assert error.cmd == original_cmd_snapshot
    assert error.output == "stdout text"
    assert error.stderr == "stderr text"


def _prepare_failing_r_task(
    project, monkeypatch, returncode=7, options=None, stderr_marker=None
):
    project.joinpath("script.r").touch()
    mark_options = f", options={options!r}" if options is not None else ""
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.r(script=Path("script.r"){mark_options})
    def task_run_r_script(produces=Path("out.txt")): ...
    """
    project.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))

    monkeypatch.setattr(
        "pytask_r.execute.shutil.which",
        lambda x: "Rscript",  # noqa: ARG005
    )

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        assert kwargs == {"check": True}
        if stderr_marker is not None:
            sys.stderr.write(f"{stderr_marker}\n")
        raise subprocess.CalledProcessError(returncode=returncode, cmd=cmd)

    monkeypatch.setattr("pytask_r.collect.subprocess.run", fake_run)
    return calls


_MAX_CLI_WIDTH = 160
_CLI_WIDTHS = [80, 160]
_LONG_OPTION_VALUE = "two words with 'quotes'"
_CLI_OPTIONS = ["--label", _LONG_OPTION_VALUE, "--vanilla"]
_STDERR_MARKER = "SYNTHETIC_STDERR_TEXT"


def _prepare_long_project_path(tmp_path):
    project = tmp_path
    index = 0
    while len(project.as_posix()) <= _MAX_CLI_WIDTH:
        project = project / f"nested-project-directory-{index:02d}"
        index += 1
    project.mkdir(parents=True)
    assert len(project.as_posix()) > _MAX_CLI_WIDTH
    return project


def _build_cli_options():
    command = cli.commands.get("build")
    if command is None:
        return set()
    return {opt for param in command.params for opt in param.opts}


@pytest.mark.skipif(
    "--tb" not in _build_cli_options(),
    reason="Installed pytask does not support --tb.",
)
@pytest.mark.parametrize("width", _CLI_WIDTHS)
def test_run_r_script_failure_in_cli_w_tb_line(
    runner, tmp_path, monkeypatch, capsys, width
):
    project = _prepare_long_project_path(tmp_path)
    calls = _prepare_failing_r_task(
        project,
        monkeypatch,
        options=_CLI_OPTIONS,
        stderr_marker=_STDERR_MARKER,
    )
    monkeypatch.setattr(console, "width", width)

    result = runner.invoke(cli, [project.as_posix(), "--tb=line"])

    assert result.exit_code == ExitCode.FAILED
    output = result.output
    normalized = " ".join(output.split())
    failure_lines = [
        line
        for line in output.splitlines()
        if "script.r" in line and "failed with exit code 7" in line
    ]
    assert failure_lines
    assert "Command:" not in output
    assert "Rscript" not in output
    assert "--label" not in output
    assert "--vanilla" not in output
    assert _LONG_OPTION_VALUE not in normalized
    assert shlex.quote(_LONG_OPTION_VALUE) not in output
    assert (project / "script.r").as_posix() not in output
    assert "Captured" not in output
    assert _STDERR_MARKER not in output
    assert "Executing Rscript" not in normalized
    assert len(calls) == 1
    actual_cmd, actual_kwargs = calls[0]
    assert actual_kwargs == {"check": True}
    assert actual_cmd[:-1] == [
        "Rscript",
        (project / "script.r").as_posix(),
        *_CLI_OPTIONS,
    ]
    assert Path(actual_cmd[-1]).is_relative_to(project)
    assert capsys.readouterr().out == ""


@pytest.mark.skipif(
    "--tb" not in _build_cli_options(),
    reason="Installed pytask does not support --tb.",
)
def test_run_r_script_failure_in_cli_w_tb_auto(runner, tmp_path, monkeypatch, capsys):
    calls = _prepare_failing_r_task(
        tmp_path,
        monkeypatch,
        options=_CLI_OPTIONS,
        stderr_marker=_STDERR_MARKER,
    )
    monkeypatch.setattr(console, "width", 600)

    result = runner.invoke(cli, [tmp_path.as_posix(), "--tb=auto"])

    assert result.exit_code == ExitCode.FAILED
    output = result.output
    assert len(calls) == 1
    actual_cmd, actual_kwargs = calls[0]
    assert actual_kwargs == {"check": True}
    expected_message = (
        f"script.r failed with exit code 7.\n\nCommand:\n{shlex.join(actual_cmd)}"
    )
    assert expected_message in output
    assert "CalledProcessError" in output
    assert "Captured stderr" in output
    assert _STDERR_MARKER in output
    assert "Captured log" not in output
    assert "Executing Rscript" not in output
    assert capsys.readouterr().out == ""


@pytest.mark.skipif(
    "--tb" not in _build_cli_options(),
    reason="Installed pytask does not support --tb.",
)
def test_run_r_script_failure_in_cli_w_native_traceback(
    runner, tmp_path, monkeypatch, capsys
):
    _prepare_failing_r_task(tmp_path, monkeypatch)
    monkeypatch.setattr(console, "width", 240)

    result = runner.invoke(cli, [tmp_path.as_posix(), "--tb=native"])

    assert result.exit_code == ExitCode.FAILED
    normalized = " ".join(result.output.split())
    assert "script.r" in normalized
    assert "exit code 7" in normalized
    assert "CalledProcessError" in normalized
    assert "RuntimeError" in normalized
    assert "Executing Rscript" not in normalized
    assert capsys.readouterr().out == ""


@pytest.mark.skipif(
    not {"--log-level", "--show-capture"} <= _build_cli_options(),
    reason="Installed pytask does not support log capture options.",
)
def test_run_r_script_log_command_in_cli_capture(runner, tmp_path, monkeypatch, capsys):
    _prepare_failing_r_task(tmp_path, monkeypatch)
    monkeypatch.setattr(console, "width", 240)

    result = runner.invoke(
        cli,
        [tmp_path.as_posix(), "--log-level=INFO", "--show-capture=log"],
    )

    assert result.exit_code == ExitCode.FAILED
    normalized = " ".join(result.output.split())
    assert "Captured log" in normalized
    assert "Executing Rscript" in normalized
    assert "script.r" in normalized
    assert capsys.readouterr().out == ""


def test_pytask_execute_task_setup(monkeypatch):
    """Make sure that the task setup raises errors."""
    # Act like r is installed since we do not test this.
    monkeypatch.setattr("pytask_r.execute.shutil.which", lambda x: None)  # noqa: ARG005

    task = Task(
        base_name="task_example",
        path=Path(),
        function=lambda: None,
        markers=[Mark("r", (), {})],
    )

    with pytest.raises(RuntimeError, match="Rscript is needed"):
        pytask_execute_task_setup(task)


@needs_rscript
@parametrize_parse_code_serializer_suffix
@pytest.mark.parametrize(
    "depends_on",
    ['Path("in_1.txt")', '[Path("in_1.txt"), Path("in_2.txt")]'],
)
def test_run_r_script(  # noqa: PLR0913, PLR0917
    runner, tmp_path, parse_config_code, serializer, suffix, depends_on
):
    task_source = f"""
    from pathlib import Path
    from pytask import mark

    @mark.r(script="script.r", serializer="{serializer}", suffix="{suffix}")
    def task_run_r_script(
        depends_on={depends_on},
        produces=Path("out.txt"),
    ): ...
    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("in_1.txt").touch()
    tmp_path.joinpath("in_2.txt").touch()

    r_script = f"""
    {parse_config_code}
    if(length(config["depends_on"]) <= 0){{
       stop("error message to print")  # noqa: T201
    }}
    file_descriptor <- file(config$produces)
    writeLines(c("So, so you think you can tell heaven from hell?"), file_descriptor)
    close(file_descriptor)
    """
    tmp_path.joinpath("script.r").write_text(textwrap.dedent(r_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    print(result.output)  # noqa: T201
    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_rscript
@parametrize_parse_code_serializer_suffix
def test_run_r_script_w_task_decorator(
    runner, tmp_path, parse_config_code, serializer, suffix
):
    task_source = f"""
    from pathlib import Path
    from pytask import task, mark

    @task
    @mark.r(script="script.r", serializer="{serializer}", suffix="{suffix}")
    def run_r_script(produces=Path("out.txt")): ...
    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))

    r_script = f"""
    {parse_config_code}
    file_descriptor <- file(config$produces)
    writeLines(c("So, so you think you can tell heaven from hell?"), file_descriptor)
    close(file_descriptor)
    """
    tmp_path.joinpath("script.r").write_text(textwrap.dedent(r_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_rscript
@parametrize_parse_code_serializer_suffix
def test_raise_error_if_rscript_is_not_found(
    tmp_path, monkeypatch, parse_config_code, serializer, suffix
):
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.r(script="script.r", serializer="{serializer}", suffix="{suffix}")
    def task_run_r_script(produces=Path("out.txt")): ...
    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))

    r_script = f"""
    {parse_config_code}
    file_descr <- file(config$produces)
    writeLines(c("Birds flying high you know how I feel."), file_descr)
    close(file_descr)
    """
    tmp_path.joinpath("script.r").write_text(textwrap.dedent(r_script))

    # Hide Rscript if available.
    monkeypatch.setattr("pytask_r.execute.shutil.which", lambda x: None)  # noqa: ARG005

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.FAILED
    exc_info = session.execution_reports[0].exc_info
    assert exc_info is not None
    assert isinstance(exc_info[1], RuntimeError)


@needs_rscript
@parametrize_parse_code_serializer_suffix
def test_run_r_script_w_saving_workspace(
    runner, tmp_path, parse_config_code, serializer, suffix
):
    """Save workspace while executing the script."""
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.r(
        script="script.r",
        options="--save",
        serializer="{serializer}",
        suffix="{suffix}"
    )
    def task_run_r_script(produces=Path("out.txt")): ...
    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))

    r_script = f"""
    {parse_config_code}
    file_descr <- file(config$produces)
    writeLines(c("Birds flying high you know how I feel."), file_descr)
    close(file_descr)
    """
    tmp_path.joinpath("script.r").write_text(textwrap.dedent(r_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_rscript
@parametrize_parse_code_serializer_suffix
def test_run_r_script_w_wrong_cmd_option(
    runner, tmp_path, parse_config_code, serializer, suffix
):
    """Save workspace while executing the script."""
    task_source = f"""
    import pytask
    from pathlib import Path

    @pytask.mark.r(
        script="script.r",
        options="--wrong-flag",
        serializer="{serializer}",
        suffix="{suffix}"
    )
    def task_run_r_script(produces=Path("out.txt")): ...
    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))

    r_script = f"""
    {parse_config_code}
    file_descr <- file(config$produces)
    writeLines(c("Birds flying high you know how I feel."), file_descr)
    close(file_descr)
    """
    tmp_path.joinpath("script.r").write_text(textwrap.dedent(r_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_rscript
def test_run_r_script_w_custom_serializer(runner, tmp_path):
    task_source = """
    import pytask
    import json
    from pathlib import Path

    @pytask.mark.r(script="script.r", serializer=json.dumps, suffix=".json")
    def task_run_r_script(produces=Path("out.txt")): ...

    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))

    r_script = """
    library(jsonlite)
    args <- commandArgs(trailingOnly=TRUE)
    config <- read_json(args[length(args)])
    file_descriptor <- file(config$produces)
    writeLines(c("So, so you think you can tell heaven from hell?"), file_descriptor)
    close(file_descriptor)
    """
    tmp_path.joinpath("script.r").write_text(textwrap.dedent(r_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_rscript
def test_run_r_script_fails_w_multiple_markers(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.r(script="script.r")
    @pytask.mark.r(script="script.r")
    def task_run_r_script(produces=Path("out.txt")): ...
    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("script.r").touch()

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.COLLECTION_FAILED
    assert "has multiple @pytask.mark.r marks" in result.output


@needs_rscript
def test_run_r_script_with_capital_extension(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.r(script="script.R")
    def task_run_r_script(produces=Path("out.txt")): ...
    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))

    r_script = """
    library(jsonlite)
    args <- commandArgs(trailingOnly=TRUE)
    config <- read_json(args[length(args)])
    file_descriptor <- file(config$produces)
    writeLines(c("So, so you think you can tell heaven from hell?"), file_descriptor)
    close(file_descriptor)
    """
    tmp_path.joinpath("script.R").write_text(textwrap.dedent(r_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").exists()


@needs_rscript
@parametrize_parse_code_serializer_suffix
def test_run_r_script_w_nested_inputs(
    runner, tmp_path, parse_config_code, serializer, suffix
):
    task_source = f"""
    from pathlib import Path
    from pytask import mark, task

    @task(kwargs={{"content": {{"first": "Hello, ", "second": "World!"}}}})
    @mark.r(script="script.r", serializer="{serializer}", suffix="{suffix}")
    def task_run_r_script(produces=Path("out.txt")): ...
    """
    tmp_path.joinpath("task_dummy.py").write_text(textwrap.dedent(task_source))

    r_script = f"""
    {parse_config_code}
    file_descriptor <- file(config$produces)
    writeLines(c(config$content$first, config$content$second), file_descriptor)
    close(file_descriptor)
    """
    tmp_path.joinpath("script.r").write_text(textwrap.dedent(r_script))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.txt").read_text() == "Hello, \nWorld!\n"
