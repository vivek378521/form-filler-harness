# Command-line agent example

This standalone example runs an OpenAI-compatible model in a tool loop. It can read and write files and run shell commands with your permissions. Use it only with a trusted model and a disposable working directory.

From the repository root, install dependencies with `python3 start.py --setup-only`. To run a one-shot prompt from a scratch directory on macOS or Linux, use

```sh
project="$PWD"
cd "$(mktemp -d)"
"$project/.venv/bin/python" "$project/examples/agent/agent.py" "List files here" \
  --base-url http://localhost:11434/v1 --model qwen2.5-coder:7b
```

Omit the prompt for an interactive session. Use `--help` to see model, key, step limit and logging options.
