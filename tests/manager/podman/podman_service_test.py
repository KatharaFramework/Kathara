import sys
from unittest import mock
from unittest.mock import Mock

import pytest

sys.path.insert(0, './')

from src.Kathara.exceptions import PodmanServiceError
from src.Kathara.manager.podman.PodmanService import PodmanService, SOCKET_UNIT, SERVICE_UNIT, CLEANUP_UNIT, \
    CONF_OVERRIDE, EXIT_COMMAND_DELAY

MODULE = "src.Kathara.manager.podman.PodmanService"


def _setting_mock(**overrides):
    setting_mock = Mock()
    setting_mock.configure_mock(**{'api_socket_url': None, 'transient_store': True, **overrides})
    return setting_mock


@pytest.fixture(autouse=True)
def user_env(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(f"{MODULE}.get_runtime_dir", lambda: "/run/user/1000")
    monkeypatch.setattr(f"{MODULE}.shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(f"{MODULE}.sys.platform", "linux")
    return tmp_path


@pytest.fixture()
def mock_run():
    with mock.patch(f"{MODULE}.subprocess.run") as run:
        run.return_value = Mock(returncode=0, stderr="")
        yield run


def _commands(mock_run):
    return [call.args[0] for call in mock_run.call_args_list]


#
# TEST: units
#
def test_units_content(user_env):
    units = PodmanService().units()
    root = str(user_env / "data" / "kathara" / "podman")

    assert set(units) == {SOCKET_UNIT, SERVICE_UNIT, CLEANUP_UNIT}
    assert "ListenStream=%t/kathara/podman.sock" in units[SOCKET_UNIT]
    assert "RemoveOnStop=yes" in units[SOCKET_UNIT]
    assert "SocketMode=0600" in units[SOCKET_UNIT]

    service = units[SERVICE_UNIT]
    assert f"Requires={SOCKET_UNIT} {CLEANUP_UNIT}" in service
    assert f"After={SOCKET_UNIT} {CLEANUP_UNIT}" in service
    assert '"--transient-store"' in service
    assert f'"--root" "{root}"' in service
    assert '"%t/kathara/podman-run"' in service
    assert '"/usr/bin/podman"' in service
    assert '"system" "service"' in service

    cleanup = units[CLEANUP_UNIT]
    assert "Type=oneshot" in cleanup
    assert "RemainAfterExit=yes" in cleanup
    assert 'ExecStart=-"/usr/bin/podman"' in cleanup
    assert '"--transient-store"' in cleanup
    assert f'"--root" "{root}"' in cleanup
    assert '"system" "check" "--quick" "--repair" "--force"' in cleanup


def test_units_escape_systemd_specifiers(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "100%"))
    service = PodmanService().units()[SERVICE_UNIT]
    assert "100%%" in service
    assert "%t/kathara/podman-run" in service


def test_units_service_uses_the_conf_override(user_env):
    units = PodmanService().units()
    override = user_env / "data" / "kathara" / "podman-containers.conf"

    assert f'Environment="CONTAINERS_CONF_OVERRIDE={override}"' in units[SERVICE_UNIT]
    assert "CONTAINERS_CONF_OVERRIDE" not in units[CLEANUP_UNIT]
    assert "CONTAINERS_CONF_OVERRIDE" not in units[SOCKET_UNIT]


def test_conf_override_path_is_next_to_the_storage(user_env):
    assert PodmanService.conf_override_path() == str(user_env / "data" / "kathara" / "podman-containers.conf")


def test_conf_override_content():
    assert "[engine]" in CONF_OVERRIDE
    assert f"exit_command_delay = {EXIT_COMMAND_DELAY}" in CONF_OVERRIDE


def test_units_escape_systemd_specifiers_in_the_conf_override(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "100%"))
    service = PodmanService().units()[SERVICE_UNIT]
    assert f'Environment="CONTAINERS_CONF_OVERRIDE={tmp_path}/100%%/kathara/podman-containers.conf"' in service


def test_socket_url():
    assert PodmanService.socket_url() == "unix:///run/user/1000/kathara/podman.sock"


