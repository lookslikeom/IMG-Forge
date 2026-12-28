from django.test import SimpleTestCase

from tracker.github_links import extract_task_key, find_task_keys


class GithubTaskKeyTests(SimpleTestCase):
    def test_key_in_title(self):
        self.assertEqual(
            extract_task_key("CHK-144: Fix timetable", "fix/timetable", "CHK"),
            "CHK-144",
        )

    def test_key_in_branch(self):
        self.assertEqual(
            extract_task_key("Fix timetable", "fix/chk-144-overlap", "CHK"),
            "CHK-144",
        )

    def test_duplicate_key_is_not_ambiguous(self):
        self.assertEqual(
            extract_task_key("CHK-144: Fix timetable", "fix/chk-144-overlap", "CHK"),
            "CHK-144",
        )

    def test_missing_key(self):
        self.assertIsNone(extract_task_key("Fix timetable", "fix/timetable", "CHK"))

    def test_ambiguous_keys(self):
        title = "CHK-144: Fix timetable"
        branch = "fix/chk-145"
        self.assertEqual(find_task_keys(title, branch, "CHK"), {"CHK-144", "CHK-145"})
        self.assertIsNone(extract_task_key(title, branch, "CHK"))

    def test_wrong_project_key(self):
        self.assertIsNone(extract_task_key("NB-144: Fix notice", "fix/nb-144", "CHK"))

    def test_malformed_keys(self):
        for value in ("XCHK-144", "CHK-144abc", "CHK 144", "CHK-0"):
            with self.subTest(value=value):
                self.assertIsNone(extract_task_key(value, "fix/timetable", "CHK"))

    def test_hyphenated_project_key(self):
        self.assertEqual(
            extract_task_key("Fix overlap", "fix/web-app-144-overlap", "WEB-APP"),
            "WEB-APP-144",
        )
