"""
interpreter.py  —  Aletheia interpretation engine
Reads aletheia_interpretation.json and a saved Clarity chart state,
and produces a structured interpretation.

Place this file in the same folder as main.py.
Set ALETHEIA_JSON_PATH to point at aletheia_interpretation.json.
"""

import json
import math
import os

# ── path to the interpretation database ──────────────────────────────────────
ALETHEIA_JSON_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "aletheia_interpretation.json")

# ── sign order (index 0 = Aries … 11 = Pisces) ───────────────────────────────
SIGN_ORDER = [
    "aries", "taurus", "gemini", "cancer", "leo", "virgo",
    "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces"
]

# ── longitude bands for world signs  (west-negative, east-positive) ──────────
WORLD_SIGN_BANDS = [
    ("aries",        -180, -150),
    ("taurus",       -150, -120),
    ("gemini",       -120,  -90),
    ("cancer",        -90,  -60),
    ("leo",           -60,  -30),
    ("virgo",         -30,    0),
    ("libra",           0,   30),
    ("scorpio",        30,   60),
    ("sagittarius",    60,   90),
    ("capricorn",      90,  120),
    ("aquarius",      120,  150),
    ("pisces",        150,  180),
]

# ── planets excluded from mind-shape / developmental-arc computations ─────────
EXCLUDED_PLANETS = {"earth", "pluto"}


