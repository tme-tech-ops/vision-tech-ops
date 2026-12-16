"""install_app.sh from end to end, with stubs for the VM's commands (ctx, sudo, ip, curl, systemctl) and a local git
repository with a deploy.sh that only writes down its settings. Needs git and python3."""
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / "app/scripts/install_app.sh").read_text()
DEPLOY = """#!/bin/bash
[ "$1" = version ] && { echo 9.9; exit; }
echo run >> "$OUT.runs"
[ "$(wc -l < "$OUT.runs")" -gt "${BROKEN_MIRROR:-0}" ] || { echo "E: Failed to fetch http://mirror.example/a.deb  404  Not Found"; exit 100; }
[ "${TLS_MODE}" = bad ] && { echo "ERROR: no such mode" >&2; exit 1; }
python3 -c 'import json,os; json.dump(dict(os.environ), open(os.environ["OUT"], "w"))'
"""
STUBS = {
    "ctx": 'echo "$*" >> "$LOG"',
    "sudo": '[ "$1" = -E ] && shift; exec "$@"',
    "ip": 'echo "2: data0 inet 192.0.2.5/24 scope global data0"',
    "curl": 'printf \'%s\\n%s\' "${HEALTH:-{\\"status\\":\\"ok\\"\\}}" 200',
    "systemctl": "exit 0",
    "sleep": "exit 0",
}
PAGE = "FEATURE_OBJECTS FEATURE_CAPTION FEATURE_OCR FEATURE_PEOPLE CONFIDENCE DRAW_BOXES AZURE_API_VERSION AZURE_MONTHLY_BUDGET AZURE_BUDGET_MODE".split()


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name in ("bin", "home", "app/state", "etc", "repo", "net/data0"):
            (self.dir / name).mkdir(parents=True)
        for name, body in STUBS.items():
            (self.dir / "bin" / name).write_text("#!/bin/bash\n" + body + "\n")
            (self.dir / "bin" / name).chmod(0o755)
        (self.dir / "repo/deploy.sh").write_text(DEPLOY)
        self.git("init", "-q", "-b", "main")
        self.commit("one")
        self.git("tag", "v1")
        script = SCRIPT
        for old, new in (("/opt/object_detector_web_app", "app"), ("/etc/vision-tech-ops", "etc"), ("/sys/class/net", "net")):
            self.assertIn(old, script)
            script = script.replace(old, str(self.dir / new))
        self.script = self.dir / "install_app.sh"
        self.script.write_text(script)

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.dir / "repo",
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, text):
        (self.dir / "repo/file").write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", text)
        return self.git("rev-parse", "HEAD")

    def run_it(self, ok=True, **env):
        """Runs the script; returns what deploy.sh got, or None. self.log has the messages."""
        out, log = self.dir / "out.json", self.dir / "log"
        out.unlink(missing_ok=True)
        (self.dir / "out.json.runs").unlink(missing_ok=True)
        log.write_text("")
        (self.dir / "env-install_app.sh").write_text("secrets")
        base = {"PATH": f"{self.dir}/bin:{os.environ['PATH']}", "HOME": str(self.dir / "home"), "OUT": str(out), "LOG": str(log),
                "REPO_URL": str(self.dir / "repo"), "REPO_REF": "main", "TLS_MODE": "internal", "TCP_PORT": "443", "FQDN": "",
                "ADMIN_PASSWORD": "a $b`c\"d\\e", "RTSP_URL": "", "RTSP_SECRET": "", "RTSP_USER": "None", "RTSP_PASSWORD": "None",
                "FEATURE_OBJECTS": "True", "FEATURE_CAPTION": "True", "FEATURE_OCR": "False", "FEATURE_PEOPLE": "False",
                "CONFIDENCE": "0.5", "DRAW_BOXES": "True", "AZURE_API_VERSION": "v4", "AZURE_MONTHLY_BUDGET": "4500",
                "AZURE_BUDGET_MODE": "soft"}
        result = subprocess.run(["sh", str(self.script)], env={**base, **env}, capture_output=True, text=True)
        self.log = log.read_text()
        self.assertEqual(0 if ok else 1, result.returncode, result.stderr + self.log)
        self.assertFalse((self.dir / "env-install_app.sh").exists())
        return json.loads(out.read_text()) if out.exists() else None

    @staticmethod
    def page(got):
        return [n for n in PAGE if n in got]

    def installed(self, cameras=()):
        """As after a first run: the application's files are there."""
        (self.dir / "app/state/config.json").write_text("{}")
        (self.dir / "app/cameras.json").write_text(json.dumps({"cameras": list(cameras)}))

    def test_first_install_gets_everything(self):
        got = self.run_it()
        self.assertEqual([], [n for n in PAGE if n not in got])
        self.assertEqual("192.0.2.5", got["MGMT_IP"])
        self.assertEqual("a $b`c\"d\\e", got["ADMIN_PASSWORD"])
        self.assertNotIn("RTSP_USER", got)
        self.assertIn("runtime-properties web_url https://192.0.2.5:443/", self.log)
        self.assertIn("app_version 9.9 (main, commit ", self.log)

    def test_update_sends_only_the_changed_page_settings(self):
        self.run_it()
        self.installed()
        self.assertEqual([], self.page(self.run_it(TCP_PORT="8443")))
        self.assertEqual(["CONFIDENCE"], self.page(self.run_it(CONFIDENCE="0.7")))
        self.assertEqual([], self.page(self.run_it(CONFIDENCE="0.7")))

    def test_a_failed_run_is_not_recorded(self):
        self.run_it()
        self.installed()
        self.assertIsNone(self.run_it(ok=False, CONFIDENCE="0.7", TLS_MODE="bad"))
        self.assertIn("no such mode", self.log)
        self.assertEqual("0.7", self.run_it(CONFIDENCE="0.7")["CONFIDENCE"])

    def test_only_failed_downloads_are_tried_again(self):
        self.assertIsNotNone(self.run_it(BROKEN_MIRROR="2"))
        self.assertEqual(2, self.log.count("A download failed"))
        self.assertIsNone(self.run_it(ok=False, BROKEN_MIRROR="9"))
        self.assertIn("downloads failed 4 times", self.log)
        self.assertIn("mirror.example/a.deb", self.log)
        self.run_it(ok=False, TLS_MODE="bad")
        self.assertNotIn("A download failed", self.log)

    def test_first_update_of_an_older_install_sends_none(self):
        self.installed()
        self.assertEqual([], self.page(self.run_it(CONFIDENCE="0.7")))
        self.assertIn("stay as they are in the web page", self.log)

    def test_switches_between_branch_and_tag(self):
        head = self.commit("two")
        source = self.dir / "home/object_detector_web"
        self.run_it()
        self.assertEqual("two", (source / "file").read_text())
        self.run_it(REPO_REF="v1")
        self.assertEqual("one", (source / "file").read_text())
        (source / "file").write_text("changed on the VM")
        self.run_it(REPO_REF=head)
        self.assertEqual("two", (source / "file").read_text())
        self.assertIsNone(self.run_it(ok=False, REPO_REF="nope"))
        self.assertIn("Could not fetch 'nope'", self.log)

    def test_a_clone_made_by_1_0_0_1(self):
        source = self.dir / "home/object_detector_web"
        subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "main", f"file://{self.dir}/repo", source], check=True)
        self.run_it(REPO_REF="v1")
        self.assertIn("main, commit", self.log.replace("v1, commit", "main, commit"))
        self.assertEqual("one", (source / "file").read_text())

    def test_the_pinned_tag_must_be_the_tested_commit(self):
        for commit, ok in (("0" * 40, False), (self.git("rev-parse", "v1"), True)):
            text = re.sub(r'PINNED_COMMIT=".*"', f'PINNED_COMMIT="{commit}"', self.script.read_text())
            text = re.sub(r'PINNED_URL=".*"', f'PINNED_URL="{self.dir}/repo"', re.sub(r'PINNED_REF=".*"', 'PINNED_REF="v1"', text))
            self.script.write_text(text)
            with self.subTest(ok=ok):
                self.assertEqual(ok, self.run_it(ok=ok, REPO_REF="v1") is not None)

    def test_camera_login(self):
        got = self.run_it(RTSP_URL="rtsp://c/1", RTSP_SECRET="cam", RTSP_USER="u", RTSP_PASSWORD="p $x\"")
        self.assertEqual(("rtsp://c/1", "u", "p $x\""), (got["RTSP_URL"], got["RTSP_USER"], got["RTSP_PASSWORD"]))

    def test_the_forms_camera_never_takes_the_place_of_a_page_camera(self):
        page = [{"id": "cam1"}, {"id": "cam3"}, {"id": "usb0", "source": "env"}]
        form = {"RTSP_URL": "rtsp://c/1", "RTSP_SECRET": "cam", "RTSP_USER": "u", "RTSP_PASSWORD": "p $x\""}
        for mine, number in (([], 2), ([{"id": "cam4", "source": "env"}], 4)):
            with self.subTest(number=number):
                self.installed(page + mine)
                got = self.run_it(**form)
                self.assertNotIn("RTSP_URL", got)
                self.assertEqual(("rtsp://c/1", "u", "p $x\"", "RTSP Camera"),
                                 tuple(got[f"CAMERA_{number}_{n}"] for n in ("URL", "USER", "PASSWORD", "NAME")))
        self.installed([{"id": "cam1", "source": "env"}])
        self.assertEqual("rtsp://c/1", self.run_it(**form)["RTSP_URL"])
        self.installed([{"id": f"cam{n}"} for n in range(1, 9)])
        self.assertIsNone(self.run_it(ok=False, **form))

    def test_a_blank_page_is_not_healthy(self):
        self.run_it(ok=False, HEALTH=" ")
        self.assertIn("answers HTTP blank", self.log)


if __name__ == "__main__":
    unittest.main()
