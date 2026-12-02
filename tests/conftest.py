"""Session-level pytest hooks."""
import os

import _bundle

_OWNER = "ATTOSPIKE_BUNDLE_OWNER"


def pytest_configure(config):
    # The outermost controller process claims the shared GUI bundle. Child processes inherit the variable:
    # xdist workers (they never clean up) and nested pytest runs started by tests (test_suite_shards runs
    # `pytest --collect-only`; the mutant runner runs pytest too). Without this a nested run deleted the bundle
    # while the outer run was still using it.
    if not hasattr(config, "workerinput") and _OWNER not in os.environ:
        os.environ[_OWNER] = str(os.getpid())


def pytest_sessionfinish(session, exitstatus):
    if hasattr(session.config, "workerinput"):
        return
    if os.environ.get(_OWNER) == str(os.getpid()):
        _bundle.cleanup()
