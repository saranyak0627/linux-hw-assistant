from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional

ALLOWED_COMMANDS: Dict[str, List[str]] = {
    "get_memory_dmidecode": ["dmidecode", "-t", "memory"],
    "get_motherboard_dmidecode": ["dmidecode", "-t", "baseboard"],
    "get_storage_lsblk": ["lsblk", "-J", "-o", "NAME,SIZE,TYPE,TRAN,MOUNTPOINT,MODEL"],
    "get_cpu_lscpu": ["lscpu"],
    "get_gpu_lspci": ["lspci"],
}

MOCK_FIXTURES: Dict[str, Dict[str, Any]] = {
    "memory": {
        "installed_gb": 16,
        "slots_total": 2,
        "slots_used": 1,
        "slots_free": 1,
        "max_capacity_gb": 64,
        "source": "mock_dmidecode",
        "partial": False,
        "notes": [],
    },
    "motherboard": {
        "manufacturer": "ASUSTeK COMPUTER INC.",
        "product_name": "VivoBook_ASUSLaptop X515EA",
        "version": "1.0",
        "source": "mock_dmidecode",
        "partial": False,
        "notes": [],
    },
    "storage": {
        "devices": [
            {
                "name": "nvme0n1",
                "size": "512G",
                "type": "disk",
                "transport": "nvme",
                "model": "Samsung SSD 980 500GB",
                "mountpoints": ["/", "/boot/efi"],
            }
        ],
        "source": "mock_lsblk",
        "partial": False,
        "notes": [],
    },
    "cpu": {
        "model_name": "AMD Ryzen 7 5800U",
        "architecture": "x86_64",
        "cpus": 16,
        "source": "mock_lscpu",
        "partial": False,
        "notes": [],
    },
    "gpu": {
        "devices": [
            {
                "bus_id": "04:00.0",
                "description": "VGA compatible controller: Advanced Micro Devices, Inc. [AMD/ATI] Barcelo",
            }
        ],
        "source": "mock_lspci",
        "partial": False,
        "notes": [],
    },
}


def _run_cmd(cmd: List[str], timeout: int = 5) -> Dict[str, Any]:
    binary = cmd[0]
    if shutil.which(binary) is None:
        return {"ok": False, "error": f"Command '{binary}' not found on system.", "stdout": ""}
    try:
        proc = subprocess.run(
            cmd,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"Command '{binary}' timed out after {timeout}s.", "stdout": ""}
    except Exception as exc:
        return {"ok": False, "error": f"Execution error: {exc}", "stdout": ""}

    if proc.returncode != 0:
        err_text = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
        return {"ok": False, "error": err_text, "stdout": proc.stdout or ""}

    return {"ok": True, "error": None, "stdout": proc.stdout or ""}


