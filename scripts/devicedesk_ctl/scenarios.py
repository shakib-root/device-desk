from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    description: str
    steps: tuple[tuple[str, ...], ...]


SCENARIOS = {
    "empty": Scenario(
        name="empty",
        description="A fresh database: every Space free, no Bookings, no Blocks.",
        steps=(),
    ),
}


def scenario_names() -> list[str]:
    return sorted(SCENARIOS)
