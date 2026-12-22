"""Class sets: the behavior names, colours and keys of each kind of bird.

A label is a class code, as in the CSV files. The key that sets it is the code
itself, so the number on a button, the key and the file agree; codes 10-19 are
Shift+0 to Shift+9 (shown as ⇧0). A set may leave codes out (None), as the
spoonbill codes start at 1.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ClassSet:
    name: str
    names: tuple[str | None, ...]  # by code; None: no class with that code
    colors: tuple[str | None, ...]

    def key(self, code: int) -> str:
        """The keyboard key of a class code: the code; 10-19: Shift+0-9."""
        return str(code) if code < 10 else f"⇧{code - 10}"

    def is_class(self, code) -> bool:
        return (
            isinstance(code, int)
            and 0 <= code < len(self.names)
            and bool(self.names[code])
        )

    def label_name(self, code: int) -> str:
        return self.names[code] if self.is_class(code) else str(code)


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

# GOOSE_NAMES of bird-behavior scripts/data/prepare_brent_goose_starts.py
# (codes 0-9, the transition labels), and Sitting (10, a clean label); the
# colours are the ten of matplotlib's tab10, and a light brown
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
        "Sitting",  # 10: in the clean label set only (brent_goose_segments_v2.csv)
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
        "#c49c94",
    ),
)

# Lok et al. 2023 (behaviours.csv of the NIOZ data, codes 1-16) and beg (17),
# as bird-behavior scripts/data/prepare_spoonbill_data.py codes them
SPOONBILL = ClassSet(
    name="spoonbill",
    names=(
        None,
        "sit-rest",
        "stand-rest",
        "sit-preen",
        "stand-preen",
        "washing",
        "sit-alert",
        "stand-alert",
        "fly-flap",
        "fly-soar",
        "walk",
        "for-search",
        "for-handle",
        "for-intake",
        "stand-other",
        "stand-shake-feathers",
        "drink",
        "beg",
    ),
    colors=(
        None,
        "#1f77b4",
        "#aec7e8",
        "#2ca02c",
        "#98df8a",
        "#17becf",
        "#ff7f0e",
        "#ffbb78",
        "#d62728",
        "#ff9896",
        "#8c564b",
        "#e377c2",
        "#f7b6d2",
        "#9467bd",
        "#7f7f7f",
        "#c7c7c7",
        "#bcbd22",
        "#dbdb8d",
    ),
)

CLASS_SETS = {c.name: c for c in (GULL, GOOSE, SPOONBILL)}
