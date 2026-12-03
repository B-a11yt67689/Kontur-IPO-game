from dataclasses import FrozenInstanceError
from decimal import Decimal, localcontext

import pytest

from app.marketing_scenario import (
    AdvertisingCampaign,
    MarketingResult,
    MarketingScenario,
    calculate_marketing_scenario,
)


def test_marketing_scenario_acceptance_example() -> None:
    scenario = MarketingScenario(["junior"], AdvertisingCampaign("junior", 11, 750))
    result = calculate_marketing_scenario(1, scenario)
    assert result == MarketingResult(300, 750, Decimal("97.50"), Decimal(20))
    assert isinstance(result.advertising_budget, Decimal)
    assert isinstance(result.marketing_payroll, Decimal)


@pytest.mark.parametrize("roster_type", [list, tuple])
@pytest.mark.parametrize(
    ("grades", "clients", "payroll"),
    [([], 0, 0), (["junior"], 300, 10), (["junior", "senior"], 1400, 50)],
)
def test_without_advertising(
    roster_type: type, grades: list[str], clients: int, payroll: int
) -> None:
    scenario = MarketingScenario(roster_type(grades))
    result = calculate_marketing_scenario(1, scenario)
    assert result == MarketingResult(clients, 0, Decimal(0), Decimal(payroll))
    assert isinstance(result.advertising_budget, Decimal)


def test_zero_advertising_traffic_still_pays_advertising_team() -> None:
    scenario = MarketingScenario(["junior"], AdvertisingCampaign("senior", 20, 0))
    assert calculate_marketing_scenario(1, scenario) == MarketingResult(
        300, 0, Decimal(0), Decimal(50)
    )


def test_mixed_grades_and_seventh_act() -> None:
    scenario = MarketingScenario(
        ["junior", "middle", "senior"], AdvertisingCampaign("senior", 15, 123)
    )
    assert calculate_marketing_scenario(7, scenario) == MarketingResult(
        2100, 123, Decimal("14.76"), Decimal(110)
    )


@pytest.mark.parametrize(
    ("act_number", "budget"),
    [
        (1, ".91"),
        (2, ".91"),
        (3, ".98"),
        (4, ".98"),
        (5, "1.12"),
        (6, "1.26"),
        (7, "1.40"),
    ],
)
def test_advertising_without_seo_uses_requested_act(
    act_number: int, budget: str
) -> None:
    scenario = MarketingScenario([], AdvertisingCampaign("junior", 1, 7))
    assert calculate_marketing_scenario(act_number, scenario) == MarketingResult(
        0, 7, Decimal(budget), Decimal(10)
    )


def test_preview_does_not_enforce_hiring_or_traffic_limits() -> None:
    scenario = MarketingScenario(
        ["senior"] * 10, AdvertisingCampaign("middle", 13, 10**30)
    )
    with localcontext() as context:
        context.prec = 1
        result = calculate_marketing_scenario(1, scenario)
    assert result == MarketingResult(
        11000, 10**30, Decimal("90000000000000000000000000000.00"), Decimal(420)
    )


def test_scenario_copies_roster_and_calculation_preserves_inputs() -> None:
    grades = ["junior", "middle"]
    campaign = AdvertisingCampaign("senior", 15, 100)
    scenario = MarketingScenario(grades, campaign)
    assert grades == ["junior", "middle"]
    assert scenario.seo_team_grades == ("junior", "middle")
    grades.append("senior")
    original = MarketingScenario(("junior", "middle"), campaign)
    result = calculate_marketing_scenario(1, scenario)
    assert result == MarketingResult(1000, 100, Decimal(7), Decimal(70))
    assert scenario == original
    assert calculate_marketing_scenario(1, scenario) == result


@pytest.mark.parametrize(
    ("instance", "field", "value"),
    [
        (AdvertisingCampaign("junior", 1, 0), "advertising_clients", 1),
        (MarketingScenario([]), "seo_team_grades", ("senior",)),
        (MarketingResult(0, 0, Decimal(0), Decimal(0)), "seo_clients", 1),
    ],
)
def test_models_are_frozen(instance: object, field: str, value: object) -> None:
    with pytest.raises(FrozenInstanceError):
        setattr(instance, field, value)


@pytest.mark.parametrize("advertising", [None, AdvertisingCampaign("junior", 1, 0)])
@pytest.mark.parametrize("act_number", [-1, 0, 8, 10**30])
def test_invalid_act_even_without_advertising(
    advertising: AdvertisingCampaign | None, act_number: int
) -> None:
    with pytest.raises(ValueError):
        calculate_marketing_scenario(act_number, MarketingScenario([], advertising))


@pytest.mark.parametrize("advertising", [None, AdvertisingCampaign("junior", 1, 0)])
@pytest.mark.parametrize("act_number", [False, True, 1.0, Decimal(1), "1", None])
def test_invalid_act_type(
    advertising: AdvertisingCampaign | None, act_number: object
) -> None:
    with pytest.raises(TypeError):
        calculate_marketing_scenario(act_number, MarketingScenario([], advertising))


@pytest.mark.parametrize("roll", [-1, 0, 21, 10**30])
def test_invalid_campaign_roll(roll: int) -> None:
    with pytest.raises(ValueError):
        AdvertisingCampaign("junior", roll, 0)


@pytest.mark.parametrize("field", ["roll", "advertising_clients"])
@pytest.mark.parametrize("value", [False, True, 1.0, Decimal(1), "1", None])
def test_invalid_campaign_integer_type(field: str, value: object) -> None:
    arguments = {"grade": "junior", "roll": 1, "advertising_clients": 0}
    arguments[field] = value
    with pytest.raises(TypeError):
        AdvertisingCampaign(**arguments)


def test_negative_advertising_clients() -> None:
    with pytest.raises(ValueError):
        AdvertisingCampaign("junior", 1, -1)


@pytest.mark.parametrize("grade", ["intern", "Junior", "", None, True, []])
def test_invalid_campaign_grade(grade: object) -> None:
    with pytest.raises(ValueError):
        AdvertisingCampaign(grade, 1, 0)


@pytest.mark.parametrize("missing_field", ["grade", "roll", "advertising_clients"])
def test_campaign_fields_are_required(missing_field: str) -> None:
    arguments = {"grade": "junior", "roll": 1, "advertising_clients": 0}
    del arguments[missing_field]
    with pytest.raises(TypeError):
        AdvertisingCampaign(**arguments)


@pytest.mark.parametrize(
    "advertising",
    [
        False,
        [],
        "junior",
        {"grade": "junior"},
        {"grade": "junior", "roll": 1, "advertising_clients": 0},
    ],
)
def test_advertising_must_be_a_typed_complete_campaign(advertising: object) -> None:
    with pytest.raises(TypeError):
        MarketingScenario([], advertising)


@pytest.mark.parametrize("grades", [None, "junior", {"junior"}, iter(["junior"])])
def test_invalid_seo_roster_type(grades: object) -> None:
    with pytest.raises(TypeError):
        MarketingScenario(grades)


@pytest.mark.parametrize("grade", ["intern", "Junior", "", None, True, []])
def test_invalid_seo_grade(grade: object) -> None:
    with pytest.raises(ValueError):
        MarketingScenario(["junior", grade])


def test_seo_roster_is_required() -> None:
    with pytest.raises(TypeError):
        MarketingScenario()


@pytest.mark.parametrize("scenario", [None, [], {}, {"seo_team_grades": []}])
def test_invalid_scenario_type(scenario: object) -> None:
    with pytest.raises(TypeError):
        calculate_marketing_scenario(1, scenario)
