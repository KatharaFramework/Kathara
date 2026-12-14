import logging
import os
import shutil
import subprocess
import sys
from typing import Dict, List

from podman.client import get_runtime_dir

from ...exceptions import PodmanServiceError
from ...setting.Setting import Setting

SOCKET_UNIT = "kathara-podman.socket"
SERVICE_UNIT = "kathara-podman.service"
CLEANUP_UNIT = "kathara-podman-cleanup.service"
# Podman keeps the conmon of every API exec session alive for this many seconds after the command ends
# (300 by default), so that clients can read its exit code. Kathara reads it as soon as the output ends.
EXIT_COMMAND_DELAY = 10
CONF_OVERRIDE = (
    "# Managed by Kathara: do not edit.\n"
    "[engine]\n"
    f"exit_command_delay = {EXIT_COMMAND_DELAY}\n"
)


def _user_env() -> Dict[str, str]:
    """Return the environment needed to reach the user service manager of the real user."""
    runtime_dir = get_runtime_dir()
    return {
        **os.environ,
        "XDG_RUNTIME_DIR": runtime_dir,
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime_dir}/bus",
    }


def _run_as_user(command: List[str], timeout: int = 30) -> subprocess.CompletedProcess:
    """Run a command entirely as the real user, with the session environment.

    systemd (and Podman) ignore the session environment in a setuid context (uid != euid): the command must run
    as the real user, who owns the user service manager and the Podman storage.
    """
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout,
                          user=os.getuid(), group=os.getgid(), env=_user_env())


def run_user_systemctl(args: List[str]) -> subprocess.CompletedProcess:
    """Run `systemctl --user <args>` as the real user.

    Args:
        args (List[str]): The systemctl arguments (e.g. ["try-restart", "podman.service"]).

    Returns:
        subprocess.CompletedProcess: The result of the command (the caller checks the return code).

    Raises:
        PodmanServiceError: If systemctl is not available.
    """
    systemctl = shutil.which("systemctl")
    if systemctl is None:
        raise PodmanServiceError("systemctl not found: the user Podman service cannot be managed.")

    return _run_as_user([systemctl, "--user", *args])


