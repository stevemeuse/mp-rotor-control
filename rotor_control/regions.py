"""Regional map views. Add an entry here to get a new View menu item."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Region:
    key: str
    title: str
    lon_min: float
    lon_max: float
    lat_min: float
    lat_max: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.lat_min + self.lat_max) / 2.0, (self.lon_min + self.lon_max) / 2.0


REGIONS: list[Region] = [
    Region("north_america", "North America", -168.0, -52.0, 14.0, 72.0),
    Region("western_europe", "Western Europe", -12.0, 26.0, 34.0, 62.0),
]
