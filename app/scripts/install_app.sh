#!/bin/sh
# create and update for install_app: fetches object_detector_web, runs its
# installer (deploy.sh) with the deployment's settings, checks the result and
# publishes the web address.
#
# Safe to run again on a running application. deploy.sh checks the settings
# first, and keeps the running application when they can't work. It keeps the
# cameras added in the web page, the pictures and the monthly Azure count.
# The fabric plugin runs scripts with `sh`: keep this POSIX.
set -u
# The fabric plugin leaves the settings in an env file on the VM. It holds passwords.
rm -f "$(dirname "$0")/env-$(basename "$0")"

# The release this blueprint was tested with. A tag can be moved, so its commit
# is checked. Keep in step with the default of the repo_branch input.
PINNED_URL="https://github.com/Chubtoad5/object_detector_web.git"
PINNED_REF="v1.2.1"
PINNED_COMMIT="f30981a0b4f5d6347b72be41ca78836224118610"

SRC="$HOME/object_detector_web"
CONFIG=/opt/object_detector_web_app/state/config.json
CAMERAS=/opt/object_detector_web_app/cameras.json
# The values of PAGE_SETTINGS that this blueprint last gave the installer.
SENT=/etc/vision-tech-ops/sent-settings
# These can also be changed in the web page. The installer replaces the page's
# value with every one it is given, so a re-run gives it only the changed ones.
PAGE_SETTINGS="FEATURE_OBJECTS FEATURE_CAPTION FEATURE_OCR FEATURE_PEOPLE CONFIDENCE DRAW_BOXES AZURE_API_VERSION AZURE_MONTHLY_BUDGET AZURE_BUDGET_MODE"

# The installer downloads packages, Python modules and the web server. When one of
# those downloads fails, it is tried again.
TRIES=4
RETRY_WAIT=30
DOWNLOAD_ERRORS='Failed to fetch|Unable to (fetch|connect)|Temporary failure|Could not resolve|[Cc]onnection (timed out|reset|refused)|[Rr]ead timed out|NewConnectionError|curl: \([0-9]+\)'

log() { ctx logger info "$1"; }
warn() { ctx logger warning "$1"; }
fail() { ctx logger error "$1"; exit 1; }

# value_of <setting>: its value, with booleans in lower case. Only for the names
# in PAGE_SETTINGS.
value_of() { eval "printf '%s' \"\${$1:-}\"" | tr '[:upper:]' '[:lower:]'; }

# fetch_app: puts REPO_REF (a tag, branch or commit) into $SRC, whatever an
# earlier run left there.
fetch_app() {
    if [ ! -d "$SRC/.git" ]; then
        rm -rf "$SRC"
        git init -q "$SRC" || fail "Could not create ${SRC}."
    fi
    cd "$SRC" || fail "Could not open ${SRC}."
    git config remote.origin.url "$REPO_URL"
    GIT_TERMINAL_PROMPT=0
    export GIT_TERMINAL_PROMPT
    n=1
    until git fetch -q --depth 1 origin "$REPO_REF"; do
        [ "$n" -lt 3 ] || fail "Could not fetch '${REPO_REF}' from ${REPO_URL}. Check that the tag or branch exists and that the VM reaches the repository. The application on the VM wasn't changed."
        n=$((n + 1))
        sleep 10
    done
    commit=$(git rev-parse 'FETCH_HEAD^{commit}') || fail "'${REPO_REF}' isn't a tag, branch or commit."
    if [ "$REPO_URL" = "$PINNED_URL" ] && [ "$REPO_REF" = "$PINNED_REF" ]; then
        [ "$commit" = "$PINNED_COMMIT" ] \
            || fail "The release ${REPO_REF} isn't the one this blueprint was tested with: its commit is ${commit}, expected ${PINNED_COMMIT}. The application on the VM wasn't changed."
        log "Installing object_detector_web ${REPO_REF} (commit ${commit}, as tested)."
    else
        warn "Installing '${REPO_REF}' from ${REPO_URL} (commit ${commit}). This blueprint was tested with ${PINNED_REF}. A branch can change between two runs."
    fi
    git checkout -q --force --detach "$commit" || fail "Could not check out ${commit}."
    [ -f deploy.sh ] || fail "'${REPO_REF}' has no deploy.sh."
    chmod +x deploy.sh
}

