"""The VM's drift check and the locks on its inputs, without DAP."""
import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import jmespath
import yaml

ROOT = Path(__file__).resolve().parents[1]
INPUTS = yaml.safe_load((ROOT / "vm/inputs.yaml").read_text())["inputs"]
NODES = yaml.safe_load((ROOT / "vm/definitions.yaml").read_text())["node_templates"]


def canonical():
    namespace = {"__name__": "under_test"}
    modules = {"dell": types.SimpleNamespace(ctx=mock.MagicMock()), "requests": mock.MagicMock()}
    with mock.patch.dict(sys.modules, modules):
        path = ROOT / "vm/scripts/vm_check_drift.py"
        exec(compile(path.read_text(), str(path), "exec"), namespace)
    return namespace["canonical"]


class NetworkTests(unittest.TestCase):
    expression = NODES["vm"]["properties"]["vm_config"]["network_settings"]["jmespath"][0]

    def networks(self, second):
        return jmespath.search(self.expression, [
            {"name": "VNIC0", "enabled": True, "segment_name": "bridge0", "model_type": "VIRTIO", "port_fwd_rules": []},
            {"name": "VNIC1", "enabled": second, "segment_name": "nat", "model_type": "VIRTIO", "port_fwd_rules": None}])

    def test_second_nic(self):
        self.assertEqual(["VNIC0"], [n["name"] for n in self.networks(False)])
        self.assertEqual(["VNIC0", "VNIC1"], [n["name"] for n in self.networks(True)])

    def test_a_vm_of_1_0_0_1_does_not_drift(self):
        # 1.0.0.1 sent no NIC model, and null when no USB port was picked.
        limits = {"cpu": 4, "memory": "8GB", "storage": "50GB", "controller": "VIRTIO"}
        old = {"name": "v", "resource_constraints": limits, "ports": {"usb": None, "serial_port": []},
               "network_settings": [{"name": "VNIC0", "segment_name": "bridge0", "port_fwd_rules": []}]}
        new = {"name": "v", "resource_constraints": limits, "ports": {"usb": [], "serial_port": []},
               "network_settings": self.networks(False)}
        check = canonical()
        self.assertEqual(check(json.loads(json.dumps(old))), check(new))
        new["ports"]["usb"] = ["USB-3"]
        self.assertNotEqual(check(old), check(new))


class UpdateTests(unittest.TestCase):
    def test_usb_ports_survive_an_update_that_does_not_send_them(self):
        # DAP empties an updatable input with only_with when its switch is on by default and the update doesn't send it.
        self.assertEqual([], [n for n, i in INPUTS.items() if i.get("allow_update", True) and "only_with" in i])
        expression = NODES["vm"]["properties"]["vm_config"]["ports"]["usb"]["jmespath"][0]
        for on, usb, wanted in ((True, ["USB-3"], ["USB-3"]), (False, ["USB-3"], []), (True, None, [])):
            with self.subTest(passthrough=on, usb=usb):
                self.assertEqual(wanted, jmespath.search(expression, [on, usb]))

    def test_only_these_vm_inputs_can_change(self):
        self.assertEqual({"vcpus", "memory_size", "os_disk_size", "use_passthrough", "usb"},
                         {name for name, spec in INPUTS.items() if spec.get("allow_update", True)})

    def test_install_only_nodes_never_drift(self):
        for name in ("ssh_keys", "binary_image", "prepare_config", "cloudinit"):
            with self.subTest(node=name):
                operation = NODES[name]["interfaces"]["dell.interfaces.lifecycle"]["check_drift"]
                self.assertEqual("vm/scripts/no_drift.py", operation["implementation"])


if __name__ == "__main__":
    unittest.main()
