import unittest

from triggerproof.workflow import WorkflowError, parse_workflow

PATH = ".github/workflows/test.yml"


def wf(text):
    return parse_workflow(text, PATH)


class ParseTests(unittest.TestCase):
    def test_scalar_push_covers_all(self):
        parsed = wf("on: push\n")
        self.assertTrue(parsed.covers_all)
        self.assertTrue(parsed.matches("anything/at/all.txt"))

    def test_flow_list(self):
        parsed = wf("on: [push, pull_request]\n")
        self.assertTrue(parsed.covers_all)

    def test_flow_list_without_target_events(self):
        self.assertIsNone(wf("on: [workflow_dispatch, release]\n"))

    def test_on_true_is_not_an_event(self):
        self.assertIsNone(wf("on: true\n"))
        self.assertIsNone(wf("on: null\n"))

    def test_no_on_key_is_error(self):
        with self.assertRaises(WorkflowError):
            wf("name: ci\njobs: {}\n")

    def test_empty_event_body_covers_all(self):
        parsed = wf("on:\n  push:\n  workflow_dispatch:\njobs:\n  x:\n")
        self.assertIsNotNone(parsed)
        self.assertTrue(parsed.covers_all)

    def test_paths_block_list_and_quotes(self):
        parsed = wf("on:\n  push:\n    paths:\n      - 'src/**'\n      - \"!src/docs/**\"\n")
        self.assertFalse(parsed.covers_all)
        flt = parsed.filters[0]
        self.assertEqual((flt.event, flt.ignore, flt.patterns), ("push", False, ["src/**", "!src/docs/**"]))
        self.assertTrue(parsed.matches("src/app.py"))
        self.assertFalse(parsed.matches("src/docs/a.md"))
        self.assertFalse(parsed.matches("docs/a.md"))

    def test_paths_ignore(self):
        parsed = wf("on:\n  pull_request:\n    paths-ignore:\n      - 'docs/**'\n      - '!docs/api/**'\n")
        flt = parsed.filters[0]
        self.assertEqual((flt.event, flt.ignore), ("pull_request", True))
        self.assertFalse(parsed.matches("docs/guide.md"))
        self.assertTrue(parsed.matches("docs/api/ref.md"))
        self.assertTrue(parsed.matches("src/app.py"))

    def test_inline_lists(self):
        parsed = wf("on:\n  push:\n    paths: ['src/**', docs/**]\n")
        self.assertEqual(parsed.filters[0].patterns, ["src/**", "docs/**"])

    def test_one_bare_event_covers_all(self):
        parsed = wf("on:\n  push:\n    paths:\n      - 'src/**'\n  pull_request:\n")
        self.assertTrue(parsed.covers_all)
        self.assertEqual(len(parsed.filters), 1)

    def test_unknown_event_keys_are_skipped(self):
        text = "on:\n  push:\n    branches:\n      - main\n    paths:\n      - 'src/**'\n    tags-ignore:\n      - 'v*'\n"
        parsed = wf(text)
        self.assertEqual(parsed.filters[0].patterns, ["src/**"])

    def test_comments_and_hash_inside_quotes(self):
        text = "on: # trigger\n  push: # on push\n    paths: # filters\n      - 'src/**' # source\n      - 'docs/#notes.md'\n"
        parsed = wf(text)
        self.assertEqual(parsed.filters[0].patterns, ["src/**", "docs/#notes.md"])

    def test_paths_and_paths_ignore_is_error(self):
        text = "on:\n  push:\n    paths:\n      - 'src/**'\n    paths-ignore:\n      - 'docs/**'\n"
        with self.assertRaises(WorkflowError):
            wf(text)

    def test_paths_scalar_is_error(self):
        with self.assertRaises(WorkflowError):
            wf("on:\n  push:\n    paths: 'src/**'\n")

    def test_paths_mapping_is_error(self):
        with self.assertRaises(WorkflowError):
            wf("on:\n  push:\n    paths:\n      a: b\n")

    def test_flow_mapping_is_error(self):
        with self.assertRaises(WorkflowError):
            wf("on: {push: {paths: [src/**]}}\n")

    def test_duplicate_paths_is_error(self):
        text = "on:\n  push:\n    paths:\n      - 'a'\n    paths:\n      - 'b'\n"
        with self.assertRaises(WorkflowError):
            wf(text)

    def test_duplicate_event_is_error(self):
        text = "on:\n  push:\n  push:\n    paths:\n      - 'a'\n"
        with self.assertRaises(WorkflowError):
            wf(text)

    def test_invalid_pattern_is_error(self):
        with self.assertRaises(WorkflowError):
            wf("on:\n  push:\n    paths:\n      - '[unclosed'\n")

    def test_tab_indentation_is_error(self):
        with self.assertRaises(WorkflowError):
            wf("on:\n\tpush:\n")

    def test_other_top_level_keys_stop_the_on_block(self):
        text = "on:\n  push:\n    paths:\n      - 'src/**'\nname: CI\njobs:\n  test:\n    on: push\n"
        parsed = wf(text)
        self.assertEqual(parsed.filters[0].patterns, ["src/**"])

    def test_quoted_on_key(self):
        self.assertTrue(wf("\"on\": push\n").covers_all)

    def test_empty_paths_list_matches_nothing(self):
        parsed = wf("on:\n  push:\n    paths: []\n")
        self.assertFalse(parsed.covers_all)
        self.assertFalse(parsed.matches("src/a.py"))


if __name__ == "__main__":
    unittest.main()
