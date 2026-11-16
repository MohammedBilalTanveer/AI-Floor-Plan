"""Sun path: where the sun is (NOAA solar-position formulas) and what that means for the windows of a plan.

No dependency: the formulas are those of NOAA's "General Solar Position Calculations". Times are Indian Standard Time
(UTC+5:30), whatever the server's or the browser's time zone. The brief carries no location, so the default is
central India (17.4 N, 78.5 E); the explanation of the score says so.

The rating is information for the person choosing between plans (it is shown beside the score, with a zero weight in
the total): morning sun in bedrooms and the kitchen, some sun hours in living rooms, and a loss for west windows that
take the June afternoon sun (heat). It is not a thermal simulation: no shading, no overhangs, no neighbours.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache

DEFAULT_LATITUDE = 17.4
DEFAULT_LONGITUDE = 78.5
IST_OFFSET_H = 5.5
DATES = (("21 Mar", 3, 21), ("21 Jun", 6, 21), ("21 Dec", 12, 21))
YEAR = 2026
FACING_HALF_ANGLE = 80.0  # the sun is "in front of" a wall when within this many degrees of its outward normal
MIN_ALTITUDE = 5.0
NORMAL_AZIMUTH = {"north": 0.0, "east": 90.0, "south": 180.0, "west": 270.0}
MORNING = (6.0, 10.0)  # IST hours
AFTERNOON_FROM = 14.0  # IST hour after which a west window takes the heat
STEP_H = 0.25
MORNING_FULL_H = 3.0  # hours of morning sun that earn full credit (bedroom, kitchen)
DAYLIGHT_FULL_H = 3.0  # hours of sun in front of the wall that earn full credit (other habitable rooms)
HEAT_FULL_H = 3.0  # hours of June afternoon sun on a west window that cost all of the heat credit
BENEFIT_SHARE = 0.65


def _julian_day(year: int, month: int, day: int, ut_hours: float) -> float:
    if month <= 2:
        year, month = year - 1, month + 12
    a = year // 100
    b = 2 - a + a // 4
    return math.floor(365.25 * (year + 4716)) + math.floor(30.6001 * (month + 1)) + day + b - 1524.5 + ut_hours / 24.0


def solar_position(latitude: float, longitude: float, when: datetime) -> tuple[float, float]:
    """(azimuth, altitude) in degrees of the sun for a place and an Indian Standard Time ``when`` (naive datetime).
    Azimuth runs clockwise from north (0 north, 90 east, 180 south, 270 west); altitude is above the horizon
    (no refraction)."""
    local_h = when.hour + when.minute / 60 + when.second / 3600
    ut_h = local_h - IST_OFFSET_H
    jd = _julian_day(when.year, when.month, when.day, 0.0) + ut_h / 24.0  # day number at 0h UT, then the time of day
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    c = (math.sin(mr) * (1.914602 - t * (0.004817 + 0.000014 * t)) + math.sin(2 * mr) * (0.019993 - 0.000101 * t)
         + math.sin(3 * mr) * 0.000289)
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    obliq = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    obliq += 0.00256 * math.cos(math.radians(omega))
    decl = math.asin(math.sin(math.radians(obliq)) * math.sin(math.radians(app_long)))
    y = math.tan(math.radians(obliq) / 2) ** 2
    l0r = math.radians(l0)
    eq_time = 4 * math.degrees(y * math.sin(2 * l0r) - 2 * e * math.sin(mr) + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
                               - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * mr))  # minutes
    true_solar_min = (local_h * 60 + eq_time + 4 * longitude - 60 * IST_OFFSET_H) % 1440
    ha = true_solar_min / 4 - 180
    if ha < -180:
        ha += 360
    lat = math.radians(latitude)
    har = math.radians(ha)
    cos_zen = math.sin(lat) * math.sin(decl) + math.cos(lat) * math.cos(decl) * math.cos(har)
    zen = math.acos(max(-1.0, min(1.0, cos_zen)))
    sin_zen = math.sin(zen)
    if sin_zen < 1e-9:
        return 180.0, 90.0
    cos_az = (math.sin(lat) * cos_zen - math.sin(decl)) / (math.cos(lat) * sin_zen)
    az = math.degrees(math.acos(max(-1.0, min(1.0, cos_az))))
    az = (az + 180) % 360 if ha > 0 else (540 - az) % 360
    return az, 90.0 - math.degrees(zen)


def _angle_gap(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


@dataclass(frozen=True)
class Exposure:
    """Hours of sun in front of a wall, per day (21 Mar, 21 Jun, 21 Dec): in total, in the morning window and after 14 h."""
    total: tuple[float, float, float]
    morning: tuple[float, float, float]
    afternoon: tuple[float, float, float]

    @property
    def mean_total(self) -> float:
        return sum(self.total) / 3

    @property
    def mean_morning(self) -> float:
        """Morning sun hours on the equinox and in December: the pleasant sun. June's is not counted as a gain
        (the June sun stands north of the zenith at this latitude and also strikes north walls)."""
        return (self.morning[0] + self.morning[2]) / 2

    @property
    def june_afternoon(self) -> float:
        return self.afternoon[1]


@lru_cache(maxsize=64)
def wall_exposure(direction: str, latitude: float = DEFAULT_LATITUDE, longitude: float = DEFAULT_LONGITUDE) -> Exposure:
    """The sun hours of a wall whose outward normal points ``direction`` (north / east / south / west): the sun is in front
    of it when within 80 degrees of the normal and more than 5 degrees above the horizon."""
    normal = NORMAL_AZIMUTH[direction]
    tot, morn, aft = [], [], []
    for _, month, day in DATES:
        d = date(YEAR, month, day)
        t_all = t_morn = t_aft = 0.0
        steps = int(round((20.0 - 5.0) / STEP_H))
        for i in range(steps):
            h = 5.0 + (i + 0.5) * STEP_H  # the middle of each quarter hour
            az, alt = solar_position(latitude, longitude, datetime(d.year, d.month, d.day, int(h), int(round((h % 1) * 60))))
            if alt <= MIN_ALTITUDE or _angle_gap(az, normal) > FACING_HALF_ANGLE:
                continue
            t_all += STEP_H
            if MORNING[0] <= h < MORNING[1]:
                t_morn += STEP_H
            if h >= AFTERNOON_FROM:
                t_aft += STEP_H
        tot.append(t_all)
        morn.append(t_morn)
        aft.append(t_aft)
    return Exposure(tuple(tot), tuple(morn), tuple(aft))  # type: ignore[arg-type]


MORNING_ROOMS = frozenset({"bedroom", "kitchen"})
SUN_ROOMS = frozenset({"bedroom", "kitchen", "living", "dining", "family_lounge", "study"})


def room_sun(room_type: str, directions: list[str], latitude: float = DEFAULT_LATITUDE,
             longitude: float = DEFAULT_LONGITUDE) -> tuple[float, str]:
    """(0..100, short reason) for a room with windows on the given walls. Benefit: morning sun (bedroom, kitchen) or
    some sun hours (the other rooms), the best of its windows; heat: the June afternoon sun on its west window."""
    ex = {d: wall_exposure(d, latitude, longitude) for d in set(directions)}
    if room_type in MORNING_ROOMS:
        benefit = max(min(1.0, e.mean_morning / MORNING_FULL_H) for e in ex.values())
        best = max(ex, key=lambda d: ex[d].mean_morning)
        gain = f"{ex[best].mean_morning:.1f} h of morning sun ({best} window)"
    else:
        benefit = max(min(1.0, e.mean_total / DAYLIGHT_FULL_H) for e in ex.values())
        best = max(ex, key=lambda d: ex[d].mean_total)
        gain = f"{ex[best].mean_total:.1f} h of sun a day ({best} window)"
    heat = min(1.0, ex["west"].june_afternoon / HEAT_FULL_H) if "west" in ex else 0.0
    score = 100 * (BENEFIT_SHARE * benefit + (1 - BENEFIT_SHARE) * (1 - heat))
    how = gain + (f", {ex['west'].june_afternoon:.1f} h of June afternoon sun on the west window" if heat > 0 else "")
    return score, how
