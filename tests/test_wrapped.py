"""Integration tests with temporary Git repositories only."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "wrapped.py"


class WrappedTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "private-api"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Pat")
        self.git("config", "user.email", "pat@example.org")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args],
            stderr=subprocess.PIPE,
            env={**os.environ, "GIT_AUTHOR_DATE": "2024-07-14T12:00:00Z"},
        )

    def commit(self, file, text, subject, author="Pat <pat@example.org>", day="2024-06-05"):
        path = self.repo / file
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", file)
        self.git("commit", "-q", "--author", author, "--date", day + "T12:00:00Z", "-m", subject)

    def run_script(self, *extra, ok=True):
        cmd = [
            sys.executable,
            str(SCRIPT),
            "--year",
            "2024",
            "--author",
            "pat@example.org",
            "--repo",
            f"Panel={self.repo}",
            *extra,
        ]
        p = subprocess.run(cmd, cwd=self.root, check=False, capture_output=True, text=True)
        if not ok:
            self.assertNotEqual(p.returncode, 0)
            return p.stderr
        self.assertEqual(p.returncode, 0, p.stderr)
        return {
            f.stem: json.loads(f.read_text(encoding="utf-8"))
            for f in (self.root / ".wrapped/2024").glob("*.json")
        }

    def test_authorship_filters_and_privacy(self):
        self.commit("main.py", "import boto3", "feat: prior", day="2023-12-31")
        self.commit(
            "main.py",
            "boto3.client('s3')\nboto3.client('s3')\n# PRIVATE_VALUE",
            "feat(export): personal title\n\nCo-authored-by: Dana <dana@example.org>",
        )
        self.commit("service.ts", "new S3Client()", "fix: alias", "Pat <second@example.org>")
        self.commit("other.py", "from openai import OpenAI", "feat: other", "Sol <sol@example.org>")
        self.commit("bot.py", "new Stripe()", "fix: bot", "renovate[bot] <renovate@example.org>")
        files = self.run_script("--author", "second@example.org", "--repo", f"Copia={self.repo}")
        self.assertEqual(files["equipo"], ["Dana", "Sol"])
        summary = files["resumen"]
        self.assertEqual((summary["commits"], summary["active_days"]), (2, 1))
        self.assertEqual(summary["by_month"], {"2024-06": 2})
        product = summary["products"]["Panel"]
        self.assertEqual(product["commit_types"], {"fix": 1, "feat": 1})
        self.assertEqual(product["cloud_candidates"], {"AWS S3": 2})
        self.assertEqual(product["third_party_candidates"], {})
        self.assertEqual(summary["products"]["Copia"]["commits"], 0)
        for word in (
            "personal title",
            "Dana",
            "Sol",
            "private-api",
            "PRIVATE_VALUE",
            "@example.org",
        ):
            self.assertNotIn(word, json.dumps(summary))
        self.assertNotIn("PRIVATE_VALUE", json.dumps(files))
        self.assertNotIn("@example.org", json.dumps(files))

    def test_product_grouping_and_service_coverage(self):
        self.commit("cloud.tf", 'resource "aws_lambda_function" "export" {}', "feat: export")
        self.commit("service.py", "from azure.storage.blob import BlobClient", "feat: upload")
        self.commit("deploy.yaml", "uses: google-github-actions/deploy-cloudrun", "ci: deploy")
        self.commit("checkout.js", "stripe.checkout.sessions.create()", "feat: checkout")
        extra = self.root / "second"
        self.git("clone", "-q", ".", str(extra))
        old = self.repo
        self.repo = extra
        self.git("config", "user.name", "Pat")
        self.git("config", "user.email", "pat@example.org")
        self.git("config", "commit.gpgsign", "false")
        self.commit("feature.py", "x = 1", "feat: index", day="2024-07-01")
        self.repo = old
        files = self.run_script("--repo", f"Panel={extra}", "--top", "1")
        product = files["resumen"]["products"]["Panel"]
        self.assertEqual((product["commits"], product["active_days"]), (5, 2))
        self.assertEqual(
            product["cloud_candidates"],
            {"Azure Blob Storage": 1, "Google Cloud Run": 1, "AWS Lambda": 1},
        )
        self.assertEqual(product["third_party_candidates"], {"Stripe": 1})
        self.assertEqual(len(files["evidencias"]["Panel"]), 4)

    def test_avoid_noise(self):
        self.commit("docs/demo.py", "OpenAI()", "docs: demo")
        self.commit("tests/mock.js", "new Stripe()", "test: billing")
        self.commit("package.json", '"@aws-sdk/client-s3": "latest"', "deps")
        self.commit("client.py", "boto3.client('s3')", "other", "Kim <k@example.org>")
        self.commit("client.py", "print('done')", "fix: remove storage")
        files = self.run_script("--top", "1")
        product = files["resumen"]["products"]["Panel"]
        self.assertFalse(product["cloud_candidates"])
        self.assertFalse(product["third_party_candidates"])
        self.assertEqual(len(files["evidencias"]["Panel"]), 1)

    def test_reference_and_merge_exclusion(self):
        self.commit("main.py", "x = 0", "init")
        self.git("branch", "release")
        self.commit("infra.tf", 'resource "aws_lambda_function" "api" {}', "feat: deploy")
        self.git("checkout", "-q", "release")
        self.commit("app.py", "print(1)", "feat: dashboard")
        self.git("merge", "-q", "--no-ff", "@{-1}", "-m", "Merge feature")
        files = self.run_script("--ref", "release")
        self.assertEqual(files["resumen"]["commits"], 3)
        self.assertEqual(files["resumen"]["ref"], "release")
        self.assertIn("AWS Lambda", files["resumen"]["products"]["Panel"]["cloud_candidates"])

    def test_multiple_services_and_coauthors(self):
        self.commit(
            "sync.py",
            "# boto3.client('sqs')\nboto3.client('s3')\nhubspot.crm.contacts",
            "feat: export\n\nCo-authored-by: Pat <pat@example.org>\nCo-authored-by: Rin <rin@example.org>",
        )
        self.commit("worker.py", "client = OpenAI()", "feat: new feature")
        files = self.run_script("--ref", "HEAD~1")
        self.assertEqual(files["equipo"], ["Rin"])
        panel = files["resumen"]["products"]["Panel"]
        self.assertEqual(panel["commits"], 1)
        self.assertEqual(panel["cloud_candidates"], {"AWS S3": 1})
        self.assertEqual(panel["third_party_candidates"], {"HubSpot": 1})
        self.assertEqual(files["evidencias"]["Panel"][0]["candidates"], ["AWS S3", "HubSpot"])

    def test_empty_and_existing_output(self):
        self.commit("README.md", "nothing", "docs", day="2022-10-12")
        files = self.run_script()
        self.assertEqual(files["resumen"]["commits"], 0)
        self.assertIn("ya existe", self.run_script(ok=False))
        if os.name == "posix":
            self.assertEqual((self.root / ".wrapped/2024").stat().st_mode & 0o077, 0)


if __name__ == "__main__":
    unittest.main()