#
# TEST: ensure_running
#
def test_ensure_running_first_and_second_run(user_env, mock_run):
    service = PodmanService()

    assert service.ensure_running() == "unix:///run/user/1000/kathara/podman.sock"
    unit_dir = user_env / "config" / "systemd" / "user"
    for name, content in service.units().items():
        assert (unit_dir / name).read_text() == content
    assert (user_env / "data" / "kathara" / "podman-containers.conf").read_text() == CONF_OVERRIDE
    assert _commands(mock_run) == [
        ["/usr/bin/systemctl", "--user", "daemon-reload"],
        ["/usr/bin/systemctl", "--user", "enable", "--now", SOCKET_UNIT],
        ["/usr/bin/systemctl", "--user", "restart", SOCKET_UNIT],
        ["/usr/bin/systemctl", "--user", "try-restart", SERVICE_UNIT],
    ]

    mock_run.reset_mock()
    service.ensure_running()
    assert _commands(mock_run) == [["/usr/bin/systemctl", "--user", "enable", "--now", SOCKET_UNIT]]


def test_ensure_running_logs_info_only_on_first_install(mock_run, caplog):
    service = PodmanService()

    with caplog.at_level("INFO"):
        service.ensure_running()
    info = [r for r in caplog.records if r.levelname == "INFO"]
    assert len(info) == 1
    assert "Setting up the Kathara Podman service (transient store)" in info[0].getMessage()

    caplog.clear()
    with caplog.at_level("INFO"):
        service.ensure_running()
    assert not [r for r in caplog.records if r.levelname == "INFO"]


def test_ensure_running_rewrites_changed_unit(user_env, mock_run):
    service = PodmanService()
    service.ensure_running()
    (user_env / "config" / "systemd" / "user" / SERVICE_UNIT).write_text("old")

    mock_run.reset_mock()
    service.ensure_running()
    assert _commands(mock_run) == [
        ["/usr/bin/systemctl", "--user", "daemon-reload"],
        ["/usr/bin/systemctl", "--user", "enable", "--now", SOCKET_UNIT],
        ["/usr/bin/systemctl", "--user", "restart", SOCKET_UNIT],
        ["/usr/bin/systemctl", "--user", "try-restart", SERVICE_UNIT],
    ]
    assert (user_env / "config" / "systemd" / "user" / SERVICE_UNIT).read_text() == service.units()[SERVICE_UNIT]