class AletheiaInterpreter:

    def __init__(self, json_path: str = ALETHEIA_JSON_PATH):
        with open(json_path, "r", encoding="utf-8") as f:
            self.data = json.load(f)

    # ═══════════════════════════════════════════════════════════════════════════
    # World sign  (origin — where the person comes from)
    # ═══════════════════════════════════════════════════════════════════════════

    def world_sign_from_longitude(self, lon: float) -> str:
        """Return the Aletheia world sign name for a birth longitude."""
        # normalise to –180 … +180
        lon = ((lon + 180.0) % 360.0) - 180.0
        for sign, lo, hi in WORLD_SIGN_BANDS:
            if lo <= lon < hi:
                return sign
        return "pisces"   # catches exactly +180

    def _recover_longitude(self, earth_angle_deg: float) -> float:
        """
        Reverse-engineer birth longitude from the earth wheel angle.
        earth_angle = (360 – ((lon + 180) % 360)) % 360
        """
        return ((360.0 - earth_angle_deg) % 360.0) - 180.0

    # ═══════════════════════════════════════════════════════════════════════════
    # World sign house  (identity — who the person is)
    # ═══════════════════════════════════════════════════════════════════════════

    def world_sign_house(
        self,
        earth_canvas_angle: float,
        house_angles_deg: dict
    ) -> tuple:
        """
        Find which house (H1–H12) the birth longitude falls in at the
        moment of birth, giving the identity axis.

        Returns (house_number: int, house_sign: str, house_data: dict).
        """
        if not house_angles_deg:
            return None, None, {}

        # Build sorted list of (number, cusp_angle)
        cusps = sorted(
            [(int(k[1:]), float(v) % 360.0) for k, v in house_angles_deg.items()],
            key=lambda x: x[0]
        )

        ea = float(earth_canvas_angle) % 360.0

        # Houses go counterclockwise (decreasing angle) as time passes —
        # each house arc runs from cusp[i] counterclockwise to cusp[i+1].
        # Test: angular distance from start going counterclockwise to ea
        # must be less than the full arc size of that house.
        for i in range(12):
            h_num, start = cusps[i]
            _, end = cusps[(i + 1) % 12]

            arc_size = (start - end) % 360.0   # how wide this house is (CCW)
            dist     = (start - ea)  % 360.0   # CCW distance from start to ea

            if dist < arc_size:
                house_sign = SIGN_ORDER[h_num - 1]
                house_data = self.data.get("houses", {}).get(f"house_{h_num}", {})
                return h_num, house_sign, house_data

        # Fallback — assign to H1
        house_sign = SIGN_ORDER[0]
        house_data = self.data.get("houses", {}).get("house_1", {})
        return 1, house_sign, house_data

    # ═══════════════════════════════════════════════════════════════════════════
    # Declination chart
    # ═══════════════════════════════════════════════════════════════════════════

    # Zone key → human label used in output text
    ZONE_LABELS = {
        "mental_hemisphere": "Ruling the Mind",
        "motivation_band":   "Motivation Band",
        "physical_world":    "In the Physical World",
    }

    # Zone key → key used in per-planet JSON entries
    ZONE_TO_PLANET_KEY = {
        "mental_hemisphere": "ruling_mind",
        "motivation_band":   "motivation_band",
        "physical_world":    "physical_world",
    }

    def declination_zone(self, dec_deg: float, planet_name: str = None) -> dict:
        """
        Return the Aletheia declination interpretation for a planet.

        Zones:
          mental hemisphere  = dec > +5°
          motivation band    = –5° … +5°
          physical world     = dec < –5°

        Degree zones within the mental hemisphere:
          5–10°  naughty zone  (playful control)
          10–18° balanced
          18°+   rigid

        If planet_name is supplied, the per-planet description for that zone
        is loaded from declination_chart > planets > <planet> > <zone_key>.
        """
        abs_dec = abs(float(dec_deg))

        if abs_dec <= 5.0:
            zone = "motivation_band"
            degree_zone = None
        elif dec_deg > 0:
            zone = "mental_hemisphere"
            if abs_dec <= 10.0:
                degree_zone = "naughty_zone"
            elif abs_dec <= 18.0:
                degree_zone = "balanced"
            else:
                degree_zone = "rigid"
        else:
            zone = "physical_world"
            degree_zone = None

        # Generic zone text (overview description)
        dec_data = self.data.get("declination_chart", {})
        zone_text = dec_data.get("degree_zones", {}).get(zone, {})
        if not isinstance(zone_text, dict):
            zone_text = {}

        # Per-planet description for this zone
        planet_desc = ""
        if planet_name:
            pkey = planet_name.lower().strip()
            planet_entry = dec_data.get("planets", {}).get(pkey, {})
            zone_key = self.ZONE_TO_PLANET_KEY.get(zone, "")
            zone_entry = planet_entry.get(zone_key, {})
            if isinstance(zone_entry, dict):
                planet_desc = zone_entry.get("description", "")
            elif isinstance(zone_entry, str):
                planet_desc = zone_entry

        return {
            "zone": zone,
            "zone_label": self.ZONE_LABELS.get(zone, zone.replace("_", " ")),
            "declination_deg": round(float(dec_deg), 3),
            "abs_degrees": round(abs_dec, 3),
            "degree_zone": degree_zone,
            "description": zone_text.get("description", ""),
            "planet_description": planet_desc,
            "keywords": zone_text.get("keywords", ""),
        }

    # ═══════════════════════════════════════════════════════════════════════════
    # Segments and sticks  (personal architecture)
    # ═══════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _chain_group(items: list, max_gap: float = 30.0) -> list:
        """
        Same chain-grouping logic as renderer._group_angles.
        items: list of (name, angle_deg)  — angles already in 0..360
        Returns list of groups (each group is a list of (name, angle)).
        """
        if not items:
            return []

        items = sorted([(n, float(a) % 360.0) for n, a in items], key=lambda x: x[1])
        groups, cur = [], [items[0]]

        for n, a in items[1:]:
            if (a - cur[-1][1]) <= max_gap:
                cur.append((n, a))
            else:
                groups.append(cur)
                cur = [(n, a)]
        groups.append(cur)

        # Wrap-around merge
        if len(groups) >= 2:
            first_a = groups[0][0][1]
            last_a = groups[-1][-1][1]
            if (first_a + 360.0 - last_a) <= max_gap:
                groups[0] = groups[-1] + groups[0]
                groups.pop()

        return groups

    def segments_and_sticks(
        self,
        planet_angles_deg: dict,
        time_shift_deg: float
    ) -> dict:
        """
        Compute Aletheia personal architecture from planet wheel angles.

        Segments: groups of 2+ planets all within 30° of their neighbour.
        Sticks:   planets more than 30° from every other planet.
        These two counts are INDEPENDENT.
        """
        # Canvas angles for mind planets only
        mind = {
            p: (float(a) + float(time_shift_deg)) % 360.0
            for p, a in planet_angles_deg.items()
            if p not in EXCLUDED_PLANETS
        }

        items = list(mind.items())
        groups = self._chain_group(items)

        # Sticks: planets in solo groups
        sticks = [g[0][0] for g in groups if len(g) == 1]
        segments = [g for g in groups if len(g) > 1]

        stick_count = len(sticks)
        seg_count = len(segments)

        arch = self.data.get("personal_architecture", {})
        stick_type = arch.get("sticks", {}).get(str(stick_count), {})
        seg_type   = arch.get("segments", {}).get(str(seg_count), {})

        return {
            "segments": {
                "count": seg_count,
                "groups": [[n for n, _ in g] for g in segments],
                "name": seg_type.get("name", ""),
                "description": seg_type.get("description", ""),
            },
            "sticks": {
                "count": stick_count,
                "planets": sticks,
                "name": stick_type.get("name", ""),
                "description": stick_type.get("description", ""),
            },
        }

    # ═══════════════════════════════════════════════════════════════════════════
    # Developmental arc  (planet's position on the 84-degree arc)
    # ═══════════════════════════════════════════════════════════════════════════

    def developmental_arc_position(self, ra_deg: float) -> dict:
        """
        Map a planet's Right Ascension to a position on the 84-degree arc.

        84 degrees = 12 signs × 7 degrees each.
        RA 0–360° maps to arc 1–84:
            sign_index  = floor(RA / 30)         (0 = Aries … 11 = Pisces)
            deg_in_sign = RA % 30
            arc_degree  = sign_index * 7 + floor(deg_in_sign / 30 * 7) + 1
        """
        ra = float(ra_deg) % 360.0
        sign_index = int(ra / 30.0)
        deg_in_sign = ra % 30.0
        arc_position = sign_index * 7 + (deg_in_sign / 30.0) * 7
        arc_degree = max(1, min(84, int(arc_position) + 1))

        arc_data = self.data.get("developmental_arc", {}).get("degrees", {})
        entry = arc_data.get(str(arc_degree), {})

        return {
            "arc_degree": arc_degree,
            "zodiac_sign": SIGN_ORDER[sign_index],
            "degrees_into_sign": round(deg_in_sign, 2),
            "theme": entry.get("theme", ""),
            "description": entry.get("description", ""),
            "keywords": entry.get("keywords", ""),
        }

    # ═══════════════════════════════════════════════════════════════════════════
    # Planetary phases  (Mercury = mode of mind, Venus = values, Moon = emotion)
    # ═══════════════════════════════════════════════════════════════════════════

    def phase_interpretation(self, planet: str, sign: str) -> dict:
        """Return the Aletheia phase interpretation for Mercury, Venus, or Moon.
        JSON entries are plain strings — wrap them into a dict for uniform access."""
        phases = self.data.get("planetary_phases", {})
        planet_phases = phases.get(planet.lower(), {})
        entry = planet_phases.get(sign.lower(), "")
        if isinstance(entry, str):
            return {"description": entry, "keywords": ""}
        if isinstance(entry, dict):
            return entry
        return {}

    # ═══════════════════════════════════════════════════════════════════════════
    # Main entry point
    # ═══════════════════════════════════════════════════════════════════════════

    def interpret(self, chart_state: dict) -> dict:
        """
        Produce a full Aletheia interpretation from a saved chart state.

        chart_state is the dict saved by Clarity Engine (last_chart_state)
        with the addition of  "lat"  and  "lon"  keys.
        """
        result = {
            "display_date": chart_state.get("display_date", ""),
            "framework": "Aletheia",
        }

        # ── recover longitude ─────────────────────────────────────────────────
        lon = chart_state.get("lon")
        if lon is None:
            earth_angle = chart_state.get("planet_angles_deg", {}).get("earth", 0)
            lon = self._recover_longitude(earth_angle)
        lat = chart_state.get("lat", 0.0)

        # ── world sign (origin) ───────────────────────────────────────────────
        world_sign_name = self.world_sign_from_longitude(lon)
        world_sign_data = self.data.get("world_signs", {}).get(world_sign_name, {})
        result["world_sign"] = {
            "sign": world_sign_name,
            "axis": "origin",
            "keywords": world_sign_data.get("keywords", ""),
            "description": world_sign_data.get("description", ""),
        }

        # ── world sign house (identity) ───────────────────────────────────────
        earth_angle = chart_state.get("planet_angles_deg", {}).get("earth", 0)
        time_shift  = chart_state.get("zodiac_rotation_deg", 0.0)
        earth_canvas = (float(earth_angle) + float(time_shift)) % 360.0
        house_angles = chart_state.get("house_angles_deg", {})

        h_num, h_sign, h_data = self.world_sign_house(earth_canvas, house_angles)
        result["world_sign_house"] = {
            "house_number": h_num,
            "sign": h_sign,
            "axis": "identity",
            "keywords": h_data.get("keywords", ""),
            "description": h_data.get("description", ""),
            "full_description": h_data.get("full_description", ""),
        }

        # ── personal architecture (segments & sticks) ─────────────────────────
        planet_angles = chart_state.get("planet_angles_deg", {})
        result["personal_architecture"] = self.segments_and_sticks(
            planet_angles, time_shift
        )

        # ── declination chart ─────────────────────────────────────────────────
        declinations = chart_state.get("viewer_declination_deg", {})
        result["declination_chart"] = {
            planet: self.declination_zone(dec, planet_name=planet)
            for planet, dec in declinations.items()
            if planet not in EXCLUDED_PLANETS
        }

        # ── planetary phases ──────────────────────────────────────────────────
        phase_data = chart_state.get("phase_data", {})
        phase_interp = {}
        for planet in ("mercury", "venus", "moon"):
            if planet in phase_data:
                sign = phase_data[planet].get("sign", "").lower()
                if sign:
                    interp = self.phase_interpretation(planet, sign)
                    phase_interp[planet] = {
                        "sign": sign,
                        "mode": phase_data[planet].get("mode", ""),
                        "percent": phase_data[planet].get("percent", 0),
                        "keywords": interp.get("keywords", ""),
                        "description": interp.get("description", ""),
                    }
        result["planetary_phases"] = phase_interp

        # ── developmental arc ─────────────────────────────────────────────────
        ra_data = chart_state.get("planet_right_ascension_deg", {})
        result["developmental_arc"] = {
            planet: self.developmental_arc_position(ra)
            for planet, ra in ra_data.items()
            if planet not in EXCLUDED_PLANETS
        }

        return result


# ── convenience function ──────────────────────────────────────────────────────

def interpret_chart_file(chart_json_path: str, aletheia_json_path: str = ALETHEIA_JSON_PATH) -> dict:
    """
    Load a saved Clarity chart JSON and return its Aletheia interpretation.
    """
    with open(chart_json_path, "r", encoding="utf-8") as f:
        chart_state = json.load(f)
    interpreter = AletheiaInterpreter(aletheia_json_path)
    return interpreter.interpret(chart_state)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python interpreter.py <chart.json> [aletheia.json]")
        sys.exit(1)

    chart_path = sys.argv[1]
    aletheia_path = sys.argv[2] if len(sys.argv) > 2 else ALETHEIA_JSON_PATH

    result = interpret_chart_file(chart_path, aletheia_path)
    print(json.dumps(result, indent=2, ensure_ascii=False))
