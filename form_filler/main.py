import json
import re
import shutil
import threading
from queue import Queue
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Form, Request, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import memory
from .inspector import inspect_form
from .planner import make_plan
from .profile import load_profile, profile_summary
from .runner import run_plan
from .scriptgen import generate_playwright_script
from .config import get_default_api_key, get_default_base_url, get_default_model

BASE = Path(__file__).resolve().parent.parent
RUNS = BASE / "runs"
RUNS.mkdir(exist_ok=True)

app = FastAPI(title="Form Filler Harness")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])


@app.middleware("http")
async def local_requests(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"error": "Use the local workspace to make changes."}, status_code=403)
    return await call_next(request)


templates = Jinja2Templates(directory=str(BASE / "templates"))


def _run_dir(run_id: str) -> Path:
    if (
        not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]{6}", run_id)
        or not (RUNS / run_id / "meta.json").is_file()
    ):
        raise HTTPException(404, "Run not found")
    return RUNS / run_id


@app.get("/api/planner-version")
def planner_version():
    return {"version": 4}


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "default_model": get_default_model(),
            "default_base_url": get_default_base_url(),
            "has_api_key": bool(get_default_api_key() and get_default_api_key() != "ollama"),
        },
    )


@app.get("/api/profile")
def get_profile():
    with memory.connect(RUNS) as db:
        return memory.summary(db)


@app.post("/api/profile/answers")
def edit_memory(changes: dict[str, str] = Body(...)):
    with memory.connect(RUNS) as db:
        for question, answer in changes.items():
            if answer.strip():
                db.execute(
                    "UPDATE answers SET value=? WHERE question=?", (answer.strip(), question)
                )
            else:
                db.execute("DELETE FROM answers WHERE question=?", (question,))
        return memory.summary(db)


@app.post("/api/profile")
def save_profile(
    context: str = Form(""),
    resume_file: UploadFile | None = File(None),
    cover_letter_file: UploadFile | None = File(None),
):
    try:
        with memory.connect(RUNS) as db:
            memory.update(db, resume_file, cover_letter_file, context)
            return memory.summary(db)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/inspect")
