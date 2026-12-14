from collections.abc import Iterator
from typing import Any, Generator, Optional

from podman import PodmanClient
from podman.errors import APIError

from ..libpod_compat import LibpodCompat
from ....foundation.manager.exec_stream.IExecStream import IExecStream


class PodmanExecStream(IExecStream):
    """Podman-specific class for handling the commands stream exec.

    Attributes:
        _stream (Generator): The generator yielding the output of the stream exec.
        _stream_api_object (str): The Podman exec id backing this stream.
        _client (PodmanClient): The podman-py low-level API client to interact with the stream.
        _exit_code (Optional[int]): The exit code, saved as soon as the stream ends.
    """
    __slots__ = ['_client', 'libpodCompat', '_exit_code']

    def __init__(self, stream: Generator, stream_api_object: str, client: PodmanClient) -> None:
        super().__init__(stream, stream_api_object)

        self._client: PodmanClient = client
        self.libpodCompat: LibpodCompat = LibpodCompat(client)
        self._exit_code: Optional[int] = None

    def stream_next(self) -> Iterator:
        """Return the next element from the stream.

        Returns:
            Iterator: The output iterator from the stream.
        """
        try:
            return next(self._stream)
        except StopIteration:
            # The command has ended: read its exit code now, before Podman removes the exec session
            # (exit_command_delay), so exit_code() keeps working when called later.
            if self._exit_code is None:
                try:
                    self._exit_code = self.exit_code()
                except APIError:
                    pass
            raise

    def exit_code(self) -> int:
        """Return the exit code of the execution.

        Returns:
            int: The exit code of the execution.
        """
        if self._exit_code is not None:
            return self._exit_code
        return int(self.libpodCompat.exec_inspect(self._stream_api_object)['ExitCode'])
