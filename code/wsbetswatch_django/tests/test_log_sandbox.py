"""
Guard tests of the project test runner: a test run writes no real log file.

They assert the sandbox from inside the run, in whichever process they
run (the main one, or a --parallel worker), and fail when the suite runs
without the project runner.
"""

import logging
import os

from django.conf import settings
from django.test import SimpleTestCase

from wsbetswatch_django import test_runner


class LogSandboxTest(SimpleTestCase):
    """
    The run logs into its own directory, never into LOG_DIR of the environment.
    """

    def test_run_has_its_own_log_directory(self):
        """
        LOG_DIR points at an existing directory of the run, not the configured one.
        """
        sandbox = test_runner.TEST_LOG_DIR
        self.assertTrue(sandbox, "no log sandbox: the suite ran without the project runner")
        self.assertTrue(os.path.isdir(sandbox))
        self.assertEqual(settings.LOG_DIR, sandbox)
        self.assertNotEqual(os.path.realpath(sandbox), os.path.realpath(os.environ["LOG_DIR"]))

    def test_logging_filenames_point_into_the_sandbox(self):
        """
        Every file handler LOGGING declares writes into the run's directory.
        """
        for name, config in settings.LOGGING.get("handlers", {}).items():
            if "filename" in config:
                with self.subTest(handler=name):
                    self.assertEqual(os.path.dirname(config["filename"]), test_runner.TEST_LOG_DIR)

    def test_no_live_file_handler_outside_the_sandbox(self):
        """
        No logger holds a file handler on a file outside the run's directory.
        """
        for name in [None] + list(logging.root.manager.loggerDict):
            for handler in getattr(logging.getLogger(name), "handlers", []):
                if isinstance(handler, logging.FileHandler):
                    with self.subTest(logger=name):
                        self.assertEqual(os.path.dirname(handler.baseFilename), test_runner.TEST_LOG_DIR)
