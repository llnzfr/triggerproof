import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from util import commit_files, init_repo, run_cli

CI_PATHS = """name: CI
on:
  push:
    paths:
      - 'src/**'
      - '**.js'
jobs:
  test:
    runs-on: ubuntu-latest
"""

WF_ALL = "name: All\non: push\n"
WF_DOCS_ONLY = "name: Docs\non:\n  pull_request:\n    paths:\n      - 'docs/**'\n"
WF_IGNORE = "name: Ignore\non:\n  pull_request:\n    paths-ignore:\n      - 'docs/**'\n"
WF_NEGATED = "name: Neg\non:\n  push:\n    paths:\n      - '**'\n      - '!docs/**'\n"
WF_STAR = "name: Star\non:\n  push:\n    paths:\n      - '*.js'\n"
WF_DOUBLESTAR = "name: Double\non:\n  push:\n    paths:\n      - '**.js'\n"
WF_DISPATCH = "name: Manual\non: workflow_dispatch\n"
WF_BOTH = "on:\n  push:\n    paths:\n      - 'src/**'\n    paths-ignore:\n      - 'docs/**'\n"
WF_BAD_GLOB = "on:\n  push:\n    paths:\n      - '[unclosed'\n"
WF_SCALAR_PATHS = "on:\n  push:\n    paths: 'src/**'\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="triggerproof-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = self.tmp / "repo"
        init_repo(self.repo)
        commit_files(
            self.repo,
            {
                "README.md": "# demo\n",
                "src/app.py": "print('hi')\n",
                "docs/guide.md": "# guide\n",
                "web/index.js": "console.log(1)\n",
            },
            "init",
        )

    def add_workflow(self, name, content):
        path = self.repo / ".github" / "workflows" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def run_repo(self, *args):
        return run_cli("--root", str(self.repo), *args)


class BasicTests(Base):
    def test_uncovered_and_matched_json(self):
        self.add_workflow("ci.yml", CI_PATHS)
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["uncovered"], ["README.md", "docs/guide.md"])
        self.assertEqual(sorted(doc["matched"]), ["src/app.py", "web/index.js"])
        self.assertEqual(doc["matched"]["src/app.py"], [".github/workflows/ci.yml"])
        self.assertEqual(doc["tracked"], 4)
        self.assertTrue(Path(doc["root"]).samefile(self.repo))
        wf = doc["workflows"][0]
        self.assertEqual(wf["path"], ".github/workflows/ci.yml")
        self.assertFalse(wf["covers_all"])
        self.assertEqual(wf["filters"], [{"event": "push", "kind": "paths", "patterns": ["src/**", "**.js"]}])

    def test_text_output(self):
        self.add_workflow("ci.yml", CI_PATHS)
        proc = self.run_repo()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("uncovered: README.md", proc.stdout)
        self.assertIn("uncovered: docs/guide.md", proc.stdout)
        self.assertIn("2 of 4 tracked files", proc.stdout)

    def test_github_output(self):
        self.add_workflow("ci.yml", CI_PATHS)
        proc = self.run_repo("--format", "github")
        self.assertEqual(proc.returncode, 1)
        lines = proc.stdout.strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("::error file=README.md::"))
        self.assertIn("checked 1 workflow(s)", lines[0])

    def test_workflow_without_filter_covers_everything(self):
        self.add_workflow("ci.yml", WF_ALL)
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["uncovered"], [])
        self.assertEqual(len(doc["matched"]), 4)
        self.assertTrue(doc["workflows"][0]["covers_all"])

    def test_bare_event_alongside_filtered_event_covers_everything(self):
        self.add_workflow("ci.yml", "on:\n  push:\n    paths:\n      - 'docs/**'\n  pull_request:\n")
        proc = self.run_repo()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("all 4 tracked files are covered", proc.stdout)

    def test_paths_ignore(self):
        self.add_workflow("ci.yml", WF_IGNORE)
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 1)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["uncovered"], ["docs/guide.md"])
        self.assertEqual(doc["workflows"][0]["filters"][0]["kind"], "paths-ignore")

    def test_negated_paths(self):
        self.add_workflow("ci.yml", WF_NEGATED)
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 1)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["uncovered"], ["docs/guide.md"])

    def test_star_does_not_cross_slash_but_doublestar_does(self):
        self.add_workflow("ci.yml", WF_STAR)
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(len(json.loads(proc.stdout)["uncovered"]), 4)
        (self.repo / ".github" / "workflows" / "ci.yml").write_text(WF_DOUBLESTAR, encoding="utf-8")
        proc = self.run_repo("--format", "json")
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["uncovered"], ["README.md", "docs/guide.md", "src/app.py"])
        self.assertEqual(doc["matched"], {"web/index.js": [".github/workflows/ci.yml"]})

    def test_yaml_suffix_is_read(self):
        self.add_workflow("release.yaml", WF_ALL)
        proc = self.run_repo()
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_nested_workflow_directory_is_ignored(self):
        self.add_workflow("nested/ci.yml", WF_ALL)
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 1)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["workflows"], [])
        self.assertEqual(len(doc["uncovered"]), 4)

    def test_only_manual_workflow(self):
        self.add_workflow("manual.yml", WF_DISPATCH)
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 1)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["workflows"], [])
        self.assertEqual(len(doc["uncovered"]), 4)

    def test_no_workflows_directory(self):
        proc = self.run_repo()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("4 of 4 tracked files", proc.stdout)

    def test_deleted_tracked_file_is_skipped(self):
        self.add_workflow("ci.yml", WF_ALL)
        os.remove(self.repo / "README.md")
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["tracked"], 3)


