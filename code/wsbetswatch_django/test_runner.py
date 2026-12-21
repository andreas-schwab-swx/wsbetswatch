"""
The project test runner: keeps a test run out of the real log files.

The LOGGING of settings_dev.py and settings_prod.py writes into LOG_DIR,
and the deploy runs the suite on production with the production LOGGING
(settings_test.py). Every test that logs used to write into
/var/log/wsbetswatch_app/wsbetswatch.log: made-up scrape runs, "Stock
TSLA not found" warnings and test posts, which nobody can tell from the
lines of a real scrape. So a test run gets its own log directory,
created when the run starts and removed when it ends; concurrent runs
never share a path.

A --parallel run starts worker processes that load the settings fresh
and never run this runner's setup. The directory therefore also travels
as an environment variable, exported before any worker exists:
settings.py reads it before settings_dev.py and settings_prod.py build
their LOGGING filenames from LOG_DIR.

This is the log part of swxtrader's runner (swxtrader/test_runner.py);
its per-run test database, cache and environment pinning have no
counterpart here. It runs for manage.py test and nothing else, in dev
and in the deploy alike.
"""

import logging
import os
import shutil
import tempfile

from django.conf import settings
from django.test.runner import DiscoverRunner


# Carries the run's log directory into --parallel worker processes, whose
# settings.py reads it; it exists only inside the process tree of a run
ENV_LOG_DIR = "WSBETSWATCH_TEST_LOG_DIR"

# The log directory of the run in progress, None outside a run. The runner
# sets it in the main process; a worker reads what its parent exported.
TEST_LOG_DIR = os.environ.get(ENV_LOG_DIR)


def close_live_file_handlers():
    """
    Detach and close every file handler the logging setup has built.

    Rewriting LOGGING governs only the handlers built from then on; those
    built while the settings loaded hold their own stream on the real file.
    """
    for name in [None] + list(logging.root.manager.loggerDict):
        logger = logging.getLogger(name)
        for handler in list(getattr(logger, "handlers", [])):
            if isinstance(handler, logging.FileHandler):
                logger.removeHandler(handler)
                handler.close()


class WsbTestRunner(DiscoverRunner):
    """
    DiscoverRunner that writes no real log file (module docstring).
    """

    def setup_test_environment(self, **kwargs):
        """
        Point LOG_DIR and every LOGGING file handler at the run's own directory.

        Args:
            **kwargs: Passed on to DiscoverRunner.setup_test_environment
        """
        global TEST_LOG_DIR
        super().setup_test_environment(**kwargs)
        TEST_LOG_DIR = tempfile.mkdtemp(prefix="wsbetswatch-test-logs-")
        # Exported before any --parallel worker exists (module docstring)
        os.environ[ENV_LOG_DIR] = TEST_LOG_DIR
        settings.LOG_DIR = TEST_LOG_DIR
        for config in getattr(settings, "LOGGING", {}).get("handlers", {}).values():
            if "filename" in config:
                config["filename"] = os.path.join(TEST_LOG_DIR, os.path.basename(config["filename"]))
        close_live_file_handlers()

    def teardown_test_environment(self, **kwargs):
        """
        Close the run's file handlers and remove its log directory.

        Args:
            **kwargs: Passed on to DiscoverRunner.teardown_test_environment
        """
        global TEST_LOG_DIR
        close_live_file_handlers()
        os.environ.pop(ENV_LOG_DIR, None)
        if TEST_LOG_DIR:
            shutil.rmtree(TEST_LOG_DIR, ignore_errors=True)
            TEST_LOG_DIR = None
        super().teardown_test_environment(**kwargs)
