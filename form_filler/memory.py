"""Local profile and reusable application answers for the single-user harness."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def connect(root):
    db = sqlite3.connect(root / "profile.sqlite3", timeout=10)
    try:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS documents (kind TEXT PRIMARY KEY, name TEXT, content BLOB)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS answers (question TEXT PRIMARY KEY COLLATE NOCASE, value TEXT)"
            )
            yield db
    finally:
        db.close()


def update(db, resume, cover, context):
    for kind, upload in (("resume", resume), ("cover", cover)):
        if upload and upload.filename:
            name = Path(upload.filename).name
            if Path(name).suffix.lower() not in {".pdf", ".docx", ".txt", ".md"}:
                raise ValueError("Choose a PDF, DOCX, TXT or Markdown file.")
            content = upload.file.read()
            if not content:
                raise ValueError(f"The {kind} file is empty.")
            db.execute("INSERT OR REPLACE INTO documents VALUES (?, ?, ?)", (kind, name, content))
    if context is not None:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('context', ?)", (context,))


def summary(db):
    row = db.execute("SELECT value FROM settings WHERE name='context'").fetchone()
    return {
        "documents": dict(db.execute("SELECT kind, name FROM documents")),
        "context": row[0] if row else "",
        "answers": dict(db.execute("SELECT question, value FROM answers")),
    }


def snapshot(db, folder, base):
    docs = db.execute("SELECT kind, name, content FROM documents").fetchall()
    replaced = {kind for kind, _, _ in docs}
    if base:
        for path in Path(base).expanduser().iterdir():
            name = path.name.lower()
            kind = (
                "resume"
                if "resume" in name or name.startswith("cv")
                else "cover"
                if "cover" in name
                else ""
            )
            if path.is_file() and not name.startswith(".") and kind not in replaced:
                (folder / path.name).write_bytes(path.read_bytes())
    for kind, name, content in docs:
        (folder / (kind + Path(name).suffix.lower())).write_bytes(content)


def question(field):
    return next(iter(field.get("labels") or []), None) or field.get("name") or field["selector"]


def answer_action(field, value):
    kind = field.get("type")
    action = "fill"
    if kind == "select":
        if value not in [o["value"] for o in field.get("options", [])]:
            raise ValueError("Choose one of the listed options.")
        action = "select"
    elif kind in ("checkbox", "radio"):
        if value not in ("yes", "no") or (kind == "radio" and value == "no"):
            raise ValueError("Choose a valid response.")
        action = "check" if value == "yes" else "uncheck"
    elif kind == "file":
        if value not in ("RESUME", "COVER_LETTER"):
            raise ValueError("Choose a profile document.")
        action = "upload"
    return {
        "selector": field["selector"],
        "action": action,
        "value": value,
        "reason": "Applicant answer",
    }
