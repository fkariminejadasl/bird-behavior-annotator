"""Class sets: the behavior names, colours and keys of each kind of bird.

A label is a class code, 0 to 9. The key that sets it is code + 1, and 0 for
code 9, so the keys run 1, 2, ..., 9, 0 along the row of buttons.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ClassSet:
    name: str
    names: tuple[str, ...]
    colors: tuple[str, ...]

    def key(self, code: int) -> str:
        """The keyboard key of a class code: 1-9, then 0."""
        return str((code + 1) % 10)

    def label_name(self, code: int) -> str:
        if 0 <= code < len(self.names):
            return self.names[code]
        return str(code)


# The gull classes and colours of birdapp (bird-behavior-map)
GULL = ClassSet(
    name="gull",
    names=(
        "Flap",
        "ExFlap",
        "Soar",
        "Boat",
        "Float",
        "SitStand",
        "TerLoco",
        "Other",
        "Manouvre",
        "Pecking",
    ),
    colors=(
        "#1f77b4",
        "#aec7e8",
        "#ff7f0e",
        "#ffbb78",
        "#2ca02c",
        "#98df8a",
        "#d62728",
        "#7f7f7f",
        "#9467bd",
        "#c5b0d5",
    ),
)

# GOOSE_NAMES of bird-behavior scripts/data/prepare_brent_goose_starts.py;
# the colours are the ten of matplotlib's tab10
GOOSE = ClassSet(
    name="goose",
    names=(
        "Alert",
        "Antagonistic behaviour",
        "Drinking",
        "Flying",
        "Foraging (sitting)",
        "Foraging (standing/walking)",
        "Grooming",
        "Resting",
        "Swimming",
        "Walking",
    ),
    colors=(
        "#1f77b4",
        "#ff7f0e",
        "#2ca02c",
        "#d62728",
        "#9467bd",
        "#8c564b",
        "#e377c2",
        "#7f7f7f",
        "#bcbd22",
        "#17becf",
    ),
)

CLASS_SETS = {c.name: c for c in (GULL, GOOSE)}
