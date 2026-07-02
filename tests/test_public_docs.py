from pathlib import Path
import unittest


ROOT = Path(__file__).parents[1]


class PublicDocumentationTests(unittest.TestCase):
    def test_readme_exposes_supported_agent_surfaces(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8").lower()
        for term in (
            "agent skills",
            "codex",
            "claude code",
            "claude.ai",
            "chatgpt",
            "antigravity",
            "standalone cli",
        ):
            with self.subTest(term=term):
                self.assertIn(term, readme)

    def test_readme_links_platform_installation_guide(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docs/platform-installation.md", readme)
        self.assertTrue((ROOT / "docs" / "platform-installation.md").is_file())

    def test_skill_keeps_searchable_fit_triggers(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8").lower()
        for term in ("garmin fit", "zepp", "duplicate", "cross-midnight"):
            with self.subTest(term=term):
                self.assertIn(term, skill)

    def test_skill_installs_complete_runtime_requirements(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("requirements.txt", skill)


if __name__ == "__main__":
    unittest.main()
