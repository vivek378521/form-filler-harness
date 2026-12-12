"""Run explicitly with python -m tests.browser_smoke after installing Chromium."""
from pathlib import Path
from tempfile import TemporaryDirectory

from form_filler.inspector import inspect_form
from form_filler.planner import make_plan
from form_filler.profile import load_profile
from form_filler.runner import run_plan


def main():
    root = Path(__file__).resolve().parents[1]
    url = (root / "sample_form" / "apply.html").as_uri()
    profile = load_profile(str(root / "sample_profile"))
    plan = make_plan(form_schema=inspect_form(url), profile=profile, use_llm=False)
    assert [u["selector"] for u in plan["unresolved"]] == ["#consent"], plan
    with TemporaryDirectory() as folder:
        screenshot = Path(folder) / "result.png"
        result = run_plan(
            url=url,
            plan=plan,
            profile=profile,
            headless=True,
            submit=False,
            screenshot_path=str(screenshot),
        )
        assert result["ok"] and not result["submitted"] and len(result["log"]) == 9, result
        assert screenshot.is_file()
    print("Filled 9 fields. No submission.")


if __name__ == "__main__":
    main()
