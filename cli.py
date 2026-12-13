from __future__ import annotations

import argparse

from agent import HardwareAssistantAgent


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Linux Hardware Q&A Assistant")
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use sample Linux hardware fixtures (useful on Windows or without Linux tools).",
    )
    args = parser.parse_args()

    agent = HardwareAssistantAgent(use_mock=args.mock)
    mode_label = "MOCK" if args.mock else "LIVE"
    print(f"Linux Hardware Assistant [{mode_label}] ready. Type 'exit' or 'quit' to stop.\n")

    while True:
        try:
            user_input = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye.")
            break

        response = agent.ask(user_input)
        print(f"\nAssistant> {response}\n")


if __name__ == "__main__":
    main()