from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from tools import (
    get_cpu_info,
    get_gpu_info,
    get_memory_info,
    get_motherboard_info,
    get_storage_info,
)

TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_memory_info",
            "description": "Get installed RAM, used/free memory slots, and maximum supported board capacity.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_motherboard_info",
            "description": "Get motherboard manufacturer, product name, and hardware version.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_storage_info",
            "description": "Get attached storage disks, size, model, mountpoints, and transport type (e.g., nvme, sata).",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_cpu_info",
            "description": "Get processor model name, CPU architecture, and logical core count.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_gpu_info",
            "description": "Get detected GPU and display controllers.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
]

SYSTEM_PROMPT = (
    "You are a local Linux Hardware Q&A Assistant. "
    "Answer user questions about the host machine's hardware strictly using the JSON output returned by the allowed inspection tools. "
    "Never guess or invent hardware specifications. "
    "If a field is null, partial, or unavailable due to missing root permissions or missing utilities, explicitly say 'I don't know' or state that the detail is unavailable from system data. "
    "Keep answers concise, accurate, and in plain language."
)


class HardwareAssistantAgent:
    def __init__(
        self,
        use_mock: bool = False,
        ollama_url: str = "http://localhost:11434/api/chat",
        model: str = "qwen2.5:7b",
        use_llm: bool = True,
    ) -> None:
        self.use_mock = use_mock
        self.ollama_url = ollama_url
        self.model = model
        self.use_llm = use_llm
        self.cache: Dict[str, Dict[str, Any]] = {}
        self.history: List[Dict[str, Any]] = []
        self.last_topic: Optional[str] = None

        self._tool_registry: Dict[str, Callable[[], Dict[str, Any]]] = {
            "get_memory_info": lambda: self._fetch_cached("memory", get_memory_info),
            "get_motherboard_info": lambda: self._fetch_cached("motherboard", get_motherboard_info),
            "get_storage_info": lambda: self._fetch_cached("storage", get_storage_info),
            "get_cpu_info": lambda: self._fetch_cached("cpu", get_cpu_info),
            "get_gpu_info": lambda: self._fetch_cached("gpu", get_gpu_info),
        }

    def _fetch_cached(self, key: str, fn: Callable[..., Dict[str, Any]]) -> Dict[str, Any]:
        if key not in self.cache:
            self.cache[key] = fn(use_mock=self.use_mock)
        self.last_topic = key
        return self.cache[key]

    def execute_tool_call(self, tool_name: str) -> Dict[str, Any]:
        if tool_name not in self._tool_registry:
            return {"error": f"Blocked unauthorized tool call: '{tool_name}'"}
        return self._tool_registry[tool_name]()

    def _call_ollama(self, messages: List[Dict[str, Any]], include_tools: bool = True) -> Optional[Dict[str, Any]]:
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if include_tools:
            payload["tools"] = TOOL_SCHEMAS

        req = urllib.request.Request(
            self.ollama_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            return None

    def _ask_via_ollama(self, question: str) -> Optional[str]:
        if not self.use_llm:
            return None

        messages: List[Dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages.extend(self.history[-6:])
        messages.append({"role": "user", "content": question})

        first_resp = self._call_ollama(messages, include_tools=True)
        if not first_resp or "message" not in first_resp:
            return None

        assistant_msg = first_resp["message"]
        tool_calls = assistant_msg.get("tool_calls") or []

        if not tool_calls:
            content = (assistant_msg.get("content") or "").strip()
            return content or None

        messages.append(assistant_msg)
        for tc in tool_calls:
            fn_info = tc.get("function") or {}
            tool_name = fn_info.get("name", "")
            tool_result = self.execute_tool_call(tool_name)
            messages.append(
                {
                    "role": "tool",
                    "name": tool_name,
                    "content": json.dumps(tool_result),
                }
            )

        second_resp = self._call_ollama(messages, include_tools=False)
        if not second_resp or "message" not in second_resp:
            return None

        final_text = (second_resp["message"].get("content") or "").strip()
        return final_text or None

    def _select_topics_fallback(self, question: str) -> List[str]:
        q = question.lower().strip()
        topics: List[str] = []

        if any(k in q for k in ("ram", "memory", "slot", "upgrade", "dimm")):
            topics.append("memory")
        if any(k in q for k in ("motherboard", "board", "baseboard")):
            topics.append("motherboard")
        if any(k in q for k in ("ssd", "nvme", "hdd", "storage", "disk", "drive", "partition")):
            topics.append("storage")
        if any(k in q for k in ("gpu", "graphics", "vga", "display card", "nvidia", "amd gpu", "radeon")):
            topics.append("gpu")
        if any(k in q for k in ("cpu", "processor", "core", "thread", "architecture")):
            topics.append("cpu")

        if not topics and any(p in q for p in ("what about", "how about", "and that", "more details")):
            if "gpu" in q:
                topics.append("gpu")
            elif "memory" in q or "ram" in q:
                topics.append("memory")
            elif "motherboard" in q or "board" in q:
                topics.append("motherboard")
            elif "storage" in q or "ssd" in q:
                topics.append("storage")
            elif "cpu" in q:
                topics.append("cpu")
            elif self.last_topic:
                topics.append(self.last_topic)

        if not topics and self.last_topic and len(q.split()) <= 5:
            topics.append(self.last_topic)

        return topics

    def _format_memory(self, mem: Dict[str, Any]) -> str:
        installed = mem.get("installed_gb")
        used = mem.get("slots_used")
        total = mem.get("slots_total")
        free = mem.get("slots_free")
        max_cap = mem.get("max_capacity_gb")

        if installed is None and max_cap is None:
            notes = "; ".join(mem.get("notes") or [])
            return f"I don't have enough verified memory data to answer that. ({notes or 'Source unavailable.'})"

        lines: List[str] = []
        if installed is not None and used is not None and total is not None:
            lines.append(f"You have {installed} GB installed across {used} of {total} slots.")
        elif installed is not None:
            lines.append(f"You have {installed} GB of RAM installed (slot details unavailable).")

        if max_cap is not None and installed is not None:
            remaining_gb = round(max_cap - installed, 1)
            if free is not None and free > 0:
                lines.append(
                    f"The board supports up to {max_cap} GB, with {free} free slot(s) and up to {remaining_gb} GB of additional capacity."
                )
            elif free == 0:
                lines.append(f"The board supports up to {max_cap} GB, and all {total} slots are currently in use.")
            else:
                lines.append(f"The board supports up to {max_cap} GB (up to {remaining_gb} GB remaining capacity).")
        elif max_cap is not None:
            lines.append(f"The board supports up to {max_cap} GB.")
        else:
            lines.append("I cannot determine the maximum supported RAM capacity or free slots without privileged memory data.")

        if mem.get("notes"):
            lines.append("Note: " + " ".join(mem["notes"]))
        return " ".join(lines)

    def _format_motherboard(self, mb: Dict[str, Any]) -> str:
        mfr = mb.get("manufacturer")
        prod = mb.get("product_name")
        ver = mb.get("version")
        if not mfr and not prod and not ver:
            notes = "; ".join(mb.get("notes") or [])
            return f"I don't have verified motherboard details from system data. ({notes or 'Source unavailable.'})"

        summary = f"Motherboard: {mfr or 'Unknown manufacturer'} {prod or 'unknown model'}".strip()
        if ver:
            summary += f" (version {ver})."
        else:
            summary += "."
        if mb.get("notes"):
            summary += " Note: " + " ".join(mb["notes"])
        return summary

    def _format_storage(self, stg: Dict[str, Any]) -> str:
        devices = stg.get("devices") or []
        if not devices:
            notes = "; ".join(stg.get("notes") or [])
            return f"I could not retrieve storage device information. ({notes or 'No devices found.'})"

        parts: List[str] = []
        for d in devices:
            name = d.get("name") or "disk"
            size = d.get("size") or "unknown size"
            transport = (d.get("transport") or "unknown").upper()
            model = d.get("model") or "unknown model"
            is_nvme = "NVMe" if d.get("transport") == "nvme" else f"not NVMe ({transport})"
            parts.append(f"- {name} ({model}, {size}): {is_nvme}.")
        return "Storage devices found:\n" + "\n".join(parts)

    def _format_cpu(self, cpu: Dict[str, Any]) -> str:
        model = cpu.get("model_name")
        arch = cpu.get("architecture")
        cpus = cpu.get("cpus")
        if not model and not arch and not cpus:
            return "I don't have verified CPU details from the system right now."
        return f"CPU: {model or 'Unknown model'}, architecture {arch or 'unknown'}, {cpus or 'unknown'} logical CPUs."

    def _format_gpu(self, gpu: Dict[str, Any]) -> str:
        devices = gpu.get("devices") or []
        if not devices:
            notes = "; ".join(gpu.get("notes") or [])
            return f"No GPU/display controller data was found. ({notes or 'lspci unavailable or empty.'})"
        items = [f"- [{d.get('bus_id')}] {d.get('description')}" for d in devices]
        return "Detected GPU / display controllers:\n" + "\n".join(items)

    def ask(self, question: str) -> str:
        llm_reply = self._ask_via_ollama(question)
        if llm_reply:
            self.history.append({"role": "user", "content": question})
            self.history.append({"role": "assistant", "content": llm_reply})
            return llm_reply

        topics = self._select_topics_fallback(question)
        if not topics:
            reply = (
                "I can check your RAM/upgrade headroom, motherboard details, SSD/NVMe storage, CPU, or GPU. "
                "Try asking: 'Can I add more RAM, and how much?' or 'Is my SSD NVMe?'"
            )
            self.history.append({"role": "user", "content": question})
            self.history.append({"role": "assistant", "content": reply})
            return reply

        tool_map = {
            "memory": "get_memory_info",
            "motherboard": "get_motherboard_info",
            "storage": "get_storage_info",
            "cpu": "get_cpu_info",
            "gpu": "get_gpu_info",
        }
        formatters = {
            "memory": self._format_memory,
            "motherboard": self._format_motherboard,
            "storage": self._format_storage,
            "cpu": self._format_cpu,
            "gpu": self._format_gpu,
        }

        sections = [formatters[t](self.execute_tool_call(tool_map[t])) for t in topics]
        reply = "\n\n".join(sections)
        self.history.append({"role": "user", "content": question})
        self.history.append({"role": "assistant", "content": reply})
        return reply