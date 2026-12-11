# Changelog: Podman manager

Changes of the Podman manager of Kathará (`manager_type` = `podman`), kept apart from the main
[CHANGELOG](CHANGELOG.md).

## [Unreleased] - transient_store

### Added
- Add the `transient_store` setting (Linux only, default `false`). Kathará runs its own Podman API service, through the `kathara-podman.socket` and `kathara-podman.service` systemd user units. The service uses `--transient-store` and a separate storage in `~/.local/share/kathara/podman`, so a reboot never leaves stale devices behind:
  - the storage left over by the previous boot is repaired once per boot by `kathara-podman-cleanup.service` (`podman system check --quick --repair --force`), and again on `kathara wipe`
  - devices are not kept across reboots
  - images are downloaded again into the Kathará storage, separate from the images of the user Podman
  - `api_socket_url`, if set, takes precedence; on macOS the option is ignored with a warning
  - the first setup is announced with an info message; the socket is only accessible by the user (`0600`)
- Disable the dedicated Podman service automatically when `transient_store` is turned off (see [Disabling `transient_store`](#disabling-transient_store))
- Add a "Podman Service" submenu to `kathara settings`, which groups the custom Podman socket and `transient_store` options

### Changed
- After a network plugin update, also restart the dedicated Podman service when it is in use
- The user `systemctl` calls (real user and session environment, needed by the setuid binary) are shared between the network plugin and the dedicated Podman service

## Podman manager - 2026-10-01 to 2026-11-14

### Added
- Add a rootless Podman manager for rootless Podman 5 on Linux (`manager_type` = `podman`)
- Install the Kathará netavark network plugin automatically on first use, in `~/.local/share/kathara/katharanp`, registered through the `containers.conf` drop-in `~/.config/containers/containers.conf.d/kathara.conf`. The download is verified with its checksum and replaces the installation atomically, then the user Podman service is restarted
- Add the `network_plugin` setting: `katharanp_vde` (default, VDE userspace switches) or `katharanp` (Linux bridges; LACP frames cannot cross them)
- Add the `hosthome_mount`, `shared_mount`, `image_update_policy` and `shared_cds` settings, as in the Docker manager. On SELinux hosts `hosthome_mount` disables label separation for the devices
- Add the `api_socket_url` setting, to connect to a custom local Podman socket (`unix://` only: a remote connection cannot install the network plugin)
- Support macOS through the default rootless `podman machine` VM: socket discovery, and installation of the network plugin inside the VM
- Support Windows inside WSL, in a Linux distro with Podman 5 and systemd enabled (native Windows is rejected with a hint)
- Translate common start errors into clear messages: `ulimit` values above the user limits, ports below `net.ipv4.ip_unprivileged_port_start`
- Show a platform-specific hint when the Podman service does not respond

### Changed
- Never raise privileges in the Podman manager: it only talks to the user's own rootless socket. Running Kathará as root is rejected
- Restart the user Podman service as the real user, with the session environment, so it also works from the setuid binary
- Remove devices that fail to start
- Kill devices at once on forced removal (`timeout=0`, as `docker rm -f`): `lclean` no longer waits 10 seconds per device

### Fixed
- Tolerate the pasta AppArmor denial on device removal (Ubuntu 26.04): `lclean` no longer stops before deleting the collision domains

### Not supported (rootless)
- Privileged devices, collision domains shared between users, external collision domains, `wipe` and statistics of all users: they fail with an explicit error

## Disabling `transient_store`

1. While `transient_store` is still enabled, remove the devices that run in the dedicated service:

   ```bash
   kathara wipe
   ```

2. Turn the option off: `kathara settings` → "Podman Service" → "Use a dedicated Podman service with a transient store" → "No". Or set `"transient_store": false` in `kathara.conf`.

3. Run any Kathará command that uses Podman (for example `kathara list`). Kathará stops and disables the `kathara-podman.socket` and `kathara-podman.service` units and prints the storage path once. From then on it uses the user Podman socket again.

   If the dedicated service still has devices (step 1 was skipped), nothing is disabled and a warning is printed: enable `transient_store` again, run `kathara wipe`, then turn it off.

4. Optional: the storage in `~/.local/share/kathara/podman` is kept. Its files belong to the user namespace, so delete it from inside it:

   ```bash
   podman unshare rm -rf ~/.local/share/kathara/podman
   ```

   The unit files stay in `~/.config/systemd/user`, disabled. To remove them as well:

   ```bash
   rm ~/.config/systemd/user/kathara-podman.socket ~/.config/systemd/user/kathara-podman.service ~/.config/systemd/user/kathara-podman-cleanup.service
   ```

   ```bash
   systemctl --user daemon-reload
   ```