class PodmanService(object):
    """Manage the Kathara Podman API service, which keeps the containers state in RAM (`--transient-store`).

    The service runs as a systemd user unit, socket activated, on a private Podman storage, so that a reboot
    leaves no stale containers behind; the storage left over by the previous boot is repaired once per boot by
    a separate oneshot unit.
    """
    __slots__ = []

    @staticmethod
    def in_use() -> bool:
        """Return True if Kathara must use its own transient-store Podman service.

        Single decision point: the setting is enabled, no custom socket is configured and the host is Linux.
        """
        setting = Setting.get_instance()
        return bool(setting.transient_store) and not setting.api_socket_url and sys.platform.startswith("linux")

    @staticmethod
    def socket_url() -> str:
        return f"unix://{os.path.join(get_runtime_dir(), 'kathara', 'podman.sock')}"

    @staticmethod
    def unit_dir() -> str:
        config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        return os.path.join(config_home, "systemd", "user")

    @staticmethod
    def graph_root() -> str:
        data_home = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        return os.path.join(data_home, "kathara", "podman")

    @staticmethod
    def conf_override_path() -> str:
        """Return the path of the containers.conf override of the Kathara Podman service (exit_command_delay).

        It is next to the storage, not inside it: the storage directory belongs to Podman.
        """
        return os.path.join(os.path.dirname(PodmanService.graph_root()), "podman-containers.conf")

    @staticmethod
    def _podman() -> str:
        podman = shutil.which("podman")
        if podman is None:
            raise PodmanServiceError("podman not found: the Kathara Podman service cannot be configured.")
        return podman

    def _podman_args(self, runtime_dir: str, for_unit: bool = False) -> List[str]:
        """Return the podman global options selecting the Kathara transient storage.

        Args:
            runtime_dir (str): The runtime directory (in RAM): `%t` in the units, the real path otherwise.
            for_unit (bool): If True, escape the paths for a systemd unit (`%` and `$` are special there).
        """
        def path(p: str) -> str:
            return p.replace("%", "%%").replace("$", "$$") if for_unit else p

        return [
            path(self._podman()),
            "--root", path(self.graph_root()),
            "--runroot", f"{runtime_dir}/kathara/podman-run",
            "--tmpdir", f"{runtime_dir}/kathara/podman-tmp",
            "--transient-store",
        ]

    @staticmethod
    def _exec(args: List[str]) -> str:
        """Join the arguments of an Exec line, quoting each one for systemd."""
        return " ".join('"%s"' % arg.replace("\\", "\\\\").replace('"', '\\"') for arg in args)

    def units(self) -> Dict[str, str]:
        """Return the content of the systemd user units, keyed by file name."""
        podman_args = self._podman_args("%t", for_unit=True)
        conf_override = self.conf_override_path().replace("%", "%%").replace("$", "$$")

        socket = (
            "# Managed by Kathara: do not edit.\n"
            "[Unit]\n"
            "Description=Kathara Podman API Socket (transient store)\n"
            "\n"
            "[Socket]\n"
            "ListenStream=%t/kathara/podman.sock\n"
            "SocketMode=0600\n"
            "RemoveOnStop=yes\n"
            "\n"
            "[Install]\n"
            "WantedBy=sockets.target\n"
        )
        cleanup = (
            "# Managed by Kathara: do not edit.\n"
            "[Unit]\n"
            "Description=Kathara Podman storage cleanup (once per boot)\n"
            "\n"
            "[Service]\n"
            "Type=oneshot\n"
            "RemainAfterExit=yes\n"
            # The leading `-`: a failing cleanup never prevents the service from starting.
            f"ExecStart=-{self._exec(podman_args + ['system', 'check', '--quick', '--repair', '--force'])}\n"
        )
        service = (
            "# Managed by Kathara: do not edit.\n"
            "[Unit]\n"
            "Description=Kathara Podman API Service (transient store)\n"
            f"Requires={SOCKET_UNIT} {CLEANUP_UNIT}\n"
            f"After={SOCKET_UNIT} {CLEANUP_UNIT}\n"
            "StartLimitIntervalSec=0\n"
            "\n"
            "[Service]\n"
            "Delegate=true\n"
            "Type=exec\n"
            "KillMode=process\n"
            f'Environment="CONTAINERS_CONF_OVERRIDE={conf_override}"\n'
            f"ExecStart={self._exec(podman_args + ['system', 'service'])}\n"
        )
        return {SOCKET_UNIT: socket, SERVICE_UNIT: service, CLEANUP_UNIT: cleanup}

    def _files(self) -> Dict[str, str]:
        """Return the files managed by Kathara for its Podman service, keyed by absolute path."""
        unit_dir = self.unit_dir()
        files = {os.path.join(unit_dir, name): content for name, content in self.units().items()}
        files[self.conf_override_path()] = CONF_OVERRIDE
        return files

    def _write_units(self) -> bool:
        """Write the units and the containers.conf override whose content changed (atomically).

        Returns:
            bool: True if at least one file was written.
        """
        changed = False
        for path, content in self._files().items():
            try:
                with open(path) as f:
                    if f.read() == content:
                        continue
            except FileNotFoundError:
                pass

            logging.debug(f"Writing `{path}`...")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w") as f:
                f.write(content)
            os.replace(tmp, path)
            changed = True
        return changed

    @staticmethod
    def _systemctl(args: List[str]) -> None:
        result = run_user_systemctl(args)
        if result.returncode != 0:
            raise PodmanServiceError(
                f"`systemctl --user {' '.join(args)}` failed: {result.stderr.strip()}"
            )

    def ensure_running(self) -> str:
        """Install (or update) the Kathara Podman units and make sure the socket is listening.

        Returns:
            str: The `unix://` URL of the Kathara Podman socket.

        Raises:
            PodmanServiceError: If systemctl or podman are missing, or a systemctl command fails.
        """
        first_install = not os.path.exists(os.path.join(self.unit_dir(), SOCKET_UNIT))
        changed = self._write_units()
        if changed and first_install:
            logging.info("Setting up the Kathara Podman service (transient store): devices run in a separate "
                         "storage and are not kept across reboots. Images will be downloaded again on first use.")
        elif changed:
            logging.debug("Kathara Podman service units updated.")
        if changed:
            self._systemctl(["daemon-reload"])
        self._systemctl(["enable", "--now", SOCKET_UNIT])
        if changed:
            # An already active socket keeps the old configuration: recreate it.
            self._systemctl(["restart", SOCKET_UNIT])
            # A running service keeps the old command line: restart it (no-op if it is not running).
            self._systemctl(["try-restart", SERVICE_UNIT])
        return self.socket_url()

    def restart(self) -> None:
        """Restart the Kathara Podman service if it is running, so that it reloads the configuration."""
        self._systemctl(["try-restart", SERVICE_UNIT])

    def cleanup(self) -> None:
        """Repair the Kathara Podman storage, removing what is left over by containers that no longer exist.

        Raises:
            PodmanServiceError: If podman is missing or the check fails.
        """
        command = self._podman_args(get_runtime_dir()) + ["system", "check", "--quick", "--repair", "--force"]
        logging.debug("Repairing the Kathara Podman storage...")
        result = _run_as_user(command, timeout=600)
        if result.returncode != 0:
            raise PodmanServiceError(f"Cannot repair the Kathara Podman storage: {result.stderr.strip()}")

    def disable(self) -> None:
        """Stop and disable the Kathara Podman service, when `transient_store` has been turned off.

        Nothing is done if the socket is not enabled (or systemd is not available). If the dedicated service
        still has Kathara devices, nothing is disabled: the user is asked to wipe them first. The storage is
        never deleted.

        Raises:
            PodmanServiceError: If podman is missing, the devices cannot be listed, or a systemctl command fails.
        """
        if shutil.which("systemctl") is None:
            return
        if run_user_systemctl(["is-enabled", "--quiet", SOCKET_UNIT]).returncode != 0:
            return

        command = self._podman_args(get_runtime_dir()) + ["ps", "--all", "--quiet", "--filter", "label=app=kathara"]
        result = _run_as_user(command)
        if result.returncode != 0:
            raise PodmanServiceError(
                f"Cannot list the devices of the Kathara Podman service: {result.stderr.strip()}"
            )
        if result.stdout.strip():
            logging.warning("The Kathara Podman service (transient store) still has running devices: enable "
                            "`transient_store` again and run `kathara wipe` before disabling it.")
            return

        self._systemctl(["disable", "--now", SOCKET_UNIT])
        self._systemctl(["stop", SERVICE_UNIT])
        logging.info(f"Kathara Podman service (transient store) disabled. Its storage is kept in "
                     f"{self.graph_root()}: delete it to free space.")
