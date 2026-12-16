"""check_settings.py, app_drift.py and the application's definitions, without DAP."""
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import jmespath
import yaml

ROOT = Path(__file__).resolve().parents[1]
APP = yaml.safe_load((ROOT / "app/definitions.yaml").read_text())
INPUTS = yaml.safe_load((ROOT / "app/inputs.yaml").read_text())["inputs"]
GOOD = {"repo_url": "https://example.com/a.git", "repo_branch": "v1", "azure_login": "azure",
        "azure_vision_endpoint": "https://example.com/", "admin_user": "admin", "admin_login": "login",
        "tls_mode": "internal", "fqdn": None, "rtsp_url": "", "camera_login": None, "web_port": 443,
        "confidence": 0.5, "usb": None}
SECRETS = {"admin_password": "a $b`c\"d\\e", "azure_vision_key": "k", "rtsp_user": None, "rtsp_password": None}


def load(name):
    ctx = mock.MagicMock()
    ctx.instance.runtime_properties = {}
    inputs = {}
    modules = {"dell": types.SimpleNamespace(ctx=ctx),
               "dell.state": types.SimpleNamespace(ctx_parameters=inputs),
               "dell.exceptions": types.SimpleNamespace(NonRecoverableError=type("NonRecoverableError", (Exception,), {}))}
    namespace = {"__name__": "under_test"}
    with mock.patch.dict(sys.modules, modules):
        exec(compile((ROOT / "app/scripts" / name).read_text(), name, "exec"), namespace)
    return namespace, ctx, inputs


class CheckSettingsTests(unittest.TestCase):
    def found(self, settings=None, secrets=None):
        script, _, _ = load("check_settings.py")
        return script["problems"]({**GOOD, **(settings or {})}, {**SECRETS, **(secrets or {})})

    def test_good(self):
        self.assertEqual([], self.found())
        self.assertEqual([], self.found({"tls_mode": "auto", "fqdn": "a.example.com"}))
        self.assertEqual([], self.found({"camera_login": "cam"}, {"rtsp_user": "u", "rtsp_password": "p @:/"}))

    def test_auto_needs_a_name(self):
        for name in (None, "", "None"):
            with self.subTest(fqdn=name):
                self.assertIn("Host Name", self.found({"tls_mode": "auto", "fqdn": name})[0])

    def test_bad_settings(self):
        for settings in ({"azure_vision_endpoint": ""}, {"admin_user": "a b"}, {"admin_user": ""},
                         {"rtsp_url": "rtsp://a/'b"}, {"repo_branch": "x y"}):
            with self.subTest(settings=settings):
                self.assertTrue(self.found(settings))

    def test_bad_secrets_are_named_but_never_shown(self):
        for value in ("", "topsecret'", "topsecret\n", "()topsecret"):
            with self.subTest(value=value):
                found = " ".join(self.found(secrets={"admin_password": value}))
                self.assertIn("Web Admin Password", found)
                self.assertNotIn("topsecret", found)
        self.assertTrue(self.found(secrets={"admin_password": "x" * 129}))
        self.assertEqual([], self.found(secrets={"admin_password": "x" * 128}))

    def test_camera_login_counts_only_when_selected(self):
        self.assertEqual([], self.found(secrets={"rtsp_password": "a'b"}))
        self.assertTrue(self.found({"camera_login": "cam"}, {"rtsp_user": "u", "rtsp_password": "a'b"}))
        self.assertTrue(self.found({"camera_login": "cam"}, {"rtsp_user": "", "rtsp_password": "p"}))


class DriftTests(unittest.TestCase):
    def drift(self, applied, desired):
        script, ctx, inputs = load("app_drift.py")
        if applied is not None:
            inputs["settings"] = applied
            script["record"]()
        inputs["settings"] = desired
        script["check_drift"]()
        return ctx.returns.call_args[0][0]

    def test_unchanged(self):
        self.assertIsNone(self.drift(GOOD, dict(GOOD)))
        # A cleared input, and a number the form sends back as a whole number.
        self.assertIsNone(self.drift({**GOOD, "confidence": 1.0, "fqdn": ""}, {**GOOD, "confidence": 1, "fqdn": "None"}))

    def test_changes(self):
        for change in ({"web_port": 8443}, {"repo_branch": "v2"}, {"admin_login": "other"}, {"usb": ["USB-3"]},
                       {"confidence": 0.6}):
            with self.subTest(change=change):
                self.assertEqual(1, self.drift(GOOD, {**GOOD, **change})["diff_count"])

    def test_which_usb_port_does_not_matter_to_the_application(self):
        self.assertIsNone(self.drift({**GOOD, "usb": ["USB-3"]}, {**GOOD, "usb": ["USB-4"]}))

    def test_installed_by_an_earlier_version(self):
        self.assertIn("no applied settings", self.drift(None, GOOD)["diff"])

    def test_a_login_in_the_camera_url_is_seen_but_not_shown(self):
        a, b = ({**GOOD, "rtsp_url": f"rtsp://me:{p}@cam/1"} for p in ("hunter2", "p@ss/w"))
        found = self.drift(a, b)
        self.assertEqual(1, found["diff_count"])
        for secret in ("hunter2", "p@", "ss/w", "me:"):
            self.assertNotIn(secret, found["diff"])
        self.assertEqual("rtsp_url: 'rtsp://****@cam/1' -> 'rtsp://****@cam/1'", found["diff"])
        self.assertIsNone(self.drift(a, a))


class DefinitionTests(unittest.TestCase):
    env = APP["dsl_definitions"]["install_app_op"]["inputs"]["process"]["env"]

    def test_pin_matches_the_default(self):
        script = (ROOT / "app/scripts/install_app.sh").read_text()
        self.assertEqual(INPUTS["repo_branch"]["default"], re.search(r'^PINNED_REF="(.*)"', script, re.M)[1])
        self.assertEqual(INPUTS["repo_url"]["default"], re.search(r'^PINNED_URL="(.*)"', script, re.M)[1])

    def test_text_values_are_quoted(self):
        for name in ("REPO_URL", "REPO_REF", "AZURE_VISION_KEY", "AZURE_VISION_ENDPOINT", "ADMIN_USER", "ADMIN_PASSWORD",
                     "FQDN", "RTSP_URL", "RTSP_SECRET", "RTSP_USER", "RTSP_PASSWORD"):
            with self.subTest(name=name):
                parts = self.env[name]["concat"]
                self.assertEqual(("'", "'"), (parts[0], parts[-1]))

    def test_usb_camera_only_with_a_port(self):
        expression = self.env["ENABLE_USB"]["jmespath"][0]
        for on, usb, wanted in ((True, None, False), (True, [], False), (True, ["USB-3"], True), (False, ["USB-3"], False)):
            with self.subTest(passthrough=on, usb=usb):
                self.assertIs(wanted, jmespath.search(expression, [on, usb]))

    def test_every_setting_of_the_installer_is_compared(self):
        def names(value):
            if isinstance(value, dict):
                return {value["get_input"]} if isinstance(value.get("get_input"), str) else set().union(*map(names, value.values()), set())
            return set().union(*map(names, value), set()) if isinstance(value, list) else set()
        self.assertEqual(names(self.env), names(APP["dsl_definitions"]["app_settings"]))


if __name__ == "__main__":
    unittest.main()
