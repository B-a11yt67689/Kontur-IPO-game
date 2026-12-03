"""SEO traffic before payment conversion for one act."""

from app.marketing_teams import MarketingGrade, validate_marketing_team_grades

# Holst, marketing: visitors per act for Junior, Middle and Senior SEO teams.
_VISITORS_PER_TEAM: dict[MarketingGrade, int] = {
    "junior": 300,
    "middle": 700,
    "senior": 1100,
}


def calculate_seo_clients(seo_team_grades: list[str] | tuple[str, ...]) -> int:
    """Sum pre-conversion visitors for the supplied SEO team roster."""
    grades = validate_marketing_team_grades(seo_team_grades)
    return sum(_VISITORS_PER_TEAM[grade] for grade in grades)
