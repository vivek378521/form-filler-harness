import json
import re
from pathlib import Path

import yaml
from pypdf import PdfReader
from docx import Document


def _read_pdf(path: Path) -> str:
    try:
        reader = PdfReader(str(path))
        texts = []
        for page in reader.pages:
            texts.append(page.extract_text() or "")
            # extract hyperlink annotations (resumes often hide URLs behind link text)
            try:
                annots = page.get("/Annots")
                annots = annots.get_object() if annots else []
                for a in annots:
                    obj = a.get_object()
                    uri = obj.get("/A").get_object().get("/URI") if obj.get("/A") else None
                    if uri:
                        texts.append(str(uri))
            except Exception:
                pass
        return "\n".join(texts).strip()
    except Exception as e:
        return f"[error reading pdf {path.name}: {e}]"


def _read_docx(path: Path) -> str:
    try:
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs).strip()
    except Exception as e:
        return f"[error reading docx {path.name}: {e}]"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except Exception as e:
        return f"[error reading {path.name}: {e}]"


def _extract_contact_details(text: str) -> dict:
    details = {}
    if not text:
        return details
    email = re.search(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", text, re.I)
    if email:
        details["email"] = email.group(0)
    phones = re.finditer(
        r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3,4}[\s.-]?\d{3,4}", text
    )
    for phone in phones:
        p = phone.group(0).strip()
        if re.fullmatch(r"(?:19|20)\d{2}\s*[-.]\s*(?:19|20)\d{2}", p):
            continue
        if len(re.sub(r"\D", "", p)) >= 8:
            details["phone"] = p
            break
    linkedin = re.search(r"(https?://(?:www\.)?linkedin\.com/in/[A-Za-z0-9_\-/%]+)", text, re.I)
    if linkedin:
        details["linkedin"] = linkedin.group(1)
    github = re.search(r"(https?://(?:www\.)?github\.com/[A-Za-z0-9_\-]+/*)(?=[\s)]|$)", text, re.I)
    if github:
        details["github"] = github.group(1)
    site = re.search(
        r"(https?://(?!(?:www\.)?(?:linkedin|github)\.com)[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+)",
        text,
        re.I,
    )
    if site:
        details["website"] = site.group(1).rstrip(").,")
    # name heuristic: first non-empty line that isn't an email/phone/url
    for line in text.splitlines()[:8]:
        line = line.strip()
        if not line or len(line) > 60:
            continue
        if "@" in line or "http" in line.lower() or re.search(r"\d{3}", line):
            continue
        if re.search(r"\b(resume|curriculum|cv|profile|summary)\b", line, re.I):
            continue
        parts = [p for p in re.split(r"\s+", line) if p]
        if 2 <= len(parts) <= 4 and all(re.match(r"^[A-Za-z][A-Za-z'.-]*$", p) for p in parts):
            details.setdefault("full_name", line)
            details.setdefault("first_name", parts[0])
            details.setdefault("last_name", parts[-1])
            break
    return details


def load_profile(folder: str) -> dict:
    p = Path(folder).expanduser().resolve()
    if not p.exists() or not p.is_dir():
        raise FileNotFoundError(f"Profile folder not found: {p}")

    profile = {
        "folder": str(p),
        "files": [],
        "details": {},
        "resume_text": "",
        "cover_letter_text": "",
        "other_texts": {},
    }

    resume_candidates = []  # (priority, text, name)
    cover_candidates = []
    for path in sorted(p.iterdir()):
        if path.name.startswith(".") or not path.is_file():
            continue
        profile["files"].append(path.name)
        lower = path.name.lower()
        ext = path.suffix.lower()

        if ext in {".json"}:
            try:
                data = json.loads(path.read_text())
                if isinstance(data, dict):
                    profile["details"].update(data)
            except Exception:
                profile["other_texts"][path.name] = _read_text(path)
        elif ext in {".yaml", ".yml"}:
            try:
                data = yaml.safe_load(path.read_text()) or {}
                if isinstance(data, dict):
                    profile["details"].update(data)
                else:
                    profile["other_texts"][path.name] = str(data)
            except Exception:
                profile["other_texts"][path.name] = _read_text(path)
        elif "resume" in lower or lower.startswith("cv"):
            text = (
                _read_pdf(path)
                if ext == ".pdf"
                else _read_docx(path)
                if ext == ".docx"
                else _read_text(path)
            )
            # prefer pdf/docx over txt, prefer longer extracted text
            prio = 3 if ext == ".pdf" else 2 if ext == ".docx" else 1
            resume_candidates.append((prio, len(text), text, path.name))
        elif "cover" in lower:
            text = (
                _read_pdf(path)
                if ext == ".pdf"
                else _read_docx(path)
                if ext == ".docx"
                else _read_text(path)
            )
            prio = 3 if ext == ".pdf" else 2 if ext == ".docx" else 1
            cover_candidates.append((prio, len(text), text, path.name))
        else:
            if ext == ".pdf":
                profile["other_texts"][path.name] = _read_pdf(path)
            elif ext == ".docx":
                profile["other_texts"][path.name] = _read_docx(path)
            elif ext in {".txt", ".md", ".csv"}:
                profile["other_texts"][path.name] = _read_text(path)

    if resume_candidates:
        resume_candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        profile["resume_text"] = resume_candidates[0][2]
        profile["resume_file"] = resume_candidates[0][3]
    if cover_candidates:
        cover_candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
        profile["cover_letter_text"] = cover_candidates[0][2]
        profile["cover_letter_file"] = cover_candidates[0][3]

    # extract contact details from resume text
    extracted = _extract_contact_details(profile.get("resume_text", ""))
    # if we found a real name/email from resume, prefer it over generic/sample details
    resume_has_identity = bool(extracted.get("email") or extracted.get("full_name"))
    for k, v in extracted.items():
        if resume_has_identity and k in {
            "full_name",
            "first_name",
            "last_name",
            "email",
            "phone",
            "linkedin",
            "github",
            "website",
            "location",
        }:
            # prefer resume-extracted identity over prefilled sample details
            if not profile["details"].get(k) or profile["details"].get(k) in {
                "Jane",
                "Doe",
                "jane.doe@example.com",
                "+1-555-0100",
                "San Francisco, CA",
                "https://www.linkedin.com/in/janedoe",
                "https://github.com/janedoe",
                "https://janedoe.dev",
            }:
                profile["details"][k] = v
            else:
                profile["details"].setdefault(k, v)
        else:
            profile["details"].setdefault(k, v)

    # also include raw details as text fallback
    if not profile["details"]:
        # try to parse key:value lines from txt files
        for name, text in profile["other_texts"].items():
            for line in text.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    k = k.strip().lower().replace(" ", "_")
                    v = v.strip()
                    if k and v and len(k) < 40:
                        profile["details"].setdefault(k, v)
    return profile


def profile_summary(profile: dict, max_chars: int = 12000) -> str:
    parts = [
        f"Folder: {profile['folder']}",
        f"Files: {', '.join(profile['files'])}",
        "Details: " + json.dumps(profile["details"], ensure_ascii=False, indent=2),
    ]
    if profile.get("resume_text"):
        parts.append("Resume:\n" + profile["resume_text"][:4000])
    if profile.get("cover_letter_text"):
        parts.append("Cover letter:\n" + profile["cover_letter_text"][:3000])
    for name, text in (profile.get("other_texts") or {}).items():
        parts.append(f"{name}:\n{text[:1500]}")
    out = "\n\n".join(parts)
    return out[:max_chars]