# pick_page_settings: unsets the PAGE_SETTINGS that didn't change since the last
# run, so that the installer keeps what is set in the web page.
pick_page_settings() {
    sudo test -f "$CONFIG" || return 0   # a first install takes them all
    if [ ! -f "$SENT" ]; then
        for name in $PAGE_SETTINGS; do unset "$name"; done
        warn "The detection and Azure budget settings stay as they are in the web page: an earlier version of this blueprint installed the application, so it isn't known which of them changed. Change them in the web page, or in the next update."
        return 0
    fi
    changed=""
    for name in $PAGE_SETTINGS; do
        if [ "$(value_of "$name")" = "$(sed -n "s/^${name}=//p" "$SENT")" ]; then
            unset "$name"
        else
            changed="${changed} ${name}=$(value_of "$name")"
        fi
    done
    log "Settings that the web page can change too:${changed:- none changed in the form}. The others stay as they are in the page."
}

# The first data NIC: data0, or enp1s0 on a VM whose NIC names aren't pinned.
data_ip() {
    for nic in data0 enp1s0; do
        [ -e "/sys/class/net/$nic" ] || continue
        ip -4 -o addr show dev "$nic" scope global | awk '{ sub("/.*", "", $4); print $4; exit }'
        return
    done
}

# camera_slot: the number (1 to 8) under which to store the form's camera, or
# nothing when all are taken. The installer stores RTSP_URL as cam1, and drops a
# camera with the same ID that was added in the web page. Keeps the number the
# form's camera has now, so that it stays the same camera.
camera_slot() {
    sudo python3 -I - "$CAMERAS" <<'PY'
import json, sys
try:
    with open(sys.argv[1]) as f:
        cameras = [c for c in json.load(f)["cameras"] if isinstance(c, dict)]
except (OSError, ValueError, KeyError, TypeError):
    cameras = []
from_page = {c.get("id") for c in cameras if c.get("source") != "env"}
from_form = {c.get("id") for c in cameras if c.get("source") == "env"}
free = [n for n in range(1, 9) if "cam%d" % n not in from_page]
print(next((n for n in free if "cam%d" % n in from_form), free[0] if free else ""))
PY
}

# healthz: the HTTP status of the web page's health page, through Caddy. "blank"
# when Caddy answers for another address (an empty page with status 200).
healthz() {
    set -- -sk -w '\n%{http_code}' --max-time 10
    if [ "$TLS_MODE" = "auto" ]; then
        # Caddy serves only the host name, which may not resolve to this VM from here.
        set -- "$@" --resolve "${FQDN}:${TCP_PORT}:${MGMT_IP}" "https://${FQDN}:${TCP_PORT}/healthz"
    else
        set -- "$@" "${scheme}://${MGMT_IP}:${TCP_PORT}/healthz"
    fi
    answer=$(curl "$@" 2>/dev/null)
    status=$(printf '%s' "$answer" | tail -n 1)
    case "$answer" in
        *'"status"'*) ;;
        *) [ "$status" = "200" ] && status="blank" ;;
    esac
    echo "$status"
}

# Values for the next run's pick_page_settings, before any of them is unset.
sent_now=$(for name in $PAGE_SETTINGS; do echo "${name}=$(value_of "$name")"; done)

fetch_app
pick_page_settings

# Without this, the installer takes the VM's first address, which can be the
# management NIC's.
MGMT_IP=$(data_ip)
[ -n "$MGMT_IP" ] || fail "The VM's first NIC has no IPv4 address."
export MGMT_IP

