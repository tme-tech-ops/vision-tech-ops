#!/bin/sh
# create for env_precheck: installs git on the VM and checks that the VM can
# reach the application's repository, before the installer runs.
# The fabric plugin runs scripts with `sh`: keep this POSIX.
set -u
rm -f "$(dirname "$0")/env-$(basename "$0")"

log() { ctx logger info "$1"; }
fail() { ctx logger error "$1"; exit 1; }

# Ubuntu cloud images do not ship git.
if ! command -v git >/dev/null 2>&1; then
    log "Installing git."
    n=1
    until { sudo apt-get -o DPkg::Lock::Timeout=300 update -qq \
        && sudo DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=300 install -y -qq git; } >/dev/null; do
        [ "$n" -lt 4 ] || fail "Could not install git. Does the VM reach the internet (DNS, gateway, proxy)?"
        n=$((n + 1))
        sleep 30
    done
fi

n=1
until GIT_TERMINAL_PROMPT=0 git ls-remote "$REPO_URL" HEAD >/dev/null; do
    [ "$n" -lt 3 ] || fail "The VM can't read ${REPO_URL}. Check the repository URL and the VM's network."
    n=$((n + 1))
    sleep 10
done
log "The VM can read ${REPO_URL}."
