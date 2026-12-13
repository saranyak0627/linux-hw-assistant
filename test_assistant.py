import unittest
from unittest.mock import patch

from agent import HardwareAssistantAgent
from tools import get_memory_info, get_motherboard_info, get_storage_info


class TestHardwareAssistant(unittest.TestCase):
    def test_blocks_unauthorized_tool_call(self) -> None:
        agent = HardwareAssistantAgent(use_mock=True, use_llm=False)
        res = agent.execute_tool_call("rm -rf /")
        self.assertIn("error", res)
        self.assertIn("Blocked unauthorized tool call", res["error"])

    def test_memory_upgrade_and_followup(self) -> None:
        agent = HardwareAssistantAgent(use_mock=True, use_llm=False)
        ram_reply = agent.ask("Can I add more RAM, and how much?")
        self.assertIn("16 GB", ram_reply)
        self.assertIn("1 of 2 slots", ram_reply)
        self.assertIn("64 GB", ram_reply)

        gpu_reply = agent.ask("And what about the GPU?")
        self.assertIn("AMD/ATI", gpu_reply)

    def test_motherboard_query(self) -> None:
        agent = HardwareAssistantAgent(use_mock=True, use_llm=False)
        mb_reply = agent.ask("What is my motherboard model?")
        self.assertIn("ASUSTeK COMPUTER INC.", mb_reply)
        self.assertIn("VivoBook_ASUSLaptop X515EA", mb_reply)

    def test_dmidecode_parser_with_mb_and_empty_slot(self) -> None:
        sample_dmi = """
Memory Device
\tSize: 8192 MB
Memory Device
\tSize: No Module Installed
Physical Memory Array
\tMaximum Capacity: 32 GB
"""
        with patch("tools._run_cmd", return_value={"ok": True, "error": None, "stdout": sample_dmi}):
            mem = get_memory_info(use_mock=False)
            self.assertEqual(mem["installed_gb"], 8.0)
            self.assertEqual(mem["slots_total"], 2)
            self.assertEqual(mem["slots_used"], 1)
            self.assertEqual(mem["slots_free"], 1)
            self.assertEqual(mem["max_capacity_gb"], 32.0)

    def test_motherboard_dmidecode_parser(self) -> None:
        sample_board = """
Base Board Information
\tManufacturer: Dell Inc.
\tProduct Name: 0XYZ12
\tVersion: A00
"""
        with patch("tools._run_cmd", return_value={"ok": True, "error": None, "stdout": sample_board}):
            mb = get_motherboard_info(use_mock=False)
            self.assertEqual(mb["manufacturer"], "Dell Inc.")
            self.assertEqual(mb["product_name"], "0XYZ12")
            self.assertEqual(mb["version"], "A00")

    def test_dmidecode_permission_denied_graceful_fallback(self) -> None:
        with patch("tools._run_cmd", return_value={"ok": False, "error": "Permission denied", "stdout": ""}), patch(
            "os.path.exists", return_value=False
        ):
            mem = get_memory_info(use_mock=False)
            self.assertTrue(mem["partial"])
            self.assertIsNone(mem["max_capacity_gb"])
            self.assertTrue(any("Permission denied" in n for n in mem["notes"]))

    def test_lsblk_json_normalization(self) -> None:
        sample_lsblk = '{"blockdevices":[{"name":"nvme0n1","size":"512G","type":"disk","tran":"nvme","model":"WD_BLACK","mountpoints":[null],"children":[{"mountpoints":["/"]}]}]}'
        with patch("tools._run_cmd", return_value={"ok": True, "error": None, "stdout": sample_lsblk}):
            stg = get_storage_info(use_mock=False)
            self.assertEqual(len(stg["devices"]), 1)
            self.assertEqual(stg["devices"][0]["transport"], "nvme")
            self.assertEqual(stg["devices"][0]["mountpoints"], ["/"])


if __name__ == "__main__":
    unittest.main()