import string
from pathlib import Path

import pytest

PROMPTS = Path(__file__).parents[1] / "scripts" / "prompts"
FIELDS = {
    "implement": {"ticket", "attempt", "branch", "previous"},
    "review": {"pr", "ticket"},
    "review_pull": {"pr"},
    "critique": {"pr", "sha"},
    "triage": {"ticket", "title", "log1", "log2"},
    "persona": {"persona", "round", "sha"},
    "product_owner": {"round"},
    "reproduce": {"sha", "day"},
    "retro": {"status", "runs"},
    "maintain": {"branch"},
}


@pytest.mark.parametrize("name", sorted(FIELDS))
def test_prompt_placeholders_match_what_the_driver_passes(name: str) -> None:
    template = string.Template((PROMPTS / f"{name}.md").read_text())
    assert set(template.get_identifiers()) == FIELDS[name]


def test_every_prompt_is_covered() -> None:
    assert {p.stem for p in PROMPTS.glob("*.md")} == set(FIELDS)
