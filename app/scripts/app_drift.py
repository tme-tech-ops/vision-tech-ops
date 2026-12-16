"""Day-2 drift for install_app (desired state).

action=check_drift: compares the desired settings (evaluated with the update's
new inputs) with the ones the last successful run applied. A difference makes
the update workflow run install_app's update, which re-runs the installer in
place. Nothing on the VM is touched, so it needs no SSH session. Read-only.

action=record: stores the settings as applied. Runs after a successful install
(poststart) and update (postupdate), so a failed run is retried by the next
update.

Secrets are compared by name: a new value in the same secret isn't seen here.
Heal install_app to apply one.
"""
import hashlib
import re
from datetime import datetime

from dell import ctx
from dell.state import ctx_parameters as inputs

KEY = "applied_settings"


def safe_url(url):
    """The URL without a login in it, plus a short hash so that a changed login is seen."""
    hidden = re.sub(r"//.*@", "//****@", url)
    return url if hidden == url else f"{hidden} ({hashlib.sha256(url.encode()).hexdigest()[:8]})"


def canonical(settings):
    """The settings as text, in one form: null, "" and "None" are all 'not set'."""
    result = {}
    for name, value in settings.items():
        if name == "usb":  # only whether there is a USB camera matters to the application
            name, value = "usb_camera", bool(value) and value != "None"
        value = "" if value is None or value == "None" else value
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = int(value) if value == int(value) else value  # 1 and 1.0 are the same
        result[name] = str(value)
    for name in ("repo_url", "rtsp_url"):
        result[name] = safe_url(result.get(name, ""))
    return result


def shown(value):
    """A recorded value for the log: without safe_url's hash, which could help to guess a weak password."""
    return repr(re.sub(r"(//\*\*\*\*@.*) \([0-9a-f]{8}\)$", r"\1", value or ""))


def check_drift():
    desired = canonical(inputs.get("settings") or {})
    applied = ctx.instance.runtime_properties.get(KEY)
    if applied is None:
        lines = ["no applied settings recorded (installed before 1.1.0.0): re-running the installer"]
    else:
        lines = [f"{name}: {shown(applied.get(name))} -> {shown(value)}"
                 for name, value in sorted(desired.items()) if applied.get(name) != value]
    if not lines:
        ctx.logger.info("install_app: no drift (the application's settings are unchanged)")
        ctx.returns(None)
        return
    ctx.logger.info("install_app drift: " + "; ".join(lines))
    ctx.returns({
        "resource_id": ctx.instance.id,
        "diff_count": len(lines),
        "diff": "\n".join(lines),
        "state_drift": None,
        "time": datetime.now().isoformat(timespec="microseconds"),
    })


def record():
    # Top-level key: nested runtime-property writes are lost in update operations.
    ctx.instance.runtime_properties[KEY] = canonical(inputs.get("settings") or {})
    ctx.instance.update()
    ctx.logger.info("install_app: applied settings recorded")


if __name__ == "__main__":
    {"check_drift": check_drift, "record": record}[inputs["action"]]()
