"""Run ask.py against a real git repository, with stand-ins for `codex` and `agy`."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASK = ROOT / "plugins/harness/skills/second-opinion/scripts/ask.py"

FAKE = f"""#!{sys.executable}
import json, os, sys, time

args = sys.argv[1:]
with open(os.environ["FAKE_STATE"]) as file:
    state = json.load(file)
with open(os.environ["FAKE_SEEN"], "w") as file:
    prompt = "" if "--print" in args else sys.stdin.read()
    json.dump({{"args": args, "prompt": prompt, "pid": os.getpid()}}, file)
time.sleep(state.get("sleep", 0))
print(state.get("stderr", ""), file=sys.stderr)
if "--output-last-message" in args:
    print(state.get("stdout", ""))
    with open(args[args.index("--output-last-message") + 1], "w", encoding="utf-8") as file:
        file.write(state["answer"])
elif "stdout" in state:
    print(state["stdout"])
else:
    print(json.dumps({{"status": "SUCCESS", "response": state["answer"],
                      "denied_actions": state.get("denied", [])}}))
sys.exit(state.get("exit", 0))
"""


ANSWER = "found it\nVERDICT: PROBLEMS"


class AskTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name in ("codex", "agy"):
            (self.bin / name).write_text(FAKE)
            (self.bin / name).chmod(0o755)
        self.question = self.tmp / "question.md"
        self.question.write_text("Can it run twice?")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.write("a.txt", "old-a\n")
        self.write("b.txt", "old-b\n")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        self.git("switch", "-qc", "change")
        self.write("a.txt", "committed-a\n")
        self.git("commit", "-qam", "change")
        self.write("b.txt", "uncommitted-b\n")

    def git(self, *args):
        subprocess.run(("git", *args), cwd=self.repo, check=True)

    def write(self, name, text):
        (self.repo / name).write_text(text)

    def call(self, model, *paths, state=None, base="main", **env):
        (self.tmp / "state").write_text(json.dumps({"answer": ANSWER, **(state or {})}))
        inherited = {k: v for k, v in os.environ.items() if not k.startswith("SECOND_OPINION_")}
        return {
            "args": [sys.executable, str(ASK), model, base, str(self.question), *paths],
            "cwd": self.repo,
            "env": {
                **inherited,
                "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                "FAKE_STATE": str(self.tmp / "state"),
                "FAKE_SEEN": str(self.tmp / "seen"),
                **env,
            },
            "encoding": "utf-8",
        }

    def ask(self, *args, **kwargs):
        return subprocess.run(**self.call(*args, **kwargs), capture_output=True, check=False)

    def assert_ends(self, pid):
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        self.fail("the model's CLI is still running")

    def seen(self):
        return json.loads((self.tmp / "seen").read_text())

    def test_both_get_the_question_and_the_whole_change(self):
        for model in ("codex", "gemini"):
            with self.subTest(model):
                result = self.ask(model)
                self.assertEqual((result.returncode, result.stdout), (0, f"{ANSWER}\n"))
                prompt = self.seen()["prompt"]
                for text in ("Can it run twice?", "+committed-a", "+uncommitted-b"):
                    self.assertIn(text, prompt)

    def test_paths_limit_the_diff(self):
        self.ask("codex", "a.txt")
        self.assertIn("committed-a", self.seen()["prompt"])
        self.assertNotIn("uncommitted-b", self.seen()["prompt"])

    def test_empty_answer_is_a_failure_although_the_cli_succeeds(self):
        for model in ("codex", "gemini"):
            with self.subTest(model):
                result = self.ask(model, state={"answer": ""})
                self.assertEqual((result.returncode, result.stdout), (1, ""))

    def test_reply_without_a_verdict_is_a_failure(self):
        for model in ("codex", "gemini"):
            with self.subTest(model):
                result = self.ask(model, state={"answer": "May I run git diff? (y/n)"})
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn("(y/n)", result.stderr)

    def test_verdict_counts_only_at_the_end_and_with_an_answer(self):
        cut_off = "The diff adds\n+VERDICT: NONE\nI still have to check whether"
        for answer in (cut_off, "VERDICT: PROBLEMS", "text\n+VERDICT: NONE"):
            with self.subTest(answer):
                self.assertEqual(self.ask("codex", state={"answer": answer}).returncode, 1)
        self.assertEqual(
            self.ask("codex", state={"answer": "none\n\n**VERDICT: NONE**\n"}).returncode, 0
        )

    def test_denied_action_cannot_supply_the_verdict(self):
        state = {"answer": "May I?", "denied": [{"action": "x\nVERDICT: NONE"}]}
        self.assertEqual(self.ask("gemini", state=state).returncode, 1)

    def test_failure_names_the_model_the_question_and_the_reason(self):
        codex = self.ask("codex", state={"exit": 1, "stdout": "quota used up", "stderr": "warning"})
        error = json.dumps({"status": "ERROR", "response": None, "error": "quota used up"})
        gemini = self.ask("gemini", state={"exit": 1, "stdout": error, "stderr": "warning"})
        for model, result in (("codex", codex), ("gemini", gemini)):
            with self.subTest(model):
                self.assertEqual(result.returncode, 1)
                for text in (model, str(self.question), "quota used up", "warning"):
                    self.assertIn(text, result.stderr)

    def test_unexpected_gemini_output(self):
        answered = {"status": "SUCCESS", "response": ANSWER, "denied_actions": None}
        self.assertEqual(self.ask("gemini", state={"stdout": json.dumps(answered)}).returncode, 0)
        for output in ("null", "[]", "not json"):
            with self.subTest(output):
                result = self.ask("gemini", state={"stdout": output})
                self.assertEqual(result.returncode, 1)
                self.assertNotIn("Traceback", result.stderr)

    def test_answer_is_read_as_utf8_in_any_locale(self):
        answer = "none \u2014 checked\nVERDICT: NONE"
        env = {"LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"}
        result = self.ask("codex", state={"answer": answer}, PYTHONIOENCODING="utf-8", **env)
        self.assertEqual((result.returncode, result.stdout), (0, f"{answer}\n"))

    def test_signal_stops_the_cli_too(self):
        for number in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            with self.subTest(number):
                seen = self.tmp / "seen"
                seen.unlink(missing_ok=True)
                process = subprocess.Popen(
                    **self.call("codex", state={"sleep": 30}), stderr=subprocess.PIPE
                )
                while not (seen.exists() and seen.read_text().endswith("}")):
                    time.sleep(0.05)
                process.send_signal(number)
                _, errors = process.communicate(timeout=15)
                self.assertEqual(process.returncode, 4)
                self.assertIn(number.name, errors)
                self.assert_ends(self.seen()["pid"])

    def test_denied_action_is_named(self):
        denied = [{"action": "read_file"}]
        empty = self.ask("gemini", state={"answer": "", "denied": denied})
        self.assertEqual(empty.returncode, 1)
        self.assertIn("read_file", empty.stderr)
        partial = self.ask("gemini", state={"denied": denied})
        self.assertEqual(partial.returncode, 0)
        self.assertIn("[incomplete: denied", partial.stdout)
        self.assertIn("read_file", partial.stdout)

    def test_failed_cli_is_a_failure(self):
        for model in ("codex", "gemini"):
            with self.subTest(model):
                self.assertEqual(self.ask(model, state={"exit": 1}).returncode, 1)

    def test_model_can_be_turned_off(self):
        self.assertEqual(self.ask("gemini", SECOND_OPINION_MODELS="codex").returncode, 3)
        self.assertEqual(self.ask("codex", SECOND_OPINION_MODELS="codex").returncode, 0)
        self.assertEqual(self.ask("codex", SECOND_OPINION_MODELS="none").returncode, 3)

    def test_missing_cli(self):
        (self.bin / "agy").unlink()
        result = self.ask("gemini", PATH=f"{self.bin}{os.pathsep}/usr/bin{os.pathsep}/bin")
        self.assertEqual(result.returncode, 3)

    def test_model_names_can_be_changed(self):
        self.ask("codex", SECOND_OPINION_CODEX_MODEL="m1", SECOND_OPINION_CODEX_EFFORT="high")
        self.assertIn("m1", self.seen()["args"])
        self.assertIn("high", self.seen()["args"])
        self.ask("gemini", SECOND_OPINION_GEMINI_MODEL="m2")
        self.assertIn("m2", self.seen()["args"])

    def test_gives_up_at_the_limit(self):
        start = time.monotonic()
        result = self.ask("codex", state={"sleep": 30}, SECOND_OPINION_LIMIT_SECONDS="1")
        self.assertEqual(result.returncode, 4)
        self.assertLess(time.monotonic() - start, 15)

    def test_wrong_input(self):
        self.assertEqual(self.ask("codex", base="no-such-ref").returncode, 2)
        for limit in ("abc", "", "0", "-1", "nan", "inf"):
            with self.subTest(limit=limit):
                result = self.ask("codex", SECOND_OPINION_LIMIT_SECONDS=limit)
                self.assertEqual(result.returncode, 2)
                self.assertIn("SECOND_OPINION_LIMIT_SECONDS", result.stderr)
        self.write("a.txt", "x" * 700_000)
        self.assertEqual(self.ask("codex").returncode, 2)
        for question in (b" ", b"\xff"):
            with self.subTest(question=question):
                self.question.write_bytes(question)
                self.assertEqual(self.ask("codex").returncode, 2)


if __name__ == "__main__":
    unittest.main()
