import json
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import sync_playwright


def _pick_file(profile: dict, kind: str) -> str | None:
    folder = Path(profile["folder"])
    # prefer explicit names
    candidates = sorted(folder.iterdir())
    want = "resume" if kind == "RESUME" else "cover"
    for p in candidates:
        if (
            p.is_file()
            and want in p.name.lower()
            and p.suffix.lower() in {".pdf", ".doc", ".docx", ".txt", ".md"}
        ):
            return str(p)
    # fallback: any pdf/doc for resume
    if kind == "RESUME":
        for p in candidates:
            if p.is_file() and p.suffix.lower() in {".pdf", ".doc", ".docx"}:
                return str(p)
    return None


def run_plan(
    *,
    url: str,
    plan: dict,
    profile: dict,
    headless: bool = False,
    submit: bool = False,
    pause_for_review: bool = True,
    keep_open_ms: int = 0,
    timeout_ms: int = 30000,
    screenshot_path: str | None = None,
    on_review_ready: Callable[[dict], None] | None = None,
) -> dict:
    log: list[dict[str, Any]] = []
    result: dict[str, Any] = {"ok": False, "log": log}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context()
        page = context.new_page()
        if not headless:
            page.bring_to_front()
        page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        try:
            page.wait_for_selector("input, textarea, select, button[type='submit']", timeout=8000)
        except Exception:
            pass
        try:
            page.wait_for_load_state("networkidle", timeout=4000)
        except Exception:
            pass
        page.wait_for_timeout(800)

        for i, action in enumerate(plan.get("actions", [])):
            sel = action.get("selector")
            act = (action.get("action") or "fill").lower()
            val = action.get("value")
            entry = {"i": i, "selector": sel, "action": act, "value": val}
            try:
                if not sel:
                    raise ValueError("missing selector")
                loc = page.locator(sel).first
                loc.wait_for(state="visible", timeout=5000)
                if act == "fill":
                    loc.fill("" if val is None else str(val))
                elif act == "select":
                    try:
                        loc.select_option(str(val))
                    except Exception:
                        try:
                            loc.select_option(label=str(val))
                        except Exception:
                            # try partial label match
                            loc.select_option(label=str(val))
                elif act == "check":
                    if isinstance(val, str) and val.lower() in {"false", "0", "no", "off"}:
                        loc.uncheck()
                    else:
                        loc.check()
                elif act == "uncheck":
                    loc.uncheck()
                elif act == "click":
                    loc.click()
                elif act == "upload":
                    path = _pick_file(profile, str(val).upper())
                    if not path:
                        raise ValueError(f"no file found for upload {val}")
                    loc.set_input_files(path)
                    entry["file"] = path
                else:
                    raise ValueError(f"unknown action {act}")
                entry["status"] = "ok"
            except Exception as e:
                entry["status"] = "error"
                entry["error"] = str(e)
            log.append(entry)

        if screenshot_path:
            try:
                page.screenshot(path=screenshot_path, full_page=True)
                result["screenshot"] = screenshot_path
            except Exception as e:
                result["screenshot_error"] = str(e)

        if submit and any(entry["status"] == "error" for entry in log):
            result["submitted"] = False
            result["submit_error"] = "One or more fields could not be filled."
        elif submit:
            submit_selector = plan.get("submit_selector")
            if submit_selector:
                try:
                    page.locator(submit_selector).first.click(timeout=5000)
                    page.wait_for_timeout(2000)
                    result["submitted"] = True
                    result["submit_selector"] = submit_selector
                except Exception as e:
                    result["submitted"] = False
                    result["submit_error"] = str(e)
            else:
                result["submitted"] = False
                result["submit_error"] = "no submit_selector in plan"
        else:
            result["submitted"] = False

        result["final_url"] = page.url
        result["title"] = page.title()
        if pause_for_review and not headless and not submit:
            page.bring_to_front()
            if on_review_ready:
                failures = sum(entry["status"] == "error" for entry in log)
                on_review_ready(
                    {
                        **result,
                        "ok": failures == 0,
                        "status": "review_ready",
                        "message": f"Browser open for review. Filled {len(log) - failures} of {len(log)} fields.",
                    }
                )
            try:
                page.wait_for_timeout(keep_open_ms or 300000)
            except Exception:
                if not page.is_closed() and browser.is_connected():
                    raise
        if browser.is_connected():
            browser.close()

    result["ok"] = not any(x.get("status") == "error" for x in log)
    return result
