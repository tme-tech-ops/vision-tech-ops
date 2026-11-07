# Changelog for vision-tech-ops

The version is also the catalog revision to upload the blueprint as.

## 1.0.1.0 - unreleased

- Added: input **Host Name (FQDN)** (`fqdn`), passed to the installer as
  `FQDN`. object_detector_web `v1.1.0`, which this blueprint gets from `main`,
  refuses TLS Mode `auto` without one, and before this input the blueprint
  sent none, so an `auto` deployment failed its next install or update. With
  `internal`, the self-signed certificate also covers the name.
- Added: capability `web_fqdn_url`. With TLS Mode `auto`, the postcheck probes
  the web UI by that name, resolved to the VM, because Caddy then serves only
  that name.
- Changed: the changelog is `CHANGELOG.md`. A `.yaml` changelog can be picked as
  the upload entry point.
- Fixed: the version label said 1.0.0.0 in 1.0.0.1.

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
