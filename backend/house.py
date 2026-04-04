
import math
from dataclasses import dataclass
from datetime import date
from typing import Dict, List, Optional, Tuple


@dataclass
class SolarTimes:
    sunrise_hours: Optional[float]
    sunset_hours: Optional[float]
    solar_noon_hours: Optional[float]
    solar_midnight_hours: Optional[float]
    day_length_hours: Optional[float]
    night_length_hours: Optional[float]


class HouseSystem:
    """
    House system based on local sunrise and sunset.

    Geometry assumptions:
    - Your wheel angles are:
        0°   = left
        90°  = down
        180° = right
        270° = up
    - Solar noon (midday) is always forced to 270° (straight up)
    - Solar midnight is therefore always 90° (straight down)

    House model used here:
    - House 1 cusp = sunrise
    - House 7 cusp = sunset
    - Day arc (sunrise -> sunset) split into 6 equal houses
    - Night arc (sunset -> next sunrise) split into 6 equal houses

    If your preferred numbering is different, keep the angles and remap the labels.
    """

    def __init__(self, zenith_deg: float = 90.833):
        self.zenith_deg = zenith_deg

    # -----------------------------
    # Solar calculations (NOAA-style)
    # -----------------------------
    @staticmethod
    def _day_of_year(y: int, m: int, d: int) -> int:
        return date(y, m, d).timetuple().tm_yday

    def _fractional_year_rad(self, y: int, m: int, d: int) -> float:
        n = self._day_of_year(y, m, d)
        return 2.0 * math.pi / 365.0 * (n - 1)

    @staticmethod
    def _equation_of_time_minutes(gamma: float) -> float:
        return 229.18 * (
            0.000075
            + 0.001868 * math.cos(gamma)
            - 0.032077 * math.sin(gamma)
            - 0.014615 * math.cos(2 * gamma)
            - 0.040849 * math.sin(2 * gamma)
        )

    @staticmethod
    def _solar_declination_rad(gamma: float) -> float:
        return (
            0.006918
            - 0.399912 * math.cos(gamma)
            + 0.070257 * math.sin(gamma)
            - 0.006758 * math.cos(2 * gamma)
            + 0.000907 * math.sin(2 * gamma)
            - 0.002697 * math.cos(3 * gamma)
            + 0.00148 * math.sin(3 * gamma)
        )

    def _sunrise_sunset_utc_minutes(
        self,
        latitude_deg: float,
        longitude_deg: float,
        y: int,
        m: int,
        d: int,
    ) -> Tuple[Optional[float], Optional[float]]:
        """
        longitude_deg: positive east, negative west
        returns sunrise_utc_min, sunset_utc_min
        """
        gamma = self._fractional_year_rad(y, m, d)
        eqtime = self._equation_of_time_minutes(gamma)
        decl = self._solar_declination_rad(gamma)

        if latitude_deg < 0:
            decl = -decl

        lat = math.radians(latitude_deg)
        zenith = math.radians(self.zenith_deg)

        cos_ha = (
            math.cos(zenith) / (math.cos(lat) * math.cos(decl))
            - math.tan(lat) * math.tan(decl)
        )

        # Polar cases
        if cos_ha < -1.0:
            return None, None   # sun above horizon all day
        if cos_ha > 1.0:
            return None, None   # sun below horizon all day

        ha_deg = math.degrees(math.acos(cos_ha))

        sunrise_utc = 720.0 - 4.0 * (longitude_deg + ha_deg) - eqtime
        sunset_utc = 720.0 - 4.0 * (longitude_deg - ha_deg) - eqtime
        return sunrise_utc, sunset_utc

    @staticmethod
    def _minutes_to_local_hours(minutes_utc: Optional[float], tz_offset_hours: float) -> Optional[float]:
        if minutes_utc is None:
            return None
        local_minutes = (minutes_utc + tz_offset_hours * 60.0) % 1440.0
        return local_minutes / 60.0

    @staticmethod
    def _wrap24(hours: float) -> float:
        return hours % 24.0

    @staticmethod
    def _forward_diff_hours(start_h: float, end_h: float) -> float:
        return (end_h - start_h) % 24.0

    # -----------------------------
    # Public solar-time API
    # -----------------------------
    def get_solar_times(
        self,
        y: int,
        m: int,
        d: int,
        latitude_deg: float,
        longitude_deg: float,
        tz_offset_hours: float,
    ) -> SolarTimes:
        sunrise_utc, sunset_utc = self._sunrise_sunset_utc_minutes(
            latitude_deg, longitude_deg, y, m, d
        )

        sunrise_h = self._minutes_to_local_hours(sunrise_utc, tz_offset_hours)
        sunset_h = self._minutes_to_local_hours(sunset_utc, tz_offset_hours)

        if sunrise_h is None or sunset_h is None:
            return SolarTimes(None, None, None, None, None, None)

        day_len = self._forward_diff_hours(sunrise_h, sunset_h)
        night_len = 24.0 - day_len

        solar_noon = self._wrap24(sunrise_h + day_len / 2.0)
        solar_midnight = self._wrap24(solar_noon + 12.0)

        return SolarTimes(
            sunrise_hours=sunrise_h,
            sunset_hours=sunset_h,
            solar_noon_hours=solar_noon,
            solar_midnight_hours=solar_midnight,
            day_length_hours=day_len,
            night_length_hours=night_len,
        )

    # -----------------------------
    # Time -> your wheel angle
    # -----------------------------
    @staticmethod
    def _clock_hours_to_raw_angle(local_hours: float) -> float:
        """
        Raw 24h clock mapping in your wheel system:
        00:00 -> 90°  (down)
        06:00 -> 0°   (left)
        12:00 -> 270° (up)
        18:00 -> 180° (right)

        This is BEFORE rotating to force solar noon to the top.
        """
        return (90.0 - 15.0 * local_hours) % 360.0

    def _rotation_to_put_solar_noon_up(self, solar_noon_hours: float) -> float:
        raw_noon = self._clock_hours_to_raw_angle(solar_noon_hours)
        return (270.0 - raw_noon) % 360.0

    def time_to_house_angle(self, local_hours: float, solar_noon_hours: float) -> float:
        raw = self._clock_hours_to_raw_angle(local_hours)
        rot = self._rotation_to_put_solar_noon_up(solar_noon_hours)
        return (raw + rot) % 360.0

    # -----------------------------
    # House cusp times / angles
    # -----------------------------
    def get_house_cusp_times(
        self,
        y: int,
        m: int,
        d: int,
        latitude_deg: float,
        longitude_deg: float,
        tz_offset_hours: float,
    ) -> Optional[Dict[str, float]]:
        """
        Returns cusp times in local clock hours.

        H1 starts at sunrise.
        H7 starts at sunset.
        """
        st = self.get_solar_times(y, m, d, latitude_deg, longitude_deg, tz_offset_hours)
        if st.sunrise_hours is None or st.sunset_hours is None:
            return None

        sunrise = st.sunrise_hours
        sunset = st.sunset_hours
        day_len = st.day_length_hours
        night_len = st.night_length_hours

        assert day_len is not None and night_len is not None

        day_step = day_len / 6.0
        night_step = night_len / 6.0

        cusp_times: Dict[str, float] = {}

        # Houses 1..6 across the day arc
        for i in range(6):
            cusp_times[f"H{i+1}"] = self._wrap24(sunrise + i * day_step)

        # Houses 7..12 across the night arc
        for i in range(6):
            cusp_times[f"H{i+7}"] = self._wrap24(sunset + i * night_step)

        return cusp_times

    def get_house_cusp_angles(
        self,
        y: int,
        m: int,
        d: int,
        latitude_deg: float,
        longitude_deg: float,
        tz_offset_hours: float,
    ) -> Optional[Dict[str, float]]:
        """
        Returns cusp angles in your wheel system.
        """
        st = self.get_solar_times(y, m, d, latitude_deg, longitude_deg, tz_offset_hours)
        cusp_times = self.get_house_cusp_times(
            y, m, d, latitude_deg, longitude_deg, tz_offset_hours
        )
        if st.solar_noon_hours is None or cusp_times is None:
            return None

        solar_noon = st.solar_noon_hours
        cusp_angles: Dict[str, float] = {}

        for house_name, t in cusp_times.items():
            cusp_angles[house_name] = self.time_to_house_angle(t, solar_noon)

        return cusp_angles

    def get_anchor_angles(
        self,
        y: int,
        m: int,
        d: int,
        latitude_deg: float,
        longitude_deg: float,
        tz_offset_hours: float,
    ) -> Optional[Dict[str, float]]:
        """
        Handy for debugging:
        sunrise, sunset, solar_noon, solar_midnight.
        """
        st = self.get_solar_times(y, m, d, latitude_deg, longitude_deg, tz_offset_hours)
        if st.solar_noon_hours is None or st.solar_midnight_hours is None:
            return None

        anchors = {
            "sunrise": st.sunrise_hours,
            "sunset": st.sunset_hours,
            "solar_noon": st.solar_noon_hours,
            "solar_midnight": st.solar_midnight_hours,
        }

        return {
            name: self.time_to_house_angle(t, st.solar_noon_hours)
            for name, t in anchors.items()
            if t is not None
        }

    # -----------------------------
    # Renderer helper
    # -----------------------------
    @staticmethod
    def draw_house_lines(
        canvas,
        cx: float,
        cy: float,
        polar_xy_func,
        house_angles_deg: Dict[str, float],
        r_inner: float,
        r_outer: float,
        color: str = "#888888",
        width: int = 2,
        tag: str = "houses",
    ) -> None:
        """
        Draw 12 radial house lines.
        """
        for _, ang in house_angles_deg.items():
            x0, y0 = polar_xy_func(cx, cy, r_inner, ang)
            x1, y1 = polar_xy_func(cx, cy, r_outer, ang)
            canvas.create_line(
                x0, y0, x1, y1,
                fill=color,
                width=width,
                tags=("chart", tag)
            )