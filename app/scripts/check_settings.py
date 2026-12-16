"""Refuses application settings that can't work, before anything changes.

Runs as check_settings' create (in the first seconds of an install, before the
VM is built) and as install_app's precreate and preupdate, where it then also
looks up the node the VM runs on (find_vm, with vm/scripts/get_proxy.py).

A single quote is refused everywhere: the values reach the installer as
'single-quoted' shell values. Messages name the input, never a secret's value.
"""
import re

from dell import ctx
from dell.exceptions import NonRecoverableError
from dell.state import ctx_parameters as inputs

LABELS = {
    "repo_url": "Application Repository URL",
    "repo_branch": "Application Release",
    "azure_vision_endpoint": "Azure Vision Endpoint URL",
    "admin_user": "Web Admin Username",
    "fqdn": "Host Name (FQDN)",
    "rtsp_url": "RTSP Camera URL",
}
SECRET_LABELS = {
    "admin_password": "Web Admin Password",
    "azure_vision_key": "Azure Vision API Key",
    "rtsp_user": "user name in the RTSP Camera Login",
    "rtsp_password": "password in the RTSP Camera Login",
}
MAX_PASSWORD = 128


def text(value):
    """The value as text; a cleared input arrives as null or "None"."""
    value = "" if value is None else str(value)
    return "" if value == "None" else value


def secret_problem(label, value):
    if not value:
        return f"The {label} secret is empty."
    if "'" in value:
        return f"The {label} contains a single quote ('), which can't be passed to the VM."
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return f"The {label} contains a control character, such as a tab or a line break at its end."
    if value.startswith("()"):
        return f"The {label} starts with (), which sudo on the VM removes."
    return None


def problems(settings, secrets):
    found = []
    for name, label in LABELS.items():
        if re.search(r"['\x00-\x20]", text(settings.get(name))):
            found.append(f"{label} contains a space, a control character or a single quote.")
    if not text(settings.get("azure_vision_endpoint")):
        found.append("Azure Vision Endpoint URL is empty. The application needs it.")
    if not re.fullmatch(r"[A-Za-z0-9._@+-]+", text(settings.get("admin_user"))):
        found.append("Web Admin Username can only have letters, digits and . _ @ + -")
    if settings.get("tls_mode") == "auto" and not text(settings.get("fqdn")):
        found.append("TLS Mode auto needs Host Name (FQDN): a public DNS name that points at the VM. "
                     "Set it, or use TLS Mode internal.")

    names = ["azure_vision_key", "admin_password"]
    if text(settings.get("camera_login")):
        names += ["rtsp_user", "rtsp_password"]
    for name in names:
        problem = secret_problem(SECRET_LABELS[name], text(secrets.get(name)))
        if problem:
            found.append(problem)
    if len(text(secrets.get("admin_password"))) > MAX_PASSWORD:
        found.append(f"The Web Admin Password is longer than {MAX_PASSWORD} characters.")
    return found


def find_vm():
    path = ctx.download_resource("vm/scripts/get_proxy.py")
    script = {"__name__": "get_proxy"}
    exec(compile(open(path).read(), path, "exec"), script)
    script["main"]()


def main():
    found = problems(inputs.get("settings") or {}, inputs.get("secrets") or {})
    if found:
        raise NonRecoverableError("These settings can't work: " + " ".join(found) + " Nothing was changed.")
    ctx.logger.info("The application settings can work")
    if inputs.get("find_vm"):
        find_vm()


if __name__ == "__main__":
    main()
