"""Unit tests for the core status rules (slide 6: "these rules are your best unit tests")."""

import pytest

from app.status import (
    RequirementStatus,
    StepResult,
    TestStatus,
    requirement_status,
    test_status,
)

P, F, N = StepResult.PASSED, StepResult.FAILED, StepResult.NOT_RUN


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        ([P, P, P], TestStatus.PASSED),  # all steps passed -> test passed
        ([P, F, P], TestStatus.FAILED),  # any step failed -> test failed
        ([F, N, N], TestStatus.FAILED),  # a failure counts even if later steps did not run
        ([P, N, P], TestStatus.NOT_RUN),  # unfinished run -> not run
        ([N, N], TestStatus.NOT_RUN),
        ([], TestStatus.NOT_RUN),  # a test without steps cannot pass
        (["passed", "failed"], TestStatus.FAILED),  # plain strings from the database work too
    ],
)
def test_test_status(steps, expected):
    assert test_status(steps) is expected


T_P, T_F, T_N = TestStatus.PASSED, TestStatus.FAILED, TestStatus.NOT_RUN


@pytest.mark.parametrize(
    ("tests", "expected"),
    [
        ([T_P, T_P], RequirementStatus.VERIFIED),  # all tests passed
        ([T_P, T_F], RequirementStatus.FAILED),  # any test failed
        ([T_P, T_N], RequirementStatus.WAITING),  # some tests not run yet
        ([T_F, T_N], RequirementStatus.FAILED),  # failed wins over not run
        ([T_N], RequirementStatus.WAITING),
        ([], RequirementStatus.NO_TESTS),  # no linked tests is not "verified"
    ],
)
def test_requirement_status(tests, expected):
    assert requirement_status(tests) is expected


def test_unknown_step_result_is_rejected():
    with pytest.raises(ValueError):
        test_status(["maybe"])