# No secret selected: the values are empty or "None".
case "${RTSP_SECRET:-}" in ''|None) unset RTSP_USER RTSP_PASSWORD ;; esac
unset RTSP_SECRET
if [ -n "${RTSP_URL:-}" ]; then
    slot=$(camera_slot)
    [ -n "$slot" ] || fail "The web page already has 8 cameras of its own. Remove one there, or clear RTSP Camera URL. The application on the VM wasn't changed."
    if [ "$slot" != 1 ]; then
        log "The camera from the form is camera ${slot}: the lower numbers are cameras added in the web page."
        eval "export CAMERA_${slot}_NAME='RTSP Camera' CAMERA_${slot}_URL=\"\$RTSP_URL\""
        [ -z "${RTSP_USER:-}" ] || eval "export CAMERA_${slot}_USER=\"\$RTSP_USER\" CAMERA_${slot}_PASSWORD=\"\$RTSP_PASSWORD\""
        unset RTSP_URL RTSP_USER RTSP_PASSWORD
    fi
fi

log "Running the installer (a first install takes a few minutes)."
out=$(mktemp)
try=1
while :; do
    sudo -E ./deploy.sh install > "$out" 2>&1
    rc=$?
    cat "$out"
    [ "$rc" -ne 0 ] || break
    reason=$(grep -E 'ERROR|^E: ' "$out" | tail -n 3 | tr '\n' ' ')
    [ -n "$reason" ] || reason=$(tail -n 5 "$out" | tr '\n' ' ')
    # A package mirror or download site can be out of step for a while: try
    # again, but only for that. Any other error gives the same result again.
    grep -qE "$DOWNLOAD_ERRORS" "$out" || break
    [ "$try" -lt "$TRIES" ] || { reason="downloads failed ${TRIES} times. Check the VM's internet access, or run an update with the same settings later to try again. ${reason}"; break; }
    warn "A download failed, trying again in ${RETRY_WAIT}s (${try} of ${TRIES}): ${reason}"
    sleep "$RETRY_WAIT"
    try=$((try + 1))
done
rm -f "$out"
[ "$rc" -eq 0 ] || fail "The installer failed (exit ${rc}): ${reason}"

printf '%s\n' "$sent_now" | sudo install -D -m 644 /dev/stdin "$SENT" || warn "Could not write ${SENT}."

# The three services and the health page. deploy.sh asks the application itself;
# this goes through the web server, with the address the user will open.
scheme=https
[ "$TLS_MODE" = "none" ] && scheme=http
n=0
while :; do
    code=$(healthz)
    [ "$code" = "200" ] && break
    n=$((n + 1))
    [ "$n" -lt 10 ] || break
    sleep 3
done
for svc in od-cameras od-web od-caddy; do
    systemctl is-active --quiet "$svc" || fail "The service ${svc} isn't running. On the VM: journalctl -u ${svc}"
done
web_url="${scheme}://${MGMT_IP}:${TCP_PORT}/"
web_fqdn_url="N/A"
[ -n "${FQDN:-}" ] && web_fqdn_url="${scheme}://${FQDN}:${TCP_PORT}/"
if [ "$code" != "200" ]; then
    if [ "$TLS_MODE" = "auto" ]; then
        # Let's Encrypt can take a while, and the name may not point here yet.
        warn "The services run, but ${web_fqdn_url} doesn't answer yet (HTTP ${code}). It needs a Let's Encrypt certificate: ${FQDN} must point at this VM, with ports 80 and 443 reachable from the internet."
    else
        fail "The services run, but ${web_url}healthz answers HTTP ${code} instead of its status. On the VM: journalctl -u od-caddy -u od-web"
    fi
fi

ctx instance runtime-properties web_url "$web_url"
ctx instance runtime-properties web_fqdn_url "$web_fqdn_url"
ctx instance runtime-properties web_http_code "$code"
ctx instance runtime-properties services_running "true"
ctx instance runtime-properties app_version "$(./deploy.sh version) (${REPO_REF}, commit ${commit})"
if [ "$TLS_MODE" = "auto" ]; then
    log "Web page: ${web_fqdn_url} (HTTP ${code})"
else
    log "Web page: ${web_url} (HTTP ${code})"
fi
