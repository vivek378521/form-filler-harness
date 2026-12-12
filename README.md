# Form Filler Harness

Prepare a job application from a saved résumé, inspect the proposed answers, and review the filled form in Chromium. Playwright handles the browser. An optional OpenAI-compatible model can help with questions the profile alone cannot answer.

[![Form Filler Harness demo. Nine fields filled, one left for you.](demo/Form-Filler-Cover.png)](demo/Form-Filler-Demo.mp4)

[Watch the 46-second demo](demo/Form-Filler-Demo.mp4) · Animated replay of a sample run with Ollama and Qwen3.

## Quick start

Install Python 3.11 or newer. From the project directory, run

```sh
python3 start.py
```

On Windows, use `py start.py`. The first launch creates `.venv`, installs dependencies and downloads Chromium. Open [the workspace](http://127.0.0.1:8001) in your browser. Use `--port 8002` if the default port is busy. Press Ctrl+C in the terminal to stop.

**Try it without a model or API key.** Click **Try sample**, leave the consent question blank, then click **Fill Form (for review)**. Check the nine filled fields in the new window. The sample uses the included Jane Doe files and a local HTML form. It ignores your saved profile and disables auto-submit.

## Prepare an application

1. Upload a résumé and optional cover letter. PDF, DOCX, Markdown and plain text are supported. Click **Save profile** to reuse the files.
2. Paste a form URL. For structured contact details, open **Model settings and local folder** and enter a dedicated folder such as `./my_profile`. Use [details.json](sample_profile/details.json) as a template. Keep unrelated files out of this folder.
3. Click **Inspect & Generate Plan**. Check **Plan details**, answer any open questions, or leave them blank to complete in the browser.
4. Click **Fill Form (for review)**. Chromium stays open for up to five minutes. Check every field and attachment before submitting. Auto-submit is off by default.

The workspace saves text and dropdown answers entered for missing fields when you run the plan. Edit or forget them under **Your profile → Remembered answers**. The harness leaves checkbox choices to you.

## Optional model

Profile-only mode matches contact details, documents and common fields. To use a model, open **Model settings and local folder**, provide an OpenAI-compatible endpoint and model name, then enable the checkbox. Additional context such as availability or work preferences is used by the model.

For Ollama, start Ollama and run `ollama pull gemma3:4b` to use the defaults. To change the defaults, copy [.env.example](.env.example) to `.env` and restart the app. Existing environment variables take priority.

**Privacy.** A model request can include the full profile, document text, saved answers, context and form questions. Use an endpoint you trust. Visiting a real form may expose typed data or uploaded files to that site before submission. This is a single-user local app. Keep it on loopback.

## Run files

Each inspection saves the detected fields, fill plan, a profile snapshot and a generated Playwright script in `runs/<run-id>/`. The browser run adds a screenshot and result log. Bookmark the workspace URL to revisit a plan.

These files and `runs/profile.sqlite3` contain personal data in plain text or unencrypted storage. They are ignored by Git. Deleting an answer from the workspace does not erase older snapshots. To reset all local data, stop the app and move `runs/` to a private backup location.

## Troubleshooting and development

- Run `python3 start.py --setup-only` to reinstall dependencies and Chromium without starting the server.
- If a form requires login, embeds fields inside an iframe or uses custom controls, some answers may need manual entry. The harness starts a fresh browser session.
- Run `.venv/bin/python -m unittest discover -v` for local tests and `.venv/bin/python -m tests.browser_smoke` for a headless Chromium check against the sample form. On Windows replace `.venv/bin/python` with `.venv\Scripts\python.exe`.

The original [command-line agent example](examples/agent/) is separate from the form filler.
