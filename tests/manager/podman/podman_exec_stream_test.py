import sys
from unittest import mock
from unittest.mock import Mock

import pytest

sys.path.insert(0, './')

from podman.errors import NotFound

from src.Kathara.manager.podman.exec_stream.PodmanExecStream import PodmanExecStream
from src.Kathara.manager.podman.libpod_compat import LibpodCompat


def _output(*chunks):
    """Output generator of an exec, as returned by PodmanMachine.exec with stream=True."""
    yield from chunks


def _exec_stream(*chunks):
    return PodmanExecStream(_output(*chunks), "exec123", Mock())


def _drain(stream):
    """Read the whole output with next(), as ExecCommand does (exec streams are not iterables)."""
    output = []
    try:
        while True:
            output.append(next(stream))
    except StopIteration:
        return output


@mock.patch.object(LibpodCompat, "exec_inspect")
def test_stream_yields_the_output(mock_exec_inspect):
    mock_exec_inspect.return_value = {"ExitCode": 0}
    stream = _exec_stream((b"out1", None), (None, b"err1"))

    assert _drain(stream) == [(b"out1", None), (None, b"err1")]


@mock.patch.object(LibpodCompat, "exec_inspect")
def test_exit_code_is_kept_after_the_exec_session_is_removed(mock_exec_inspect):
    # First inspect (at the end of the stream) works; later ones fail, as after exit_command_delay.
    mock_exec_inspect.side_effect = [{"ExitCode": 5}, NotFound("no such exec session")]
    stream = _exec_stream((b"out", None))

    _drain(stream)

    assert stream.exit_code() == 5
    mock_exec_inspect.assert_called_once_with("exec123")


@mock.patch.object(LibpodCompat, "exec_inspect")
def test_exit_code_asks_podman_while_the_stream_is_not_finished(mock_exec_inspect):
    mock_exec_inspect.return_value = {"ExitCode": 0}
    stream = _exec_stream((b"out", None), (b"more", None))

    next(stream)

    assert stream.exit_code() == 0
    mock_exec_inspect.assert_called_once_with("exec123")


@mock.patch.object(LibpodCompat, "exec_inspect")
def test_exit_code_is_read_only_once(mock_exec_inspect):
    mock_exec_inspect.return_value = {"ExitCode": 3}
    stream = _exec_stream()

    with pytest.raises(StopIteration):
        next(stream)
    with pytest.raises(StopIteration):
        next(stream)

    assert stream.exit_code() == 3
    mock_exec_inspect.assert_called_once_with("exec123")


@mock.patch.object(LibpodCompat, "exec_inspect")
def test_stream_ends_normally_if_the_exit_code_cannot_be_read(mock_exec_inspect):
    # If the inspect fails at the end of the stream, iteration still ends normally,
    # and exit_code() tries again later.
    mock_exec_inspect.side_effect = [NotFound("no such exec session"), {"ExitCode": 7}]
    stream = _exec_stream((b"out", None))

    assert _drain(stream) == [(b"out", None)]
    assert stream.exit_code() == 7