def _read_proc_meminfo_fallback(notes: List[str]) -> Dict[str, Any]:
    meminfo_path = "/proc/meminfo"
    if not os.path.exists(meminfo_path):
        notes.append("Neither dmidecode nor /proc/meminfo is available on this OS.")
        return {
            "installed_gb": None,
            "slots_total": None,
            "slots_used": None,
            "slots_free": None,
            "max_capacity_gb": None,
            "source": "unavailable",
            "partial": True,
            "notes": notes,
        }

    mem_total_kb: Optional[int] = None
    with open(meminfo_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    mem_total_kb = int(parts[1])
                break

    installed_gb = round(mem_total_kb / (1024 * 1024), 1) if mem_total_kb else None
    notes.append("Slot count and max board capacity require dmidecode (often root); fallback used /proc/meminfo.")
    return {
        "installed_gb": installed_gb,
        "slots_total": None,
        "slots_used": None,
        "slots_free": None,
        "max_capacity_gb": None,
        "source": "/proc/meminfo",
        "partial": True,
        "notes": notes,
    }


def _parse_size_to_gb(raw: str) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(GB|MB|TB)", raw, re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).upper()
    if unit == "TB":
        return round(val * 1024, 1)
    if unit == "MB":
        return round(val / 1024, 2)
    return round(val, 1)


def get_memory_info(use_mock: bool = False) -> Dict[str, Any]:
    if use_mock:
        return dict(MOCK_FIXTURES["memory"])

    notes: List[str] = []
    res = _run_cmd(ALLOWED_COMMANDS["get_memory_dmidecode"])
    if res["ok"] and res["stdout"].strip():
        stdout = res["stdout"]
        max_match = re.search(r"Maximum Capacity:\s*(.+)", stdout)
        max_gb = _parse_size_to_gb(max_match.group(1)) if max_match else None

        devices = re.split(r"\n\s*Memory Device\s*\n", stdout)[1:]
        total_slots = len(devices)
        installed_mb = 0
        used_slots = 0
        for dev in devices:
            size_match = re.search(r"^\s*Size:\s*(.+)$", dev, re.MULTILINE)
            if size_match:
                size_str = size_match.group(1).strip()
                if "No Module Installed" not in size_str:
                    m_val = re.search(r"(\d+)\s*MB", size_str)
                    g_val = re.search(r"(\d+(?:\.\d+)?)\s*GB", size_str)
                    if m_val:
                        installed_mb += int(m_val.group(1))
                        used_slots += 1
                    elif g_val:
                        installed_mb += int(float(g_val.group(1)) * 1024)
                        used_slots += 1

        free_slots = (total_slots - used_slots) if total_slots > 0 else None
        installed_gb = round(installed_mb / 1024, 1) if used_slots > 0 else None
        return {
            "installed_gb": installed_gb,
            "slots_total": total_slots or None,
            "slots_used": used_slots if total_slots > 0 else None,
            "slots_free": free_slots,
            "max_capacity_gb": max_gb,
            "source": "dmidecode",
            "partial": False,
            "notes": notes,
        }

    if res["error"]:
        notes.append(f"dmidecode unavailable/restricted: {res['error']}")
    return _read_proc_meminfo_fallback(notes)


def _read_sys_dmi_board_fallback(notes: List[str]) -> Dict[str, Any]:
    sys_map = {
        "manufacturer": "/sys/class/dmi/id/board_vendor",
        "product_name": "/sys/class/dmi/id/board_name",
        "version": "/sys/class/dmi/id/board_version",
    }
    data: Dict[str, Optional[str]] = {}
    any_found = False

    for field, path in sys_map.items():
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    val = f.read().strip()
                if val:
                    data[field] = val
                    any_found = True
                else:
                    data[field] = None
            except OSError:
                data[field] = None
        else:
            data[field] = None

    if not any_found:
        notes.append("Motherboard details unavailable via dmidecode and /sys/class/dmi/id.")
        return {
            "manufacturer": None,
            "product_name": None,
            "version": None,
            "source": "unavailable",
            "partial": True,
            "notes": notes,
        }

    notes.append("Used unprivileged /sys/class/dmi/id fallback for motherboard info.")
    return {
        "manufacturer": data["manufacturer"],
        "product_name": data["product_name"],
        "version": data["version"],
        "source": "/sys/class/dmi/id",
        "partial": True,
        "notes": notes,
    }


def get_motherboard_info(use_mock: bool = False) -> Dict[str, Any]:
    if use_mock:
        return dict(MOCK_FIXTURES["motherboard"])

    notes: List[str] = []
    res = _run_cmd(ALLOWED_COMMANDS["get_motherboard_dmidecode"])
    if res["ok"] and res["stdout"].strip():
        stdout = res["stdout"]
        mfr_match = re.search(r"^\s*Manufacturer:\s*(.+)$", stdout, re.MULTILINE)
        prod_match = re.search(r"^\s*Product Name:\s*(.+)$", stdout, re.MULTILINE)
        ver_match = re.search(r"^\s*Version:\s*(.+)$", stdout, re.MULTILINE)
        return {
            "manufacturer": mfr_match.group(1).strip() if mfr_match else None,
            "product_name": prod_match.group(1).strip() if prod_match else None,
            "version": ver_match.group(1).strip() if ver_match else None,
            "source": "dmidecode",
            "partial": False,
            "notes": notes,
        }

    if res["error"]:
        notes.append(f"dmidecode baseboard unavailable/restricted: {res['error']}")
    return _read_sys_dmi_board_fallback(notes)


def get_storage_info(use_mock: bool = False) -> Dict[str, Any]:
    if use_mock:
        return dict(MOCK_FIXTURES["storage"])

    res = _run_cmd(ALLOWED_COMMANDS["get_storage_lsblk"])
    if not res["ok"]:
        return {"devices": [], "source": "lsblk", "partial": True, "notes": [res["error"] or "lsblk failed"]}

    try:
        parsed = json.loads(res["stdout"])
    except json.JSONDecodeError as exc:
        return {"devices": [], "source": "lsblk", "partial": True, "notes": [f"JSON parse error: {exc}"]}

    devices: List[Dict[str, Any]] = []
    for blk in parsed.get("blockdevices", []):
        if blk.get("type") == "disk":
            mounts = [m for m in (blk.get("mountpoints") or []) if m]
            for child in blk.get("children") or []:
                mounts.extend([m for m in (child.get("mountpoints") or []) if m])
            devices.append(
                {
                    "name": blk.get("name"),
                    "size": blk.get("size"),
                    "type": blk.get("type"),
                    "transport": (blk.get("tran") or "unknown").lower(),
                    "model": (blk.get("model") or "").strip() or None,
                    "mountpoints": sorted(set(mounts)),
                }
            )

    return {"devices": devices, "source": "lsblk", "partial": False, "notes": []}


def get_cpu_info(use_mock: bool = False) -> Dict[str, Any]:
    if use_mock:
        return dict(MOCK_FIXTURES["cpu"])

    res = _run_cmd(ALLOWED_COMMANDS["get_cpu_lscpu"])
    if res["ok"]:
        kv: Dict[str, str] = {}
        for line in res["stdout"].splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                kv[k.strip()] = v.strip()
        cpus_raw = kv.get("CPU(s)")
        return {
            "model_name": kv.get("Model name"),
            "architecture": kv.get("Architecture"),
            "cpus": int(cpus_raw) if cpus_raw and cpus_raw.isdigit() else cpus_raw,
            "source": "lscpu",
            "partial": False,
            "notes": [],
        }

    return {
        "model_name": None,
        "architecture": None,
        "cpus": None,
        "source": "lscpu",
        "partial": True,
        "notes": [res["error"] or "lscpu failed"],
    }


def get_gpu_info(use_mock: bool = False) -> Dict[str, Any]:
    if use_mock:
        return dict(MOCK_FIXTURES["gpu"])

    res = _run_cmd(ALLOWED_COMMANDS["get_gpu_lspci"])
    if not res["ok"]:
        return {"devices": [], "source": "lspci", "partial": True, "notes": [res["error"] or "lspci failed"]}

    gpus: List[Dict[str, str]] = []
    for line in res["stdout"].splitlines():
        if any(tag in line for tag in ("VGA compatible controller", "3D controller", "Display controller")):
            parts = line.split(" ", 1)
            bus_id = parts[0] if parts else ""
            desc = parts[1].strip() if len(parts) > 1 else line.strip()
            gpus.append({"bus_id": bus_id, "description": desc})

    return {"devices": gpus, "source": "lspci", "partial": False, "notes": []}