"""Floor stacks per house type for G ... G+5 (program ids by level, ground first)."""
from __future__ import annotations


def stack(house_type: str, storeys: int, big: bool = False) -> list[str]:
    g = "3BHK" if big else "2BHK"
    if house_type == "independent":
        return [g] + ["U-LOUNGE2"] * (storeys - 1)
    if house_type == "duplex":
        return [g, "U-LOUNGE2"] + ["U-1BED"] * max(0, storeys - 2)  # (storeys != 2: an incompatible request)
    if house_type == "triplex":
        return ["3BHK", "U-LOUNGE2", "U-1BED"][:storeys] + ["U-1BED"] * max(0, storeys - 3)
    if house_type == "stilt":
        return ["STILT-EMPTY"] + ([g] + ["U-LOUNGE2"] * (storeys - 2) if storeys > 1 else [])
    if house_type == "flats_per_floor":
        cycle = ["2BHK", "1BHK", "3BHK"] if big else ["2BHK", "1BHK"]
        return [cycle[i % len(cycle)] for i in range(storeys)]
    if house_type == "twin":
        return ["2BHK"] + ["U-LOUNGE2"] * (storeys - 1)
    if house_type == "apartment":
        return ["2BHK"]  # one flat's rooms; the storeys come from building.floors
    raise KeyError(house_type)


STOREYS = {  # the storey counts each type is tested with (incompatible ones included on purpose)
    "independent": [1, 2, 3, 4, 5],
    "duplex": [2],
    "triplex": [3],
    "stilt": [2, 3, 4, 5],
    "flats_per_floor": [2, 3, 4, 5],
    "twin": [1, 2],
    "apartment": [2, 3, 4, 5],
}
