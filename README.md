# Local Linux Hardware Q&A Assistant

A local conversational assistant for inspecting a Linux laptop's hardware (`RAM`, `SSD`/`NVMe` storage, `CPU`, and `GPU`) using allow-listed system tools and normalized structured data rather than guessing.

## Project Structure

- `tools.py`: Allow-listed system inspection commands, `subprocess.run(..., shell=False)` execution wrapper, `/proc/meminfo` fallback, and output normalizers.
- `agent.py`: Tool registry, session cache, conversation history, follow-up topic resolution, grounded response formatting, and optional local Ollama tool-calling.
- `cli.py`: Interactive terminal chat interface with `--mock` mode for cross-platform testing.
- `test_assistant.py`: Unit tests covering tool allow-listing, parsers, fallbacks, and follow-up context.

## Running on Windows (Development & Mock Mode)

```powershell
cd C:\Users\saran\linux_hw_assistant
python cli.py --mock
python -m unittest -v test_assistant.py

## Running on Linux
```Bash
cd linux_hw_assistant
python3 cli.py