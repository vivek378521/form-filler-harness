"""Local integration checks. No server, personal profile or model required."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from lxml import html

from form_filler import main, config
from form_filler.profile import _extract_contact_details


def sample_schema():
    # Supply the browser boundary from the real fixture. An optional Playwright
    # smoke test exercises the real inspector and runner separately.
    doc = html.parse(str(main.BASE / "sample_form" / "apply.html"))
    fields = []
    for el in doc.xpath("//input|//textarea|//select"):
        label = doc.xpath("//label[@for=$id]", id=el.get("id")) or [el.getparent()]
        fields.append(
            dict(
                selector="#" + el.get("id"),
                name=el.get("name"),
                tag=el.tag,
                type=el.get("type", el.tag),
                labels=[label[0].text_content().strip()],
                required="required" in el.attrib,
                options=[{"value": o.get("value"), "label": o.text} for o in el.xpath("option")],
            )
        )
    return {
        "fields": fields,
        "title": doc.findtext("head/title"),
        "buttons": [{"text": "Apply", "selector": "#submit-btn"}],
    }


class HarnessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(main, "RUNS", Path(folder.name)))
        self.client = self.enterContext(TestClient(main.app, base_url="http://localhost"))

    def test_workspace(self):
        self.assertIn("Try sample", self.client.get("/").text)
        for name in ("app.css", "app.js"):
            self.assertEqual(self.client.get("/static/" + name).status_code, 200)
        response = self.client.post("/api/profile", headers={"Origin": "https://example.org"})
        self.assertEqual(response.status_code, 403)

    def test_sample_isolation_and_script(self):
        self.client.post(
            "/api/profile",
            data={"context": "Private context"},
            files={"resume_file": ("private.txt", b"Private Person")},
        )
        before = self.client.get("/api/profile").json()
        with patch.object(main, "inspect_form", return_value=sample_schema()), patch(
            "form_filler.planner.OpenAI"
        ) as model:
            response = self.client.post("/api/inspect", data={"sample": "true", "use_llm": "true"})
            model.assert_not_called()
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertNotIn("Private", response.text)
        actions = {a["selector"]: a["value"] for a in result["plan"]["actions"]}
        self.assertEqual(len(actions), 9)
        self.assertEqual(actions["#first_name"], "Jane")
        self.assertEqual(actions["#experience"], "5+")
        self.assertEqual(actions["#phone"], "+1-555-0100")
        self.assertEqual(actions["#resume"], "RESUME")
        self.assertEqual([u["selector"] for u in result["unresolved"]], ["#consent"])
        script = Path(result["script_path"]).read_text()
        compile(script, "fill_form.py", "exec")
        self.assertFalse(
            any(".click(" in s for s in script.splitlines() if not s.strip().startswith("#"))
        )
        run_id = result["run_id"]
        path = "/api/runs/" + run_id
        self.assertTrue(self.client.get(path).json()["meta.json"]["sample"])
        self.assertEqual(
            self.client.post(path + "/answers", json={"#consent": "yes"}).status_code, 200
        )
        self.assertEqual(self.client.get("/api/profile").json(), before)
        with patch.object(main, "run_plan") as runner:
            self.assertEqual(
                self.client.post("/api/run", data={"run_id": run_id, "submit": "true"}).status_code,
                400,
            )
            runner.assert_not_called()

    def test_profile_only_and_run(self):
        with patch.object(main, "inspect_form", return_value=sample_schema()):
            result = self.client.post(
                "/api/inspect",
                data={"url": "https://example.org/apply", "use_llm": "false"},
                files={"resume_file": ("resume.md", b"Robin Example")},
            ).json()
        run_id = result["run_id"]
        with patch.object(
            main, "run_plan", return_value={"ok": True, "submitted": False}
        ) as runner:
            request = {"run_id": run_id, "headless": "true"}
            self.assertEqual(
                self.client.post("/api/run", data={**request, "submit": "true"}).status_code, 400
            )
            self.assertTrue(self.client.post("/api/run", data=request).json()["ok"])
            self.assertFalse(runner.call_args.kwargs["submit"])
        self.assertTrue((main.RUNS / run_id / "run_result.json").is_file())

    def test_ai_review_and_answer_memory(self):
        questions = [
            "Where are you currently based?",
            "Are you currently based in or willing to relocate to India?",
            "Why are you interested in this role?",
            "Describe a solution in a resource constrained setting.",
            "Explain data engineering to a non-technical audience.",
            "How did you hear about this opportunity?",
            "What are your salary expectations?",
        ]
        schema = {
            "title": "Engineering role",
            "fields": [
                dict(selector=f"#{i}", tag="textarea", type="textarea", labels=[q], required=True)
                for i, q in enumerate(questions, 1)
            ],
        }
        data = {
            "url": "https://example.org/apply",
            "additional_context": "I live in Pune, India and found this on a job board.",
            "use_llm": "true",
        }
        with patch.object(main, "inspect_form", return_value=schema), patch(
            "form_filler.planner.OpenAI"
        ) as client:
            ask = client.return_value.chat.completions.create
            response = ask.return_value
            response.model = "test-model"
            response.choices[0].message.content = json.dumps(
                {
                    "f1": "Pune, India",
                    "f2": "Yes, I live in India.",
                    "f3": "My motivation",
                    "f4": "A project",
                    "f5": "An explanation",
                    "f6": "Job board",
                    "f7": None,
                }
            )
            result = self.client.post("/api/inspect", data=data).json()
            plan = result["plan"]
            self.assertEqual(len(plan["drafts"]), 6)
            self.assertEqual([q["selector"] for q in plan["unresolved"]], ["#7"])
            request = json.loads(ask.call_args.kwargs["messages"][1]["content"])
            self.assertEqual(request["additional_context"], data["additional_context"])
            self.assertEqual(self.client.get("/api/profile").json()["context"], "")
            run_id = result["run_id"]
            run = {"run_id": run_id, "submit": "true"}
            self.assertEqual(self.client.post("/api/run", data=run).status_code, 400)
            answers = {d["selector"]: d["draft"] for d in plan["drafts"]}
            answers.update({"#4": "My own project example", "#7": "Negotiable"})
            path = f"/api/runs/{run_id}/answers"
            updated = self.client.post(path, json=answers).json()
            self.assertFalse(updated["unresolved"] or updated["drafts"])
            self.assertEqual(len(updated["actions"]), 7)
            expected = {questions[3]: answers["#4"], questions[6]: "Negotiable"}
            self.assertEqual(self.client.get("/api/profile").json()["answers"], expected)
            with patch.object(main, "run_plan", return_value={"ok": True}) as runner:
                self.client.post("/api/run", data={"run_id": run_id, "headless": "true"})
                self.assertEqual(runner.call_args.kwargs["plan"]["actions"], updated["actions"])
                self.assertFalse(runner.call_args.kwargs["submit"])
            schema["fields"][3]["labels"] = ["Tell us about a project with limited resources."]
            self.client.post("/api/inspect", data=data)
            followup = json.loads(ask.call_args.kwargs["messages"][1]["content"])
            self.assertEqual(followup["profile"]["previous_answers"], expected)
            self.assertIn("limited resources", followup["fields"]["f4"]["question"])
            self.client.post("/api/profile/answers", json={questions[3]: ""})
            self.assertEqual(
                self.client.get("/api/profile").json()["answers"], {questions[6]: "Negotiable"}
            )

    def test_openrouter_default(self):
        with patch.dict(os.environ, {"OPENAI_BASE_URL": "https://openrouter.ai/api/v1", "MODEL": ""}):
            self.assertEqual(config.get_default_model(), "openrouter/free")
            self.assertIn('value="openrouter/free"', self.client.get("/").text)
            os.environ["MODEL"] = "custom"
            self.assertEqual(config.get_default_model(), "custom")
            os.environ["MODEL"] = ""
            os.environ["OPENAI_BASE_URL"] = "http://localhost:11434/v1"
            self.assertEqual(config.get_default_model(), "gemma3:4b")

    def test_model_failure_is_visible(self):
        with patch.object(main, "inspect_form", return_value=sample_schema()), patch(
            "form_filler.planner.OpenAI"
        ) as client:
            client.return_value.chat.completions.create.side_effect = RuntimeError("offline")
            result = self.client.post(
                "/api/inspect",
                data={
                    "url": "https://example.org",
                    "use_llm": "true",
                },
            ).json()
            self.assertIn("offline", result["plan"]["planner_error"])
            self.assertTrue(result["plan"]["unresolved"])

    def test_missing_run(self):
        self.assertEqual(self.client.get("/api/runs/missing").status_code, 404)
        self.assertEqual(self.client.post("/api/run", data={"run_id": "../other"}).status_code, 404)
        self.assertFalse(list(main.RUNS.iterdir()))

    def test_phone_extraction(self):
        self.assertNotIn("phone", _extract_contact_details("Lead developer (2020-2022)"))
        self.assertEqual(
            _extract_contact_details("2020-2022\nPhone: 415-555-0100")["phone"], "415-555-0100"
        )


if __name__ == "__main__":
    unittest.main()