def test_ensure_running_runs_as_the_real_user(mock_run):
    with mock.patch(f"{MODULE}.os.getuid", return_value=1000), mock.patch(f"{MODULE}.os.getgid", return_value=1000):
        PodmanService().ensure_running()

    kwargs = mock_run.call_args.kwargs
    assert kwargs["user"] == 1000
    assert kwargs["group"] == 1000
    assert kwargs["env"]["XDG_RUNTIME_DIR"] == "/run/user/1000"
    assert kwargs["env"]["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/run/user/1000/bus"


def test_ensure_running_systemctl_failure_raises(mock_run):
    mock_run.return_value = Mock(returncode=1, stderr="Failed to connect to user scope bus")
    with pytest.raises(PodmanServiceError, match="Failed to connect to user scope bus"):
        PodmanService().ensure_running()


@pytest.mark.parametrize("missing", ["systemctl", "podman"])
def test_ensure_running_missing_tool_raises(monkeypatch, mock_run, missing):
    monkeypatch.setattr(f"{MODULE}.shutil.which", lambda name: None if name == missing else f"/usr/bin/{name}")
    with pytest.raises(PodmanServiceError, match=f"{missing} not found"):
        PodmanService().ensure_running()


#
# TEST: cleanup
#
def test_cleanup_runs_system_check(user_env, mock_run):
    PodmanService().cleanup()
    command = mock_run.call_args.args[0]
    assert command[0] == "/usr/bin/podman"
    assert command[command.index("--root") + 1] == str(user_env / "data" / "kathara" / "podman")
    assert command[command.index("--runroot") + 1] == "/run/user/1000/kathara/podman-run"
    assert "--transient-store" in command
    assert command[-5:] == ["system", "check", "--quick", "--repair", "--force"]


def test_cleanup_failure_raises(mock_run):
    mock_run.return_value = Mock(returncode=125, stderr="boom")
    with pytest.raises(PodmanServiceError, match="boom"):
        PodmanService().cleanup()


#
# TEST: disable
#
def _result(returncode=0, stdout="", stderr=""):
    return Mock(returncode=returncode, stdout=stdout, stderr=stderr)


def test_disable_does_nothing_when_socket_not_enabled(mock_run, caplog):
    mock_run.side_effect = [_result(returncode=1)]

    with caplog.at_level("INFO"):
        PodmanService().disable()

    assert _commands(mock_run) == [["/usr/bin/systemctl", "--user", "is-enabled", "--quiet", SOCKET_UNIT]]
    assert not caplog.records


def test_disable_does_nothing_without_systemctl(monkeypatch, mock_run):
    monkeypatch.setattr(f"{MODULE}.shutil.which", lambda name: None if name == "systemctl" else f"/usr/bin/{name}")

    PodmanService().disable()

    mock_run.assert_not_called()


def test_disable_with_kathara_devices_only_warns(mock_run, caplog):
    mock_run.side_effect = [_result(), _result(stdout="abc123\n")]

    with caplog.at_level("INFO"):
        PodmanService().disable()

    commands = _commands(mock_run)
    assert len(commands) == 2
    assert "--transient-store" in commands[1]
    assert commands[1][-5:] == ["ps", "--all", "--quiet", "--filter", "label=app=kathara"]
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1
    assert "transient_store" in warnings[0].getMessage()
    assert "kathara wipe" in warnings[0].getMessage()
    assert not [r for r in caplog.records if r.levelname == "INFO"]


def test_disable_stops_the_service_and_keeps_the_storage(user_env, mock_run, caplog):
    storage = user_env / "data" / "kathara" / "podman"
    storage.mkdir(parents=True)
    mock_run.side_effect = [_result(), _result(stdout=""), _result(), _result()]

    with caplog.at_level("INFO"):
        PodmanService().disable()

    assert _commands(mock_run)[2:] == [
        ["/usr/bin/systemctl", "--user", "disable", "--now", SOCKET_UNIT],
        ["/usr/bin/systemctl", "--user", "stop", SERVICE_UNIT],
    ]
    info = [r for r in caplog.records if r.levelname == "INFO"]
    assert len(info) == 1
    assert info[0].getMessage() == (f"Kathara Podman service (transient store) disabled. Its storage is kept in "
                                    f"{storage}: delete it to free space.")
    assert storage.is_dir()


def test_disable_list_failure_raises_and_disables_nothing(mock_run):
    mock_run.side_effect = [_result(), _result(returncode=125, stderr="boom")]

    with pytest.raises(PodmanServiceError, match="boom"):
        PodmanService().disable()

    assert len(_commands(mock_run)) == 2


#
# TEST: in_use
#
@pytest.mark.parametrize("overrides,platform,expected", [
    ({}, "linux", True),
    ({'transient_store': False}, "linux", False),
    ({'api_socket_url': "unix:///run/podman/podman.sock"}, "linux", False),
    ({}, "darwin", False),
    ({}, "win32", False),
])
def test_in_use(monkeypatch, overrides, platform, expected):
    monkeypatch.setattr(f"{MODULE}.sys.platform", platform)
    with mock.patch("src.Kathara.setting.Setting.Setting.get_instance", return_value=_setting_mock(**overrides)):
        assert PodmanService.in_use() is expected


def test_ensure_running_restarts_when_only_the_conf_override_changes(user_env, mock_run):
    service = PodmanService()
    service.ensure_running()
    override = user_env / "data" / "kathara" / "podman-containers.conf"
    override.write_text("[engine]\nexit_command_delay = 300\n")
    mock_run.reset_mock()

    service.ensure_running()

    assert override.read_text() == CONF_OVERRIDE
    assert ["/usr/bin/systemctl", "--user", "daemon-reload"] in _commands(mock_run)
    assert ["/usr/bin/systemctl", "--user", "try-restart", SERVICE_UNIT] in _commands(mock_run)
