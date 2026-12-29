import unittest
from unittest.mock import patch
from release import should_publish


class PublishTests(unittest.TestCase):
    def test_no_release(self):
        for event, ref in (
            ("push", "refs/heads/work"),
            ("push", "refs/tags/v1.7.0"),
            ("pull_request", "refs/heads/main"),
            ("workflow_dispatch", "refs/heads/main"),
        ):
            self.assertFalse(should_publish(event, ref, None))

    @patch("release.VERSION", "1.7.0")
    @patch("release.subprocess.check_output")
    def test_main(self, read):
        def change(previous):
            read.return_value = f'VERSION = "{previous}"'
            return should_publish("push", "refs/heads/main", "a" * 40)

        self.assertTrue(change("1.6.1"))
        self.assertFalse(change("1.7.0"))
        with self.assertRaises(ValueError):
            change("1.7.1")
