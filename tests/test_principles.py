import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parent.parent / "plugins/harness/hooks"
SCRIPT = HOOKS / "principles.py"


def run(directory):
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(directory)}
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT)], env=env, capture_output=True, text=True, check=True
    ).stdout


def adopt(directory, text):
    path = Path(directory) / ".claude/rules/principles.md"
    path.parent.mkdir(parents=True)
    path.write_text(text)
    return path


class PrinciplesTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve()

    def test_injects_the_defaults_without_a_project_file(self):
        out = run(self.project)
        self.assertEqual(out.count("\n- **"), 18)
        self.assertIn("- **Prove It Works:** Before calling", out)

    def test_says_that_an_earlier_default_wins(self):
        out = run(self.project)
        self.assertIn("An earlier one wins over a later one.", out)
        names = ("Secure the Way Back", "Fix Root Causes", "Smallest Change", "Follow the Codebase")
        places = [out.index(f"- **{name}:**") for name in names]
        self.assertEqual(places, sorted(places))

    def test_puts_the_steps_of_a_skill_above_the_catalog_but_not_the_projects_own(self):
        self.assertIn("and of the skills it runs, win over them", run(self.project))
        adopt(self.project, "- **P1 Safety over speed:** keep it safe.\n")
        out = run(self.project)
        self.assertIn("and of the skills it runs, win over the entries taken", out)
        self.assertIn("but not over the project's own", out)

    def test_leaves_optional_principles_out_of_the_defaults(self):
        self.assertNotIn("Experience First", run(self.project))

    def test_injects_no_default_once_the_project_has_adopted_principles(self):
        path = adopt(self.project, "# Principles\n\n- **P1 Safety over speed:** keep it safe.\n")
        out = run(self.project)
        self.assertIn(str(path), out)
        self.assertNotIn("Prove It Works", out)

    def test_a_file_without_an_entry_keeps_the_defaults(self):
        adopt(
            self.project,
            "# Principles\n\nEarlier entries win over later ones. IDs are never reused.\n\n"
            "## Adopted\n",
        )
        self.assertIn("Prove It Works", run(self.project))

    def test_accepts_entries_in_any_form(self):
        for name, entry in enumerate(
            ("### P1 Explain in comments", "* **P1** x", "1. **P1** x", "Keep comments.")
        ):
            project = self.project / str(name)
            path = adopt(project, f"# Principles\n\n{entry}\n")
            with self.subTest(entry=entry):
                out = run(project)
                self.assertIn(str(path), out)
                self.assertNotIn("Prove It Works", out)

    def test_finds_the_file_from_a_subdirectory_of_the_repository(self):
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        path = adopt(self.project, "- **P1 Safety over speed:** keep it safe.\n")
        sub = self.project / "src"
        sub.mkdir()
        self.assertIn(str(path), run(sub))

    def test_every_catalog_entry_has_a_rule_and_a_condition(self):
        spec = importlib.util.spec_from_file_location("principles", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        entries = module.CATALOG.read_text().split("\n### ")[1:]
        self.assertEqual(len(entries), 27)
        for entry in entries:
            for field in ("\nRule: ", "\nAdopt when: ", "\nTrigger: "):
                self.assertIn(field, entry)

    def test_fits_the_hook_output_limit(self):
        self.assertLess(len(run(self.project)), 10_000)


if __name__ == "__main__":
    unittest.main()
