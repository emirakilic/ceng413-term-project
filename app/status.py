"""The core logic: how step results become a test status and a requirement status.

These are plain functions with no database and no web code, so they are easy to
unit test (see tests/test_status.py). Pages and the sprint board call them;
the status is never stored, it is always calculated from the results.

Rules from the course briefing (slide 6):
  - Any step of a test failed            -> the test failed
  - All steps passed                     -> the test passed
  - All tests of a requirement passed    -> requirement: verified
  - Any test of a requirement failed     -> requirement: failed
  - Some tests have not run yet          -> requirement: waiting for tests

Cases the slide leaves open, and what we decided (also in PRODUCT.md):
  - A test with no steps, or with steps not run yet  -> test: not run
  - A failed test wins over tests not run yet        -> requirement: failed
  - A requirement with no linked tests               -> requirement: no tests
"""

from collections.abc import Iterable
from enum import StrEnum


class StepResult(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_RUN = "not_run"


class TestStatus(StrEnum):
    __test__ = False  # tell pytest this is not a test class

    PASSED = "passed"
    FAILED = "failed"
    NOT_RUN = "not_run"


class RequirementStatus(StrEnum):
    VERIFIED = "verified"
    FAILED = "failed"
    WAITING = "waiting_for_tests"
    NO_TESTS = "no_tests"


def test_status(step_results: Iterable[StepResult | str]) -> TestStatus:
    """Status of one test run, from the results of all its steps (one per step).

    Pass `not_run` for a step that has no result yet.
    """
    results = [StepResult(r) for r in step_results]
    if any(r is StepResult.FAILED for r in results):
        return TestStatus.FAILED
    if results and all(r is StepResult.PASSED for r in results):
        return TestStatus.PASSED
    return TestStatus.NOT_RUN


test_status.__test__ = False  # the name starts with "test_"; this is not a pytest test


def requirement_status(test_statuses: Iterable[TestStatus | str]) -> RequirementStatus:
    """Status of a requirement, from the statuses of all tests linked to it."""
    statuses = [TestStatus(s) for s in test_statuses]
    if not statuses:
        return RequirementStatus.NO_TESTS
    if any(s is TestStatus.FAILED for s in statuses):
        return RequirementStatus.FAILED
    if all(s is TestStatus.PASSED for s in statuses):
        return RequirementStatus.VERIFIED
    return RequirementStatus.WAITING
