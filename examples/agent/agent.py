import argparse
import json
import os
import sys
from typing import Any

from openai import OpenAI

from tools import TOOL_DEFINITIONS, execute_tool


DEFAULT_SYSTEM = """You are a helpful coding agent running in a local harness.
You can use tools to inspect files, edit files, and run shell commands.
Be concise and take actions when needed."""


def _msg_to_dict(msg: Any) -> dict:
    # Normalize OpenAI SDK message objects into plain dicts for the messages list.
    d: dict[str, Any] = {"role": msg.role}
    if getattr(msg, "content", None) is not None:
        d["content"] = msg.content
    tool_calls = getattr(msg, "tool_calls", None)
    if tool_calls:
        d["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments,
                },
            }
            for tc in tool_calls
        ]
    return d


def run_agent(
    *,
    client: OpenAI,
    model: str,
    messages: list[dict],
    max_steps: int = 20,
    verbose: bool = False,
) -> str:
    for step in range(max_steps):
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=TOOL_DEFINITIONS,
            tool_choice="auto",
        )
        msg = resp.choices[0].message
        messages.append(_msg_to_dict(msg))

        tool_calls = msg.tool_calls or []
        if not tool_calls:
            return msg.content or ""

        for tc in tool_calls:
            name = tc.function.name
            raw_args = tc.function.arguments or "{}"
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                args = {}
                tool_result = f"Error: invalid JSON arguments: {raw_args}"
            else:
                if verbose:
                    print(f"[tool] {name} {args}", file=sys.stderr)
                tool_result = execute_tool(name, args)
                if verbose:
                    preview = (
                        tool_result
                        if len(tool_result) < 500
                        else tool_result[:500] + "...(truncated)"
                    )
                    print(f"[tool result] {preview}", file=sys.stderr)

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": name,
                    "content": tool_result,
                }
            )

    return f"[stopped after {max_steps} steps without a final response]"


def main() -> None:
    parser = argparse.ArgumentParser(description="Simple local-model agent loop harness")
    parser.add_argument(
        "prompt", nargs="?", help="User prompt. If omitted, starts interactive mode."
    )
    parser.add_argument(
        "--model", default=os.environ.get("MODEL", "qwen2.5-coder:7b"), help="Model name"
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("OPENAI_BASE_URL", "http://localhost:11434/v1"),
        help="OpenAI-compatible base URL (e.g. http://localhost:11434/v1 for Ollama)",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("OPENAI_API_KEY", "ollama"),
        help="API key (ignored by many local servers)",
    )
    parser.add_argument("--system", default=DEFAULT_SYSTEM, help="System prompt")
    parser.add_argument("--max-steps", type=int, default=20, help="Max tool/LLM steps")
    parser.add_argument("-v", "--verbose", action="store_true", help="Print tool calls to stderr")
    args = parser.parse_args()

    client = OpenAI(base_url=args.base_url, api_key=args.api_key)
    messages: list[dict] = [{"role": "system", "content": args.system}]

    if args.prompt:
        messages.append({"role": "user", "content": args.prompt})
        answer = run_agent(
            client=client,
            model=args.model,
            messages=messages,
            max_steps=args.max_steps,
            verbose=args.verbose,
        )
        print(answer)
        return

    # Interactive REPL
    print(f"Simple harness. model={args.model} base_url={args.base_url} (Ctrl-D to exit)")
    while True:
        try:
            user = input("> ").strip()
        except EOFError:
            print()
            break
        if not user:
            continue
        if user in {"/exit", "/quit"}:
            break
        if user == "/reset":
            messages = [{"role": "system", "content": args.system}]
            print("(reset)")
            continue
        messages.append({"role": "user", "content": user})
        answer = run_agent(
            client=client,
            model=args.model,
            messages=messages,
            max_steps=args.max_steps,
            verbose=args.verbose,
        )
        print(answer)


if __name__ == "__main__":
    main()
