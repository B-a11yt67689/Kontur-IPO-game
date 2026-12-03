import pytest

from app.marketing_teams import (
    validate_marketing_grade,
    validate_marketing_team_grades,
)
from app.seo_traffic import calculate_seo_clients


@pytest.mark.parametrize(
    ("grades", "expected"),
    [
        ([], 0),
        ((), 0),
        (["junior"], 300),
        (["middle"], 700),
        (["senior"], 1100),
        (["junior", "junior", "senior"], 1700),
        (("senior", "junior", "middle", "senior"), 3200),
    ],
)
def test_seo_traffic(grades: list[str] | tuple[str, ...], expected: int) -> None:
    result = calculate_seo_clients(grades)
    assert type(result) is int
    assert result == expected


@pytest.mark.parametrize("grade", ["junior", "middle", "senior"])
def test_valid_marketing_grade(grade: str) -> None:
    assert validate_marketing_grade(grade) == grade


@pytest.mark.parametrize(
    "grade", ["intern", "Junior", " senior", "", None, True, 1, [], {}]
)
def test_invalid_grade_rejects_whole_roster(grade: object) -> None:
    with pytest.raises(ValueError, match="Unknown marketing team grade"):
        validate_marketing_grade(grade)
    with pytest.raises(ValueError, match="Unknown marketing team grade"):
        validate_marketing_team_grades(["junior", grade, "senior"])
    with pytest.raises(ValueError, match="Unknown marketing team grade"):
        calculate_seo_clients(["junior", grade, "senior"])


@pytest.mark.parametrize("grades", [None, "junior", {"junior"}, {}, 1, True])
def test_only_list_or_tuple_rosters_are_accepted(grades: object) -> None:
    with pytest.raises(TypeError, match="must be a list or tuple"):
        validate_marketing_team_grades(grades)
    with pytest.raises(TypeError, match="must be a list or tuple"):
        calculate_seo_clients(grades)


def test_generator_roster_is_rejected() -> None:
    grades = (grade for grade in ("junior", "middle"))
    with pytest.raises(TypeError, match="must be a list or tuple"):
        validate_marketing_team_grades(grades)
    with pytest.raises(TypeError, match="must be a list or tuple"):
        calculate_seo_clients(grades)
    assert tuple(grades) == ("junior", "middle")


@pytest.mark.parametrize("grades", [[], (), ["junior", "senior"], ("middle",)])
def test_validation_returns_tuple(grades: list[str] | tuple[str, ...]) -> None:
    result = validate_marketing_team_grades(grades)
    assert type(result) is tuple
    assert result == tuple(grades)


def test_roster_is_not_mutated_and_validated_tuple_is_independent() -> None:
    grades = ["senior", "junior", "senior"]
    validated = validate_marketing_team_grades(grades)
    assert calculate_seo_clients(grades) == 2500
    assert grades == ["senior", "junior", "senior"]
    grades.append("middle")
    assert validated == ("senior", "junior", "senior")
