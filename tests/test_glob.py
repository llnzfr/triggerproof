import unittest

from triggerproof.glob import CompiledPatterns, PatternError, compile_glob, compile_patterns, matches_filter


def match(pattern, path):
    return compile_glob(pattern).match(path) is not None


def filt(patterns, ignore=False):
    return CompiledPatterns(event="push", patterns=list(patterns), ignore=ignore, items=compile_patterns(list(patterns)))


class GlobTests(unittest.TestCase):
    def test_single_star_does_not_cross_slash(self):
        self.assertTrue(match("*.js", "a.js"))
        self.assertFalse(match("*.js", "web/a.js"))
        self.assertTrue(match("a/*", "a/b"))
        self.assertFalse(match("a/*", "a/b/c"))

    def test_double_star_crosses_slash(self):
        self.assertTrue(match("**.js", "a.js"))
        self.assertTrue(match("**.js", "web/sub/a.js"))
        self.assertTrue(match("src/**", "src/a.py"))
        self.assertTrue(match("src/**", "src/x/y.py"))
        self.assertFalse(match("src/**", "src"))
        self.assertFalse(match("src/**", "srcx/a.py"))

    def test_double_star_slash_matches_zero_directories(self):
        self.assertTrue(match("**/foo", "foo"))
        self.assertTrue(match("**/foo", "a/foo"))
        self.assertTrue(match("**/foo", "a/b/foo"))
        self.assertTrue(match("docs/**/*.md", "docs/a.md"))
        self.assertTrue(match("docs/**/*.md", "docs/x/y.md"))
        self.assertFalse(match("docs/**/*.md", "other/a.md"))
        self.assertTrue(match("a/**/b", "a/b"))
        self.assertTrue(match("a/**/b", "a/x/b"))

    def test_question_is_zero_or_one_of_previous_character(self):
        self.assertTrue(match("ruby?", "rub"))
        self.assertTrue(match("ruby?", "ruby"))
        self.assertFalse(match("ruby?", "rubyy"))
        self.assertTrue(match("a?b", "ab"))
        self.assertTrue(match("a?b", "b"))

    def test_plus_is_one_or_more_of_previous_character(self):
        self.assertTrue(match("ruby+", "ruby"))
        self.assertTrue(match("ruby+", "rubyy"))
        self.assertFalse(match("ruby+", "rub"))

    def test_character_classes(self):
        self.assertTrue(match("[abc].txt", "b.txt"))
        self.assertFalse(match("[abc].txt", "d.txt"))
        self.assertTrue(match("[a-c].txt", "c.txt"))
        self.assertTrue(match("[!a-c].txt", "d.txt"))
        self.assertFalse(match("[!a-c].txt", "a.txt"))
        self.assertTrue(match("v[0-9]+.md", "v12.md"))
        self.assertFalse(match("v[0-9]+.md", "v.md"))
        self.assertFalse(match("[abc].txt", "/.txt"))

    def test_character_class_never_matches_slash(self):
        self.assertFalse(match("a[!x]/b", "a//b"))

    def test_escape(self):
        self.assertTrue(match("\\*.txt", "*.txt"))
        self.assertFalse(match("\\*.txt", "a.txt"))

    def test_regex_specials_are_literal(self):
        self.assertTrue(match("a.(b){c}|^$.txt", "a.(b){c}|^$.txt"))
        self.assertFalse(match("a.b", "axb"))
        self.assertTrue(match("a+b", "aaab"))
        self.assertTrue(match("file?.txt", "fil.txt"))
        self.assertTrue(match("file?.txt", "file.txt"))

    def test_case_sensitive(self):
        self.assertFalse(match("*.js", "A.JS"))

    def test_invalid_patterns(self):
        for pattern in ("[abc", "[a-", "a\\", "+a", "?a", "a*+", "a*?", "a??", "b**+", "[z-a]", ""):
            with self.subTest(pattern=pattern):
                with self.assertRaises(PatternError):
                    compile_glob(pattern)


class PatternListTests(unittest.TestCase):
    def test_paths_any_positive_matches(self):
        flt = filt(["src/**", "docs/**"])
        self.assertTrue(matches_filter(flt, "src/a.py"))
        self.assertTrue(matches_filter(flt, "docs/a.md"))
        self.assertFalse(matches_filter(flt, "README.md"))

    def test_negation_last_match_wins(self):
        flt = filt(["**", "!docs/**"])
        self.assertTrue(matches_filter(flt, "src/a.py"))
        self.assertFalse(matches_filter(flt, "docs/a.md"))
        flt = filt(["!docs/**", "**"])
        self.assertTrue(matches_filter(flt, "docs/a.md"))

    def test_paths_ignore_inverts(self):
        flt = filt(["src/**"], ignore=True)
        self.assertFalse(matches_filter(flt, "src/a.py"))
        self.assertTrue(matches_filter(flt, "README.md"))

    def test_paths_ignore_negation_unignores(self):
        flt = filt(["docs/**", "!docs/api/**"], ignore=True)
        self.assertFalse(matches_filter(flt, "docs/guide.md"))
        self.assertTrue(matches_filter(flt, "docs/api/ref.md"))
        self.assertTrue(matches_filter(flt, "src/a.py"))

    def test_invalid_negation(self):
        with self.assertRaises(PatternError):
            compile_patterns(["!"])


if __name__ == "__main__":
    unittest.main()