class FilterTests(Base):
    def test_workflow_glob_selects_one_file(self):
        self.add_workflow("ci.yml", "on:\n  push:\n    paths:\n      - 'src/**'\n")
        self.add_workflow("docs.yml", WF_DOCS_ONLY)
        proc = self.run_repo("--format", "json", "--workflow", "docs.yml")
        self.assertEqual(proc.returncode, 1)
        doc = json.loads(proc.stdout)
        self.assertEqual([w["path"] for w in doc["workflows"]], [".github/workflows/docs.yml"])
        self.assertEqual(doc["uncovered"], ["README.md", "src/app.py", "web/index.js"])
        self.assertEqual(doc["matched"], {"docs/guide.md": [".github/workflows/docs.yml"]})

    def test_workflow_glob_path_pattern(self):
        self.add_workflow("ci.yml", WF_ALL)
        self.add_workflow("docs.yml", WF_DOCS_ONLY)
        proc = self.run_repo("--format", "json", "--workflow", "*.github/workflows/ci.yml")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(json.loads(proc.stdout)["workflows"]), 1)

    def test_workflow_glob_without_match_is_error(self):
        self.add_workflow("ci.yml", WF_ALL)
        proc = self.run_repo("--workflow", "nope*.yml")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no workflow files match", proc.stderr)

    def test_multiple_workflows_are_or_combined(self):
        self.add_workflow("ci.yml", "on:\n  push:\n    paths:\n      - 'src/**'\n      - 'README.md'\n")
        self.add_workflow("web.yml", WF_DOUBLESTAR)
        self.add_workflow("docs.yml", "on:\n  push:\n    paths:\n      - 'docs/**'\n")
        proc = self.run_repo("--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        doc = json.loads(proc.stdout)
        self.assertEqual(doc["matched"]["docs/guide.md"], [".github/workflows/docs.yml"])
        self.assertEqual(doc["matched"]["README.md"], [".github/workflows/ci.yml"])
        self.assertEqual(doc["matched"]["web/index.js"], [".github/workflows/web.yml"])


class SpecialTests(Base):
    def test_github_property_escaping(self):
        commit_files(self.repo, {"weird,50% name.txt": "x\n"}, "weird")
        proc = self.run_repo("--format", "github")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("::error file=weird%2C50%25 name.txt::", proc.stdout)

    def test_root_defaults_to_cwd(self):
        self.add_workflow("ci.yml", WF_ALL)
        proc = run_cli("--format", "json", cwd=self.repo)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(Path(json.loads(proc.stdout)["root"]).samefile(self.repo))

    def test_root_of_subdirectory_resolves_to_toplevel(self):
        self.add_workflow("ci.yml", WF_ALL)
        proc = run_cli("--root", str(self.repo / "src"), "--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(Path(json.loads(proc.stdout)["root"]).samefile(self.repo))


class ErrorTests(Base):
    def test_paths_and_paths_ignore_together(self):
        self.add_workflow("ci.yml", WF_BOTH)
        proc = self.run_repo()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("paths-ignore", proc.stderr)

    def test_invalid_glob_pattern(self):
        self.add_workflow("ci.yml", WF_BAD_GLOB)
        proc = self.run_repo()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("invalid pattern", proc.stderr)

    def test_scalar_paths(self):
        self.add_workflow("ci.yml", WF_SCALAR_PATHS)
        proc = self.run_repo()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("must be a list", proc.stderr)

    def test_not_a_repository(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        proc = run_cli("--root", str(empty))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not a git repository", proc.stderr)

    def test_bad_format(self):
        proc = self.run_repo("--format", "xml")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unknown format", proc.stderr)

    def test_unexpected_argument(self):
        proc = run_cli("positional")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unexpected argument", proc.stderr)

    def test_version_and_help(self):
        self.assertEqual(run_cli("--version").stdout.strip(), "triggerproof 0.1.0")
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        self.assertIn("usage: triggerproof", proc.stdout)


if __name__ == "__main__":
    unittest.main()
