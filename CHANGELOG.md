# Changelog for vision-tech-ops

The version is also the catalog revision to upload the blueprint as.

## 1.1.0.0 - 2026-12-16

Tested with DAP 2.1.1.3 and DDPC 4.4.0.0. Use 1.0.0.1 for DAP 2.0 with DDPC 4.2.

Safe updates:

- Fixed: an update with automatic reinstall, which is the default, ran the
  whole installation again. It overwrote the cameras and settings that were
  made in the web page. Now only a part whose settings changed is updated, and
  the installer gets only the page settings that changed in the form.
- Fixed: every update restarted the VM, also when nothing about the VM changed.
- Added: the VM's vCPUs, memory, OS disk (only larger) and USB ports can be
  changed by an update. The other VM inputs are locked, because a change would
  have had no effect or would have replaced the VM.
- Added: wrong settings are refused before the VM is built or the application
  is changed, with a clear message.
- Added: failed downloads are tried again, and an update can finish an install
  that failed.

Passwords and keys:

- Fixed: the admin password, the Azure key and the camera URL with its login
  were in the deployment's log in plain text. **Change the passwords and the
  key of a deployment that was installed with 1.0.0.1**: its log keeps them.
- Fixed: `$`, `"`, a backtick or `\` in a password or key was changed on its
  way to the VM, or made the installation fail.
- Added: input **RTSP Camera Login** (`rtsp_credentials`), a secret with the
  camera's user and password, so that they don't have to be in the URL.

Application:

- Changed: the blueprint installs the release `v1.2.1` of object_detector_web
  and checks its commit, instead of whatever the branch `main` holds that day.
- Added: input **Host Name (FQDN)** (`fqdn`) and the capability `web_fqdn_url`.
  TLS Mode `auto` needs the name. With `internal`, the self-signed certificate
  also covers it.
- Added: capability `app_version`.
- Fixed: the check after the installation accepted an empty page. It now needs
  the application's own health answer.
- Fixed: the page showed a "USB Camera" that can't work when no USB port was
  picked.
- Fixed: a camera that was added in the web page is no longer replaced when the
  RTSP camera is set in the form later.

VM and blueprint:

- Changed: the VM part is the current one of infra-dev-apps 4.4.0: fixed names
  for the network cards, a management card that stays after a change, and a
  connection that follows the VM to the node where it runs.
- Changed: plugin versions: edge 3.3.33.0, utilities 3.2.3.0 and fabric 3.4.3.0
  or later.
- Changed: the changelog is `CHANGELOG.md`. A `.yaml` changelog can be picked as
  the upload entry point.

## Earlier versions

```yaml
1.0.0.1:
  - ticket: vision-tech-ops-plan
    developer: R. Meyer
    description: |
      Fix prepare_passwd.py to hash the VM password with bcrypt instead of the
      stdlib `crypt` module (removed in Python 3.13; the deployment agent runs
      3.14). Matches the reference edge-cloudinit-linux approach. Found during
      Gw5200 smoke test (install failed at prepare_config: "No module named
      'crypt'").

1.0.0.0:
  - ticket: vision-tech-ops-plan
    developer: R. Meyer
    description: |
      Initial single-deployment blueprint. Provisions an Ubuntu 24.04
      cloud-image VM on a NativeEdge Endpoint (VM half ported from
      infra-dev-apps/vm) and deploys the object_detector_web application
      via its deploy.sh installer (app half modeled on object-tech-ops /
      registry-tech-ops). USB passthrough enabled by default with a live
      hardware-populated device picker; RTSP fallback input provided.
      Fixed a SyntaxError (missing commas) in the ported get_target_id.py.
```
