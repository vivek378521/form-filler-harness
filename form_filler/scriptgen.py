import json
from pathlib import Path


def generate_playwright_script(*, url: str, plan: dict, profile_folder: str, out_path: str) -> str:
    """Write a runnable Playwright script for the generated plan."""
    actions = plan.get("actions", [])
    submit_selector = plan.get("submit_selector") or ""
    lines = []
    lines.append("from playwright.sync_api import sync_playwright")
    lines.append("from pathlib import Path")
    lines.append("")
    lines.append(f"URL = {json.dumps(url)}")
    lines.append(f"PROFILE_FOLDER = Path({json.dumps(profile_folder)})")
    lines.append("")
    lines.append("def pick_file(kind: str):")
    lines.append("    want = 'resume' if kind == 'RESUME' else 'cover'")
    lines.append("    for p in sorted(PROFILE_FOLDER.iterdir()):")
    lines.append(
        "        if p.is_file() and want in p.name.lower() and p.suffix.lower() in {'.pdf','.doc','.docx','.txt','.md'}:"
    )
    lines.append("            return str(p)")
    lines.append("    if kind == 'RESUME':")
    lines.append("        for p in sorted(PROFILE_FOLDER.iterdir()):")
    lines.append("            if p.is_file() and p.suffix.lower() in {'.pdf','.doc','.docx'}:")
    lines.append("                return str(p)")
    lines.append("    return None")
    lines.append("")
    lines.append("def main():")
    lines.append("    with sync_playwright() as p:")
    lines.append("        browser = p.chromium.launch(headless=False)")
    lines.append("        context = browser.new_context()")
    lines.append("        page = context.new_page()")
    lines.append(f"        page.goto(URL, wait_until='domcontentloaded', timeout=30000)")
    lines.append("        page.wait_for_timeout(1000)")
    for a in actions:
        sel = json.dumps(a.get("selector", ""))
        act = (a.get("action") or "fill").lower()
        val = a.get("value")
        reason = (a.get("reason") or "").replace("\n", " ")[:80]
        lines.append(f"        # {act}: {reason}")
        if act == "fill":
            lines.append(
                f"        page.locator({sel}).first.fill({json.dumps('' if val is None else str(val))})"
            )
        elif act == "select":
            lines.append(f"        try:")
            lines.append(
                f"            page.locator({sel}).first.select_option({json.dumps(str(val))})"
            )
            lines.append(f"        except Exception:")
            lines.append(
                f"            page.locator({sel}).first.select_option(label={json.dumps(str(val))})"
            )
        elif act == "check":
            lines.append(f"        page.locator({sel}).first.check()")
        elif act == "uncheck":
            lines.append(f"        page.locator({sel}).first.uncheck()")
        elif act == "click":
            lines.append(f"        page.locator({sel}).first.click()")
        elif act == "upload":
            lines.append(f"        path = pick_file({json.dumps(str(val).upper())})")
            lines.append(f"        if path:")
            lines.append(f"            page.locator({sel}).first.set_input_files(path)")
        else:
            lines.append(f"        # unsupported action {act!r} for {sel}")
    lines.append("        # Review the filled form, then uncomment to submit:")
    if submit_selector:
        lines.append(f"        # page.locator({json.dumps(submit_selector)}).first.click()")
    else:
        lines.append("        # page.locator('button[type=submit]').first.click()")
    lines.append("        page.wait_for_timeout(30000)  # keep browser open for review")
    lines.append("        context.close()")
    lines.append("        browser.close()")
    lines.append("")
    lines.append("if __name__ == '__main__':")
    lines.append("    main()")
    content = "\n".join(lines) + "\n"
    Path(out_path).write_text(content)
    return content