def api_inspect(
    url: str = Form(""),
    sample: bool = Form(False),
    profile_folder: str = Form(""),
    model: str = Form(""),
    base_url: str = Form(""),
    api_key: str = Form(""),
    additional_context: str = Form(""),
    use_saved_context: bool = Form(True),
    use_llm: bool = Form(False),
    resume_file: UploadFile | None = File(None),
    cover_letter_file: UploadFile | None = File(None),
):
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    rd = RUNS / run_id
    try:
        rd.mkdir()
        folder = rd / "profile"
        if sample:
            url = (BASE / "sample_form" / "apply.html").as_uri()
            use_llm = False
            additional_context = ""
            saved = {"answers": {}, "context": ""}
            folder.mkdir()
            for name in ("details.json", "resume.txt", "cover_letter.txt"):
                shutil.copyfile(BASE / "sample_profile" / name, folder / name)
        else:
            url = url.strip()
            if not url.startswith(("http://", "https://", "file:///")):
                raise ValueError("Enter a full form URL including https:// or a local file URL.")
            folder.mkdir()
            with memory.connect(RUNS) as db:
                memory.update(db, resume_file, cover_letter_file, None)
                saved = memory.summary(db)
                memory.snapshot(db, folder, profile_folder)
        profile_folder_used = str(folder)
        profile = load_profile(profile_folder_used)
        profile["previous_answers"] = saved["answers"]
        if use_saved_context and not additional_context:
            additional_context = saved["context"]
        schema = inspect_form(url, headless=True)
        resolved_model = (model or get_default_model()).strip() if use_llm else ""
        resolved_base = (base_url or get_default_base_url()).strip() if use_llm else ""
        resolved_key = api_key.strip()
        if use_llm and not resolved_key:
            if (
                resolved_base.rstrip("/") != get_default_base_url().strip().rstrip("/")
                and get_default_api_key() != "ollama"
            ):
                raise ValueError("Enter a separate key for this endpoint.")
            resolved_key = get_default_api_key()
        plan = make_plan(
            form_schema=schema,
            profile=profile,
            model=resolved_model,
            base_url=resolved_base,
            api_key=resolved_key,
            additional_context=additional_context,
            use_llm=use_llm,
        )
        (rd / "profile.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2))
        (rd / "form_schema.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2))
        (rd / "fill_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2))
        (rd / "meta.json").write_text(
            json.dumps(
                {
                    "url": url,
                    "profile_folder": profile_folder_used,
                    "model": resolved_model,
                    "base_url": resolved_base,
                    "run_id": run_id,
                    "use_llm": use_llm,
                    "sample": sample,
                },
                indent=2,
            )
        )
        script_path = str(rd / "fill_form.py")
        generate_playwright_script(
            url=url, plan=plan, profile_folder=profile["folder"], out_path=script_path
        )
        return {
            "sample": sample,
            "run_id": run_id,
            "url": url,
            "title": schema.get("title"),
            "field_count": len(schema.get("fields", [])),
            "action_count": len(plan.get("actions", [])),
            "unresolved": plan.get("unresolved", []),
            "notes": plan.get("notes", []),
            "planner": plan.get("planner"),
            "planner_error": plan.get("planner_error"),
            "plan": plan,
            "profile_summary": profile_summary(profile, max_chars=3000),
            "fields": schema.get("fields", []),
            "script_path": script_path,
        }
    except Exception as e:
        return JSONResponse({"error": str(e), "run_id": run_id}, status_code=400)


answer_lock = threading.Lock()


@app.post("/api/runs/{run_id}/answers")
def save_answers(run_id: str, answers: dict[str, str] = Body(...)):
    rd = _run_dir(run_id)
    meta = json.loads((rd / "meta.json").read_text())
    try:
        with answer_lock, memory.connect(RUNS) as db:
            path = rd / "fill_plan.json"
            plan = json.loads(path.read_text())
            schema = json.loads((rd / "form_schema.json").read_text())
            fields = {f["selector"]: f for f in schema["fields"]}
            drafts = {d["selector"]: d["draft"] for d in plan.get("drafts", [])}
            pending = {u["selector"] for u in plan["unresolved"]} | drafts.keys()
            profile = json.loads((rd / "profile.json").read_text())
            for selector, value in answers.items():
                value = value.strip()
                if not value or selector not in pending:
                    continue
                field = fields[selector]
                action = memory.answer_action(field, value)
                if action["action"] == "upload" and not profile.get(
                    "resume_file" if value == "RESUME" else "cover_letter_file"
                ):
                    raise ValueError(
                        "Save that document in your profile and inspect the form again."
                    )
                plan["actions"].append(action)
                pending.remove(selector)
                if (
                    not meta.get("sample")
                    and field["type"] not in ("checkbox", "radio", "file")
                    and value != drafts.get(selector)
                ):
                    db.execute(
                        "INSERT OR REPLACE INTO answers VALUES (?, ?)",
                        (memory.question(field), value),
                    )
            plan["unresolved"] = [u for u in plan["unresolved"] if u["selector"] in pending]
            plan["drafts"] = [d for d in plan.get("drafts", []) if d["selector"] in pending]
            generate_playwright_script(
                url=meta["url"],
                plan=plan,
                profile_folder=profile["folder"],
                out_path=str(rd / "fill_form.py"),
            )
            tmp = rd / "fill_plan.tmp"
            tmp.write_text(json.dumps(plan, indent=2, ensure_ascii=False))
            tmp.replace(path)
            return plan
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/run")
def api_run(
    run_id: str = Form(...),
    submit: bool = Form(False),
    headless: bool = Form(False),
    pause_for_review: bool = Form(True),
    keep_open_ms: int = Form(300000),
):
    rd = _run_dir(run_id)
    try:
        meta = json.loads((rd / "meta.json").read_text())
        profile = json.loads((rd / "profile.json").read_text())
        plan = json.loads((rd / "fill_plan.json").read_text())
        if submit and (meta.get("sample") or plan.get("unresolved") or plan.get("drafts")):
            raise ValueError("Use review mode for samples or incomplete plans.")
        screenshot = str(rd / "result.png")
        reviewing = pause_for_review and not submit and not headless
        updates = Queue()

        def _do():
            try:
                result = run_plan(
                    url=meta["url"],
                    plan=plan,
                    profile=profile,
                    headless=headless,
                    submit=submit,
                    pause_for_review=pause_for_review,
                    keep_open_ms=keep_open_ms,
                    screenshot_path=screenshot,
                    on_review_ready=updates.put if reviewing else None,
                )
            except Exception as exc:
                result = {"ok": False, "status": "failed", "error": str(exc)}
            (rd / "run_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
            if reviewing:
                updates.put(result)
            return result

        if reviewing:
            threading.Thread(target=_do, daemon=True).start()
            result = updates.get()
        else:
            result = _do()
        if result.get("status") == "failed":
            return JSONResponse(result, status_code=500)
        return result
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@app.get("/api/runs/{run_id}")
def api_get_run(run_id: str):
    rd = _run_dir(run_id)
    out = {}
    for name in ["meta.json", "fill_plan.json", "run_result.json", "form_schema.json"]:
        p = rd / name
        if p.exists():
            out[name] = json.loads(p.read_text())
    return out
