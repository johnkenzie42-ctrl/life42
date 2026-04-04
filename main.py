import tkinter as tk
from tkinter import messagebox, simpledialog, filedialog

from ephemeris import Ephemeris
from map_picker import MapView
import os
import json
from datetime import datetime

from PIL import ImageGrab

from assets import Assets
from renderer import ChartRenderer
from house import HouseSystem
from interpreter import AletheiaInterpreter

# Path to aletheia_interpretation.json — adjust if stored elsewhere
ALETHEIA_JSON_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "aletheia_interpretation.json")

# Path to local config file (stores API key etc.)
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "aletheia_config.json")

EPH_PATH = "EPH.bin"  # put EPH.bin next to main.py OR change to full path

planets = [
    "sun",
    "mercury",
    "venus",
    "earth",
    "moon",
    "mars",
    "jupiter",
    "saturn",
    "uranus",
    "neptune",
    "pluto"
]


class MainApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Clarity (Engine)")
        self.geometry("1200x750")
        self.House_System = HouseSystem()

        base_dir = os.path.dirname(os.path.abspath(__file__))
        glyphs_dir = os.path.join(base_dir, "glyphs")

        self.assets = Assets(base_dir=glyphs_dir)

        self.glyph_size = 24
        self.glyphs = {}

        for planet in planets:
            filename = f"{planet}.png"
            self.glyphs[planet] = self.assets.photo(
                filename,
                self.glyph_size,
                self.glyph_size
            )

        self.renderer = ChartRenderer(
            assets=self.assets,
            glyphs=self.glyphs,
            wheel_filename="zodiac_wheel.png",
            glyph_size=self.glyph_size
        )

        # ---- Always-alive ephemeris ----
        try:
            self.eph = Ephemeris(EPH_PATH)
        except Exception as e:
            messagebox.showerror(
                "Ephemeris load failed",
                f"Could not open ephemeris file:\n\n{EPH_PATH}\n\nError:\n{e}",
            )
            raise

        # ---- Aletheia interpreter ----
        try:
            self.interpreter = AletheiaInterpreter(ALETHEIA_JSON_PATH)
        except Exception as e:
            messagebox.showwarning(
                "Aletheia JSON not found",
                f"Could not load aletheia_interpretation.json.\n"
                f"Interpretation will not be available.\n\n{e}"
            )
            self.interpreter = None

        # ---- State (engine inputs) ----
        self.seek_day = 0          # wrapped day index
        self.seconds_in_day = 0    # 0..86399
        self.lat = 0.0
        self.lon = 0.0
        self.tz_offset_hours = 0.0  # UTC offset entered by user

        # ---- Last computed deterministic state (for saving) ----
        self.last_chart_state = {}

        # ---- UI variables (left panel) ----
        self.var_date = tk.StringVar(value="----")
        self.var_time = tk.StringVar(value="00:00")
        self.var_utc_offset = tk.StringVar(value="0.0")
        self.var_lat = tk.StringVar(value="0.0")
        self.var_lon = tk.StringVar(value="0.0")

        # ---- Layout: 3 columns (left / canvas / right) ----
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)

        self.left = tk.Frame(self, padx=8, pady=8)
        self.center = tk.Frame(self, padx=8, pady=8)

        self.left.grid(row=0, column=0, sticky="nsew")
        self.center.grid(row=0, column=1, sticky="nsew")

        # Center holds ONE resizable canvas
        self.center.grid_rowconfigure(0, weight=1)
        self.center.grid_columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(self.center, highlightthickness=0, bg="white")
        self.canvas.grid(row=0, column=0, sticky="nsew")

        # Debounced redraw on resize
        self._resize_job = None
        self.canvas.bind("<Configure>", self._on_canvas_resize)

        # ---- Build panels ----
        self._build_left_panel()

        # Helpful shortcuts
        self.bind("<Escape>", lambda _e: self._on_close())
        self.bind("<Control-r>", lambda _e: self.rerun())
        self.bind("<Control-Return>", lambda _e: self.rerun())
        self.bind("<Control-s>", lambda _e: self.save_chart())

        # Initial draw
        self.rerun()

        # Clean shutdown
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_left_panel(self):
        for r in range(40):
            self.left.grid_rowconfigure(r, weight=0)
        self.left.grid_columnconfigure(0, weight=0)
        self.left.grid_columnconfigure(1, weight=1)

        row = 0

        tk.Label(self.left, text="DATE").grid(row=row, column=0, sticky="w")
        e_date = tk.Entry(self.left, textvariable=self.var_date)
        e_date.grid(row=row, column=1, sticky="ew")
        e_date.configure(state="readonly")
        row += 1

        tk.Label(self.left, text="TIME").grid(row=row, column=0, sticky="w")
        e_time = tk.Entry(self.left, textvariable=self.var_time)
        e_time.grid(row=row, column=1, sticky="ew")
        e_time.bind("<Return>", lambda _e: self._apply_time_from_ui())
        row += 1

        tk.Label(self.left, text="TIME STEP").grid(row=row, column=0, sticky="w")
        box = tk.Frame(self.left)
        box.grid(row=row, column=1, sticky="ew")
        for c in range(4):
            box.grid_columnconfigure(c, weight=1)

        tk.Button(box, text="-60m", command=lambda: self._step_time(-3600)).grid(row=0, column=0, sticky="ew")
        tk.Button(box, text="-5m", command=lambda: self._step_time(-300)).grid(row=0, column=1, sticky="ew")
        tk.Button(box, text="+5m", command=lambda: self._step_time(+300)).grid(row=0, column=2, sticky="ew")
        tk.Button(box, text="+60m", command=lambda: self._step_time(+3600)).grid(row=0, column=3, sticky="ew")
        row += 1

        tk.Label(self.left, text="UTC OFFSET").grid(row=row, column=0, sticky="w")
        e_utc = tk.Entry(self.left, textvariable=self.var_utc_offset)
        e_utc.grid(row=row, column=1, sticky="ew")
        e_utc.bind("<Return>", lambda _e: self._apply_utc_offset_from_ui())
        row += 1

        tk.Label(self.left, text="LAT").grid(row=row, column=0, sticky="w")
        e_lat = tk.Entry(self.left, textvariable=self.var_lat)
        e_lat.grid(row=row, column=1, sticky="ew")
        e_lat.bind("<Return>", lambda _e: self._apply_latlon_from_ui())
        row += 1

        tk.Label(self.left, text="LON").grid(row=row, column=0, sticky="w")
        e_lon = tk.Entry(self.left, textvariable=self.var_lon)
        e_lon.grid(row=row, column=1, sticky="ew")
        e_lon.bind("<Return>", lambda _e: self._apply_latlon_from_ui())
        row += 1

        tk.Button(self.left, text="MAP...", command=self._open_map_picker).grid(
            row=row, column=0, columnspan=2, sticky="ew", pady=(6, 10)
        )
        row += 1

        tk.Label(self.left, text="STEP DAYS").grid(row=row, column=0, sticky="w")
        row += 1

        self._step_row(row, "Day", -1, +1)
        row += 1
        self._step_row(row, "Month", -30, +30)
        row += 1
        self._step_row(row, "Year", -365, +365)
        row += 1
        self._step_row(row, "Dec", -3650, +3650)
        row += 1

        tk.Button(self.left, text="SAVE...", command=self.save_chart).grid(
            row=row, column=0, columnspan=2, sticky="ew", pady=(12, 0)
        )
        row += 1

        tk.Button(self.left, text="INTERPRET...", command=self.save_interpretation).grid(
            row=row, column=0, columnspan=2, sticky="ew", pady=(4, 0)
        )
        row += 1

        tk.Button(self.left, text="AI KEY...", command=self.set_api_key).grid(
            row=row, column=0, columnspan=2, sticky="ew", pady=(4, 0)
        )

    def _step_row(self, row, label, neg, pos):
        tk.Label(self.left, text=label).grid(row=row, column=0, sticky="w")
        box = tk.Frame(self.left)
        box.grid(row=row, column=1, sticky="ew")
        box.grid_columnconfigure(0, weight=1)
        box.grid_columnconfigure(1, weight=1)
        tk.Button(box, text="-", command=lambda: self._step_days(neg)).grid(row=0, column=0, sticky="ew")
        tk.Button(box, text="+", command=lambda: self._step_days(pos)).grid(row=0, column=1, sticky="ew")

    # ----------------------
    # Actions / state updates
    # ----------------------

    def _step_days(self, delta_days: int):
        self.seek_day = (self.seek_day + int(delta_days)) % self.eph.n_days
        self.rerun()

    def _step_time(self, delta_seconds: int):
        self.seconds_in_day = (int(self.seconds_in_day) + int(delta_seconds)) % 86400
        self.var_time.set(self._seconds_to_hhmm(self.seconds_in_day))
        self.rerun()

    def _apply_time_from_ui(self):
        try:
            s = self.var_time.get().strip()
            hh, mm = s.split(":")
            hh = int(hh)
            mm = int(mm)
            hh = max(0, min(23, hh))
            mm = max(0, min(59, mm))
            self.seconds_in_day = hh * 3600 + mm * 60
            self.var_time.set(f"{hh:02d}:{mm:02d}")
        except Exception:
            self.var_time.set(self._seconds_to_hhmm(self.seconds_in_day))
        self.rerun()

    def _apply_utc_offset_from_ui(self):
        try:
            offset = float(self.var_utc_offset.get().strip())
            offset = max(-14.0, min(14.0, offset))
            self.tz_offset_hours = offset
            self.var_utc_offset.set(f"{offset:g}")
        except Exception:
            self.var_utc_offset.set(f"{self.tz_offset_hours:g}")
        self.rerun()

    def _apply_latlon_from_ui(self):
        try:
            lat = float(self.var_lat.get().strip())
            lon = float(self.var_lon.get().strip())
            lat = max(-90.0, min(90.0, lat))
            lon = max(-180.0, min(180.0, lon))
            self.lat, self.lon = lat, lon
            self.var_lat.set(f"{lat:.4f}")
            self.var_lon.set(f"{lon:.4f}")
        except Exception:
            self.var_lat.set(f"{self.lat:.4f}")
            self.var_lon.set(f"{self.lon:.4f}")
        self.rerun()

    def _open_map_picker(self):
        picker = MapView(self)
        self.wait_window(picker)

        lat = getattr(picker, "lat", None)
        lon = getattr(picker, "lon", None)
        if lat is None or lon is None:
            return

        self.lat = float(lat)
        self.lon = float(lon)
        self.var_lat.set(f"{self.lat:.4f}")
        self.var_lon.set(f"{self.lon:.4f}")
        self.rerun()

    # ----------------------
    # Phase text helpers
    # ----------------------

    @staticmethod
    def _phase_to_text(percent: float, waxing: bool):
        percent = max(0.0, min(100.0, float(percent)))
        percent_per_sign = 100.0 / 6.0

        if waxing:
            signs = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo"]

            if percent >= 100.0:
                return "Waxing", "Virgo", 30.0

            sign_index = int(percent // percent_per_sign)
            sign = signs[sign_index]
            percent_into_sign = percent - (sign_index * percent_per_sign)
            deg_in_sign = (percent_into_sign / percent_per_sign) * 30.0
            return "Waxing", sign, deg_in_sign

        else:
            signs = ["Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]

            if percent <= 0.0:
                return "Waning", "Pisces", 0.0

            progress = 100.0 - percent
            if progress >= 100.0:
                progress = 99.999999

            sign_index = int(progress // percent_per_sign)
            sign = signs[sign_index]
            percent_into_sign = progress - (sign_index * percent_per_sign)
            deg_in_sign = (percent_into_sign / percent_per_sign) * 30.0
            return "Waning", sign, deg_in_sign

    def _draw_phase_block(self, x, y, name, percent, waxing, include_sign=True):
        mode, sign, deg_in_sign = self._phase_to_text(percent, waxing)

        lines = [
            name.upper(),
            mode,
            f"{float(percent):.1f}%"
        ]

        if include_sign:
            lines.append(f"{sign} {deg_in_sign:.1f}°")

        for i, line in enumerate(lines):
            self.canvas.create_text(
                x,
                y + (i * 20),
                text=line,
                anchor="n",
                justify="center",
                font=("Arial", 11),
                tags=("chart", "phase_text")
            )

    # ----------------------
    # Save helpers
    # ----------------------

    def _build_save_state(self):
        return dict(self.last_chart_state)

    def _save_canvas_png(self, png_path):
        
        self.update_idletasks()
        self.update()

        x = 450
        y = 50
        w = (self.canvas.winfo_width()*2)-50
        h = self.canvas.winfo_height()*1.6

        if w <= 1 or h <= 1:
            raise RuntimeError("Canvas size is invalid for PNG export.")

        bbox = (x, y, w, h)
        img = ImageGrab.grab(bbox=bbox)
        img.save(png_path, "PNG")

    # ── AI / config helpers ───────────────────────────────────────────────────

    def _load_config(self) -> dict:
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save_config(self, cfg: dict):
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)

    def _get_api_key(self) -> str:
        """Return API key from environment variable or config file."""
        return (os.environ.get("ANTHROPIC_API_KEY", "")
                or self._load_config().get("anthropic_api_key", ""))

    def set_api_key(self):
        """Open a dialog so the user can enter / update their Anthropic API key."""
        current = self._get_api_key()
        key = simpledialog.askstring(
            "Anthropic API Key",
            "Enter your Anthropic API key.\n"
            "It will be saved in aletheia_config.json next to the program.",
            initialvalue=current,
            parent=self,
            show="*"
        )
        if key is not None:
            cfg = self._load_config()
            cfg["anthropic_api_key"] = key.strip()
            self._save_config(cfg)
            messagebox.showinfo("API Key", "Key saved.", parent=self)

    @staticmethod
    def _ai_narrative(interp: dict, api_key: str) -> str:
        """
        Call Claude to synthesise a unified narrative from the structured
        Aletheia interpretation.  Returns the narrative text, or raises on error.
        """
        try:
            import anthropic
        except ImportError:
            raise RuntimeError(
                "The 'anthropic' package is not installed.\n"
                "Run:  pip install anthropic\n"
                "then restart the program."
            )

        # ── Build a plain-language summary of each component ──────────────────
        ws  = interp.get("world_sign", {})
        wsh = interp.get("world_sign_house", {})
        pa  = interp.get("personal_architecture", {})
        dec = interp.get("declination_chart", {})
        phs = interp.get("planetary_phases", {})
        arc = interp.get("developmental_arc", {})

        lines = []

        lines.append(f"WORLD SIGN (Origin): {ws.get('sign','').upper()}")
        lines.append(f"  {ws.get('description','')}")

        house_num = wsh.get('house_number', '')
        lines.append(f"\nWORLD SIGN HOUSE (Identity): House {house_num} — {wsh.get('sign','').upper()}")
        lines.append(f"  {wsh.get('full_description', '') or wsh.get('description','')}")

        segs = pa.get("segments", {})
        stks = pa.get("sticks", {})
        lines.append(f"\nPERSONAL ARCHITECTURE:")
        lines.append(f"  Segments: {segs.get('count',0)} ({segs.get('name','')})")
        if segs.get("description"):
            lines.append(f"  {segs['description']}")
        if segs.get("groups"):
            for g in segs["groups"]:
                lines.append(f"  Group: {', '.join(g)}")
        lines.append(f"  Sticks: {stks.get('count',0)} ({stks.get('name','')})")
        if stks.get("description"):
            lines.append(f"  {stks['description']}")
        if stks.get("planets"):
            lines.append(f"  Solo planets: {', '.join(stks['planets'])}")

        lines.append(f"\nDECLINATION CHART:")
        # Find ruling planet (highest positive declination > 5°)
        mental = {p: d for p, d in dec.items() if d.get("zone") == "mental_hemisphere"}
        if mental:
            ruler = max(mental, key=lambda p: mental[p].get("abs_degrees", 0))
            lines.append(f"  Ruling planet: {ruler.upper()} "
                         f"(+{mental[ruler].get('abs_degrees',0):.1f}°)")
        for planet, d in dec.items():
            lines.append(f"  {planet.upper()} at {d.get('declination_deg',0):+.1f}° — "
                         f"{d.get('zone_label', d.get('zone',''))}")
            if d.get("planet_description"):
                lines.append(f"    {d['planet_description']}")

        lines.append(f"\nPLANETARY PHASES:")
        phase_labels = {
            "mercury": "Mercury (mode of mind)",
            "venus":   "Venus (what they value)",
            "moon":    "Moon (emotional repertoire)",
        }
        for p, ph in phs.items():
            lines.append(f"  {phase_labels.get(p, p.upper())}: "
                         f"{ph.get('mode','')} {ph.get('sign','').upper()}")
            if ph.get("description"):
                lines.append(f"    {ph['description']}")

        lines.append(f"\nDEVELOPMENTAL ARC:")
        for planet, a in arc.items():
            lines.append(f"  {planet.upper()}: degree {a.get('arc_degree','')} "
                         f"({a.get('zodiac_sign','')}) — {a.get('theme','')}")

        data_text = "\n".join(lines)

        prompt = (
            "You are writing an Aletheia personal architecture reading.\n\n"
            "Aletheia is a cosmological framework developed over thirty years that maps "
            "a person's structure through planetary geometry at birth. It uses five axes: "
            "the origin (world sign, determined by birth longitude), the identity "
            "(world sign house), the personal architecture (how planets cluster on the wheel), "
            "the elevation (declination chart — what rules the mind, what drives motivation, "
            "what lives in the physical world), and the developmental arc (where the person "
            "sits on the 84-degree human journey).\n\n"
            "Every architecture is complete. There is no better or worse configuration — "
            "only what is structurally true. You are not diagnosing or advising. "
            "You are describing what is there.\n\n"
            "Write a unified personal narrative from the components below. "
            "Not a list of sections — a single coherent account of how these elements "
            "interact in this specific person. Direct, precise, observational. "
            "The tone is that of someone who sees clearly and reports what is there "
            "without flattery or judgment. 600–900 words.\n\n"
            "INTERPRETATION COMPONENTS:\n\n"
            f"{data_text}\n\n"
            "Write the narrative now."
        )

        client = anthropic.Anthropic(api_key=api_key)
        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=1200,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text

    def save_chart(self):
        if not self.last_chart_state:
            messagebox.showwarning("Nothing to save", "No chart state is available yet.")
            return

        # ── chart name ───────────────────────────────────────────────────────
        chart_name = simpledialog.askstring(
            "Save Chart",
            "Chart name / pseudonym:",
            parent=self
        )
        if chart_name is None:
            return
        chart_name = chart_name.strip()
        if not chart_name:
            messagebox.showwarning("Missing name", "Please enter a chart name or pseudonym.")
            return

        safe_name = "".join(c for c in chart_name if c.isalnum() or c in (" ", "-", "_")).strip()
        safe_name = safe_name.replace(" ", "_")
        if not safe_name:
            safe_name = "chart"

        # ── birth coordinates ─────────────────────────────────────────────────
        try:
            current_lat = float(self.var_lat.get().strip())
        except ValueError:
            current_lat = self.lat
        try:
            current_lon = float(self.var_lon.get().strip())
        except ValueError:
            current_lon = self.lon

        loc_win = tk.Toplevel(self)
        loc_win.title("Birth Location")
        loc_win.geometry("300x150")
        loc_win.grab_set()
        loc_win.resizable(False, False)

        tk.Label(loc_win, text="Birth Latitude:").grid(row=0, column=0, padx=10, pady=8, sticky="w")
        var_lat2 = tk.StringVar(value=str(current_lat))
        tk.Entry(loc_win, textvariable=var_lat2, width=18).grid(row=0, column=1, padx=10, pady=8)

        tk.Label(loc_win, text="Birth Longitude:").grid(row=1, column=0, padx=10, pady=4, sticky="w")
        var_lon2 = tk.StringVar(value=str(current_lon))
        tk.Entry(loc_win, textvariable=var_lon2, width=18).grid(row=1, column=1, padx=10, pady=4)

        confirmed = [False]
        def _ok():
            confirmed[0] = True
            loc_win.destroy()
        def _cancel():
            loc_win.destroy()

        btn_frame = tk.Frame(loc_win)
        btn_frame.grid(row=2, column=0, columnspan=2, pady=12)
        tk.Button(btn_frame, text="OK", width=10, command=_ok).pack(side="left", padx=6)
        tk.Button(btn_frame, text="Cancel", width=10, command=_cancel).pack(side="left", padx=6)

        loc_win.bind("<Return>", lambda _e: _ok())
        loc_win.bind("<Escape>", lambda _e: _cancel())
        self.wait_window(loc_win)

        if not confirmed[0]:
            return

        try:
            lat = float(var_lat2.get().strip())
            lon = float(var_lon2.get().strip())
        except ValueError:
            messagebox.showerror("Invalid coordinates",
                                 "Latitude and longitude must be numbers.", parent=self)
            return

        # ── build state ───────────────────────────────────────────────────────
        state = self._build_save_state()
        state["chart_name"] = chart_name
        state["saved_at"] = datetime.now().isoformat(timespec="seconds")
        state["engine_version"] = "Clarity Engine 1.0"
        state["lat"] = lat
        state["lon"] = lon

        # ── build interpretation text ─────────────────────────────────────────
        interp = {}
        text = ""
        if self.interpreter is not None:
            try:
                interp = self.interpreter.interpret(state)
                lines = []
                date = interp.get("display_date", "")
                lines.append(f"ALETHEIA INTERPRETATION  —  {date}")
                lines.append(f"lat {lat:.4f}  lon {lon:.4f}")
                lines.append("=" * 60)
                ws = interp.get("world_sign", {})
                lines.append(f"\nWORLD SIGN  (origin — where you come from)")
                lines.append(f"  {ws.get('sign','').upper()}  |  {ws.get('keywords','')}")
                lines.append(f"  {ws.get('description','')}")
                wh = interp.get("world_sign_house", {})
                lines.append(f"\nWORLD SIGN HOUSE  (identity — who you are)")
                lines.append(f"  House {wh.get('house_number','')}  —  {wh.get('sign','').upper()}  |  {wh.get('keywords','')}")
                lines.append(f"  {wh.get('description','')}")
                pa = interp.get("personal_architecture", {})
                segs = pa.get("segments", {})
                stks = pa.get("sticks", {})
                lines.append(f"\nPERSONAL ARCHITECTURE")
                lines.append(f"  Segments: {segs.get('count',0)}  —  {segs.get('name','')}  |  {segs.get('description','')}")
                if segs.get("groups"):
                    for g in segs["groups"]:
                        lines.append(f"    Group: {', '.join(g)}")
                lines.append(f"  Sticks:   {stks.get('count',0)}  —  {stks.get('name','')}  |  {stks.get('description','')}")
                if stks.get("planets"):
                    lines.append(f"    Planets: {', '.join(stks['planets'])}")
                lines.append(f"\nDECLINATION CHART")
                for planet, d in interp.get("declination_chart", {}).items():
                    zone_label = d.get("zone_label", d.get("zone", "").replace("_", " "))
                    deg = d.get("declination_deg", 0)
                    dz = d.get("degree_zone", "")
                    dz_str = f"  [{dz.replace('_',' ')}]" if dz else ""
                    lines.append(f"  {planet.upper():10}  {deg:+.1f}°  —  {zone_label}{dz_str}")
                    pdesc = d.get("planet_description", "")
                    if pdesc:
                        lines.append(f"    {pdesc}")
                lines.append(f"\nPLANETARY PHASES")
                for planet, p in interp.get("planetary_phases", {}).items():
                    label = {"mercury": "Mercury  (mode of mind)",
                             "venus":   "Venus    (what you value)",
                             "moon":    "Moon     (emotional repertoire)"}.get(planet, planet)
                    lines.append(f"  {label}  —  {p.get('mode','')} {p.get('sign','').upper()}")
                    if p.get("keywords"):
                        lines.append(f"    Keywords: {p.get('keywords','')}")
                    if p.get("description"):
                        lines.append(f"    {p.get('description','')}")
                lines.append(f"\nDEVELOPMENTAL ARC")
                for planet, a in interp.get("developmental_arc", {}).items():
                    deg = a.get("arc_degree", "")
                    sign = a.get("zodiac_sign", "")
                    theme = a.get("theme", "")
                    lines.append(f"  {planet.upper():10}  degree {deg:>2}  ({sign})  —  {theme}")
                text = "\n".join(lines)
            except Exception as ie:
                messagebox.showwarning(
                    "Interpretation warning",
                    f"Interpretation failed:\n{ie}\n\nChart will be saved without text."
                )

        # ── AI narrative synthesis ────────────────────────────────────────────
        ai_narrative = ""
        if interp:
            api_key = self._get_api_key()
            if api_key:
                try:
                    ai_narrative = self._ai_narrative(interp, api_key)
                except Exception as ai_err:
                    messagebox.showwarning(
                        "AI synthesis",
                        f"AI narrative could not be generated:\n{ai_err}\n\n"
                        "The report will be saved without it.",
                        parent=self
                    )

        # ── file dialog ───────────────────────────────────────────────────────
        default_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "saved_charts")
        os.makedirs(default_dir, exist_ok=True)

        out_path = filedialog.asksaveasfilename(
            parent=self,
            title="Save chart report",
            initialdir=default_dir,
            initialfile=safe_name,
            defaultextension=".html",
            filetypes=[("HTML report", "*.html"), ("PNG image", "*.png")]
        )

        if not out_path:
            return

        try:
            if out_path.lower().endswith(".png"):
                self._save_canvas_png(out_path)
            else:
                import tempfile
                import base64 as _b64
                tmp_fd, tmp_path = tempfile.mkstemp(suffix=".png")
                os.close(tmp_fd)
                try:
                    self._save_canvas_png(tmp_path)
                    with open(tmp_path, "rb") as f:
                        img_b64 = _b64.b64encode(f.read()).decode("ascii")
                finally:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
                html = self._build_html_report(interp, text, img_b64, ai_narrative)
                with open(out_path, "w", encoding="utf-8") as f:
                    f.write(html)

            messagebox.showinfo("Saved", f"Saved:\n{out_path}")
        except Exception as e:
            messagebox.showerror("Save failed", f"Could not save chart.\n\n{e}")

    def save_interpretation(self):
        """Show the Aletheia interpretation for the current chart in a readable window."""
        if not self.last_chart_state:
            messagebox.showwarning("Nothing to interpret", "No chart state is available yet.")
            return
        if self.interpreter is None:
            messagebox.showerror("Interpreter not loaded",
                                 "aletheia_interpretation.json could not be loaded.")
            return

        state = self._build_save_state()

        # ── ask for birth coordinates directly ───────────────────────────────
        # Pre-fill with whatever is currently in the LAT/LON fields
        try:
            current_lat = float(self.var_lat.get().strip())
        except ValueError:
            current_lat = self.lat
        try:
            current_lon = float(self.var_lon.get().strip())
        except ValueError:
            current_lon = self.lon

        loc_win = tk.Toplevel(self)
        loc_win.title("Birth Location")
        loc_win.geometry("300x150")
        loc_win.grab_set()
        loc_win.resizable(False, False)

        tk.Label(loc_win, text="Birth Latitude:").grid(row=0, column=0, padx=10, pady=8, sticky="w")
        var_lat2 = tk.StringVar(value=str(current_lat))
        tk.Entry(loc_win, textvariable=var_lat2, width=18).grid(row=0, column=1, padx=10, pady=8)

        tk.Label(loc_win, text="Birth Longitude:").grid(row=1, column=0, padx=10, pady=4, sticky="w")
        var_lon2 = tk.StringVar(value=str(current_lon))
        tk.Entry(loc_win, textvariable=var_lon2, width=18).grid(row=1, column=1, padx=10, pady=4)

        confirmed = [False]
        def _ok():
            confirmed[0] = True
            loc_win.destroy()
        def _cancel():
            loc_win.destroy()

        btn_frame = tk.Frame(loc_win)
        btn_frame.grid(row=2, column=0, columnspan=2, pady=12)
        tk.Button(btn_frame, text="OK", width=10, command=_ok).pack(side="left", padx=6)
        tk.Button(btn_frame, text="Cancel", width=10, command=_cancel).pack(side="left", padx=6)

        loc_win.bind("<Return>", lambda _e: _ok())
        loc_win.bind("<Escape>", lambda _e: _cancel())
        self.wait_window(loc_win)

        if not confirmed[0]:
            return

        try:
            lat = float(var_lat2.get().strip())
            lon = float(var_lon2.get().strip())
        except ValueError:
            messagebox.showerror("Invalid coordinates",
                                 "Latitude and longitude must be numbers.", parent=self)
            return

        state["lat"] = lat
        state["lon"] = lon

        try:
            interp = self.interpreter.interpret(state)
        except Exception as e:
            messagebox.showerror("Interpretation failed", f"Could not generate interpretation.\n\n{e}")
            return

        # ── build readable text ──────────────────────────────────────────────
        lines = []
        date = interp.get("display_date", "")
        lat  = state.get("lat", 0.0)
        lon  = state.get("lon", 0.0)
        lines.append(f"ALETHEIA INTERPRETATION  —  {date}")
        lines.append(f"lat {lat:.4f}  lon {lon:.4f}")
        lines.append("=" * 60)

        # World sign
        ws = interp.get("world_sign", {})
        lines.append(f"\nWORLD SIGN  (origin — where you come from)")
        lines.append(f"  {ws.get('sign','').upper()}  |  {ws.get('keywords','')}")
        lines.append(f"  {ws.get('description','')}")

        # World sign house
        wh = interp.get("world_sign_house", {})
        lines.append(f"\nWORLD SIGN HOUSE  (identity — who you are)")
        lines.append(f"  House {wh.get('house_number','')}  —  {wh.get('sign','').upper()}  |  {wh.get('keywords','')}")
        lines.append(f"  {wh.get('description','')}")

        # Personal architecture
        pa = interp.get("personal_architecture", {})
        segs = pa.get("segments", {})
        stks = pa.get("sticks", {})
        lines.append(f"\nPERSONAL ARCHITECTURE")
        lines.append(f"  Segments: {segs.get('count',0)}  —  {segs.get('name','')}  |  {segs.get('description','')}")
        if segs.get("groups"):
            for g in segs["groups"]:
                lines.append(f"    Group: {', '.join(g)}")
        lines.append(f"  Sticks:   {stks.get('count',0)}  —  {stks.get('name','')}  |  {stks.get('description','')}")
        if stks.get("planets"):
            lines.append(f"    Planets: {', '.join(stks['planets'])}")

        # Declination
        lines.append(f"\nDECLINATION CHART")
        for planet, d in interp.get("declination_chart", {}).items():
            zone_label = d.get("zone_label", d.get("zone", "").replace("_", " "))
            deg = d.get("declination_deg", 0)
            dz = d.get("degree_zone", "")
            dz_str = f"  [{dz.replace('_',' ')}]" if dz else ""
            lines.append(f"  {planet.upper():10}  {deg:+.1f}°  —  {zone_label}{dz_str}")
            pdesc = d.get("planet_description", "")
            if pdesc:
                lines.append(f"    {pdesc}")

        # Planetary phases
        lines.append(f"\nPLANETARY PHASES")
        for planet, p in interp.get("planetary_phases", {}).items():
            label = {"mercury": "Mercury  (mode of mind)",
                     "venus":   "Venus    (what you value)",
                     "moon":    "Moon     (emotional repertoire)"}.get(planet, planet)
            lines.append(f"  {label}  —  {p.get('mode','')} {p.get('sign','').upper()}")
            if p.get("keywords"):
                lines.append(f"    Keywords: {p.get('keywords','')}")
            if p.get("description"):
                lines.append(f"    {p.get('description','')}")

        # Developmental arc
        lines.append(f"\nDEVELOPMENTAL ARC")
        for planet, a in interp.get("developmental_arc", {}).items():
            deg = a.get("arc_degree", "")
            sign = a.get("zodiac_sign", "")
            theme = a.get("theme", "")
            lines.append(f"  {planet.upper():10}  degree {deg:>2}  ({sign})  —  {theme}")

        text = "\n".join(lines)

        # ── display in scrollable window ─────────────────────────────────────
        win = tk.Toplevel(self)
        win.title(f"Aletheia Interpretation  —  {date}")
        win.geometry("700x620")

        frame = tk.Frame(win)
        frame.pack(fill="both", expand=True, padx=10, pady=10)

        scrollbar = tk.Scrollbar(frame)
        scrollbar.pack(side="right", fill="y")

        txt = tk.Text(frame, wrap="word", font=("Courier", 10),
                      yscrollcommand=scrollbar.set, padx=8, pady=8)
        txt.insert("1.0", text)
        txt.config(state="disabled")
        txt.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=txt.yview)

        # Save button at bottom — always plain text
        def _save():
            default_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "saved_charts")
            os.makedirs(default_dir, exist_ok=True)
            out_path = filedialog.asksaveasfilename(
                parent=win,
                title="Save chart report",
                initialdir=default_dir,
                defaultextension=".html",
                filetypes=[("HTML report", "*.html"), ("Text file", "*.txt")]
            )
            if not out_path:
                return
            try:
                if out_path.lower().endswith(".txt"):
                    with open(out_path, "w", encoding="utf-8") as f:
                        f.write(text)
                else:
                    import tempfile
                    import base64 as _b64
                    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".png")
                    os.close(tmp_fd)
                    try:
                        self._save_canvas_png(tmp_path)
                        with open(tmp_path, "rb") as f:
                            img_b64 = _b64.b64encode(f.read()).decode("ascii")
                    finally:
                        try:
                            os.unlink(tmp_path)
                        except OSError:
                            pass
                    html = self._build_html_report(interp, text, img_b64)
                    with open(out_path, "w", encoding="utf-8") as f:
                        f.write(html)
                messagebox.showinfo("Saved", f"Saved:\n{out_path}", parent=win)
            except Exception as e:
                messagebox.showerror("Save failed", str(e), parent=win)

        tk.Button(win, text="SAVE...", command=_save).pack(pady=(0, 8))

    # ----------------------
    # Drawing / redraw
    # ----------------------

    def _on_canvas_resize(self, _event):
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(160, self.rerun)

    def rerun(self):
        self._resize_job = None

        yyyymm, dd = self.eph.get_day_display(self.seek_day)
        yyyy = yyyymm // 100
        mm = yyyymm % 100
        self.var_date.set(f"{yyyy:04d}-{mm:02d}-{dd:02d}")

        tz_offset_hours = self.tz_offset_hours

        frac = self.seconds_in_day / 86400.0
        pos = self.eph.get_positions(self.seek_day, frac)

        planet_angles = {name: -(body.ra) for name, body in pos.items()}
        planet_declinations = {name: body.dec for name, body in pos.items()}
        planet_ra = {name: body.ra for name, body in pos.items()}

        if self.lat < 0:
            planet_declinations = {name: -dec for name, dec in planet_declinations.items()}

        planet_angles["earth"] = (360.0 - ((self.lon + 180.0) % 360.0)) % 360.0

        hours = self.seconds_in_day / 3600.0
        target_sun_deg = (90.0 + 15.0 * hours + 180.0) % 360.0
        sun_now_deg = planet_angles["sun"]
        time_shift_deg = (target_sun_deg - sun_now_deg) % 360.0

        house_angles = self.House_System.get_house_cusp_angles(
            yyyy,
            mm,
            dd,
            self.lat,
            self.lon,
            tz_offset_hours
        )

        anchor_angles = self.House_System.get_anchor_angles(
            yyyy,
            mm,
            dd,
            self.lat,
            self.lon,
            tz_offset_hours
        )

        self.renderer.render(
            self.canvas,
            planet_angles_deg=planet_angles,
            planet_declinations_deg=planet_declinations,
            time_shift_deg=time_shift_deg,
            house_angles_deg=house_angles,
            anchor_angles_deg=anchor_angles
        )

        # ----------------------
        # Phase text panel
        # Mercury / Venus on left
        # Moon / Mars on right
        # ----------------------
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        cx = w // 2
        cy = h // 2 - 90

        left_x = cx - 320
        right_x = cx + 320
        top_y = cy - 170
        gap_y = 110

        phase_data = {}

        if "mercury" in pos and pos["mercury"].phase is not None:
            self._draw_phase_block(
                left_x,
                top_y,
                "Mercury",
                pos["mercury"].phase,
                pos["mercury"].waxing,
                include_sign=True
            )
            mode, sign, deg_in_sign = self._phase_to_text(pos["mercury"].phase, pos["mercury"].waxing)
            phase_data["mercury"] = {
                "mode": mode,
                "percent": float(pos["mercury"].phase),
                "sign": sign,
                "deg_in_sign": round(deg_in_sign, 3),
                "waxing": bool(pos["mercury"].waxing)
            }

        if "venus" in pos and pos["venus"].phase is not None:
            self._draw_phase_block(
                left_x,
                top_y + gap_y,
                "Venus",
                pos["venus"].phase,
                pos["venus"].waxing,
                include_sign=True
            )
            mode, sign, deg_in_sign = self._phase_to_text(pos["venus"].phase, pos["venus"].waxing)
            phase_data["venus"] = {
                "mode": mode,
                "percent": float(pos["venus"].phase),
                "sign": sign,
                "deg_in_sign": round(deg_in_sign, 3),
                "waxing": bool(pos["venus"].waxing)
            }

        if "moon" in pos and pos["moon"].phase is not None:
            self._draw_phase_block(
                right_x,
                top_y,
                "Moon",
                pos["moon"].phase,
                pos["moon"].waxing,
                include_sign=True
            )
            mode, sign, deg_in_sign = self._phase_to_text(pos["moon"].phase, pos["moon"].waxing)
            phase_data["moon"] = {
                "mode": mode,
                "percent": float(pos["moon"].phase),
                "sign": sign,
                "deg_in_sign": round(deg_in_sign, 3),
                "waxing": bool(pos["moon"].waxing)
            }

        if "mars" in pos and pos["mars"].phase is not None:
            self._draw_phase_block(
                right_x,
                top_y + gap_y,
                "Mars",
                pos["mars"].phase,
                pos["mars"].waxing,
                include_sign=False
            )
            mode, sign, deg_in_sign = self._phase_to_text(pos["mars"].phase, pos["mars"].waxing)
            phase_data["mars"] = {
                "mode": mode,
                "percent": float(pos["mars"].phase),
                "sign": sign,
                "deg_in_sign": round(deg_in_sign, 3),
                "waxing": bool(pos["mars"].waxing)
            }

        # ---- Saveable deterministic state ----
        self.last_chart_state = {
            "display_date": self.var_date.get(),
            "lat": round(self.lat, 6),
            "lon": round(self.lon, 6),
            "planet_right_ascension_deg": {k: round(float(v), 6) for k, v in planet_ra.items()},
            "planet_angles_deg": {k: round(float(v), 6) for k, v in planet_angles.items()},
            "viewer_declination_deg": {k: round(float(v), 6) for k, v in planet_declinations.items()},
            "zodiac_rotation_deg": round(float(time_shift_deg), 6),
            "house_angles_deg": {k: round(float(v), 6) for k, v in house_angles.items()},
            "anchor_angles_deg": {k: round(float(v), 6) for k, v in anchor_angles.items()},
            "phase_data": phase_data
        }

    @staticmethod
    def _seconds_to_hhmm(sec: int) -> str:
        sec = int(sec) % 86400
        hh = sec // 3600
        mm = (sec % 3600) // 60
        return f"{hh:02d}:{mm:02d}"

    @staticmethod
    def _build_html_report(interp: dict, text: str, img_b64: str,
                           ai_narrative: str = "") -> str:
        """Build a self-contained HTML report with the chart image and interpretation text."""
        date = interp.get("display_date", "")

        # Pull the full world sign house description from the interpretation
        wh_full = (interp.get("world_sign_house", {}).get("full_description", "")
                   or interp.get("world_sign_house", {}).get("description", ""))

        # Convert plain text to HTML — detect section headings by their all-caps prefix.
        # For the WORLD SIGN HOUSE section the brief one-line description is replaced
        # with the full multi-paragraph text from the book.
        SECTION_HEADINGS = {
            "ALETHEIA", "WORLD SIGN", "PERSONAL", "DECLINATION",
            "PLANETARY", "DEVELOPMENTAL"
        }
        html_lines = []
        in_wh_section = False
        wh_desc_replaced = False
        in_dec_section = False

        for line in text.split("\n"):
            escaped = (line
                       .replace("&", "&amp;")
                       .replace("<", "&lt;")
                       .replace(">", "&gt;"))
            stripped = escaped.strip()

            if not stripped:
                html_lines.append('<div class="spacer"></div>')
            elif stripped.startswith("="):
                html_lines.append('<hr class="divider">')
            elif any(stripped.startswith(h) for h in SECTION_HEADINGS):
                in_wh_section = stripped.startswith("WORLD SIGN HOUSE")
                in_dec_section = stripped.startswith("DECLINATION")
                wh_desc_replaced = False
                tag = "h2" if stripped.startswith("ALETHEIA") else "h3"
                html_lines.append(f'<{tag}>{stripped}</{tag}>')
            elif in_wh_section and not wh_desc_replaced and stripped.startswith("House "):
                # First content line of WH section — the keywords/label line
                html_lines.append(f'<p class="wh-label">{escaped}</p>')
                # Now inject the full description as separate paragraphs
                if wh_full:
                    for para in wh_full.split("\n\n"):
                        para_esc = (para.strip()
                                    .replace("&", "&amp;")
                                    .replace("<", "&lt;")
                                    .replace(">", "&gt;"))
                        if para_esc:
                            html_lines.append(f'<p class="wh-full">{para_esc}</p>')
                wh_desc_replaced = True
            elif in_wh_section and wh_desc_replaced and stripped and not stripped.startswith("House "):
                # This is the old brief description line — skip it (already replaced)
                pass
            elif in_dec_section and line.startswith("  ") and not line.startswith("    "):
                # Planet header line: "  SUN         +12.5°  —  Ruling the Mind"
                html_lines.append(f'<p class="dec-planet">{stripped}</p>')
            elif in_dec_section and line.startswith("    "):
                # Per-planet description paragraph
                html_lines.append(f'<p class="dec-desc">{stripped}</p>')
            else:
                html_lines.append(f'<p>{escaped}</p>')

        text_html = "\n".join(html_lines)

        # Build AI narrative block (shown above the structured data if present)
        if ai_narrative:
            paras = [p.strip() for p in ai_narrative.split("\n\n") if p.strip()]
            ai_parts = ['<div class="ai-section">',
                        '<h2>ALETHEIA READING</h2>']
            for para in paras:
                esc = (para.replace("&", "&amp;")
                           .replace("<", "&lt;")
                           .replace(">", "&gt;"))
                ai_parts.append(f'<p class="ai-para">{esc}</p>')
            ai_parts.append('</div>')
            narrative_html = "\n".join(ai_parts)
        else:
            narrative_html = ""

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Aletheia \u2014 {date}</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: #12111a;
      color: #ddd5c5;
      font-family: Georgia, 'Times New Roman', serif;
      font-size: 15px;
      line-height: 1.65;
    }}
    .page {{
      max-width: 900px;
      margin: 0 auto;
      padding: 48px 28px 64px;
    }}
    .chart-wrap {{
      text-align: center;
      margin-bottom: 48px;
    }}
    .chart-wrap img {{
      max-width: 100%;
      border-radius: 6px;
      box-shadow: 0 6px 32px rgba(0,0,0,0.6);
    }}
    .interpretation {{ }}
    h2 {{
      font-size: 1.15em;
      font-weight: normal;
      letter-spacing: 0.12em;
      color: #c4b0e0;
      border-bottom: 1px solid #333;
      padding-bottom: 8px;
      margin-bottom: 16px;
    }}
    h3 {{
      font-size: 0.95em;
      font-weight: normal;
      letter-spacing: 0.08em;
      color: #90b8cc;
      margin-top: 28px;
      margin-bottom: 6px;
    }}
    p {{
      font-size: 0.9em;
      color: #c8c0b0;
      padding-left: 4px;
      margin-bottom: 2px;
    }}
    hr.divider {{
      border: none;
      border-top: 1px solid #2a2a3a;
      margin: 20px 0;
    }}
    .spacer {{ height: 6px; }}
    .wh-label {{
      font-size: 0.9em;
      color: #90b8cc;
      letter-spacing: 0.04em;
      margin-bottom: 14px;
    }}
    .wh-full {{
      font-size: 0.95em;
      color: #ddd5c5;
      line-height: 1.8;
      margin-bottom: 14px;
      padding-left: 0;
    }}
    .dec-planet {{
      font-size: 0.88em;
      color: #90b8cc;
      letter-spacing: 0.04em;
      margin-top: 16px;
      margin-bottom: 6px;
    }}
    .dec-desc {{
      font-size: 0.93em;
      color: #ddd5c5;
      line-height: 1.8;
      margin-bottom: 10px;
      padding-left: 0;
    }}
    .ai-section {{
      border-top: 1px solid #3a3050;
      margin-top: 40px;
      padding-top: 32px;
    }}
    .ai-section h2 {{
      color: #c4b0e0;
      margin-bottom: 20px;
    }}
    .ai-para {{
      font-size: 1.0em;
      color: #e8e0d0;
      line-height: 1.85;
      margin-bottom: 18px;
    }}
  </style>
</head>
<body>
  <div class="page">
    <div class="chart-wrap">
      <img src="data:image/png;base64,{img_b64}" alt="Clarity Chart">
    </div>
    {narrative_html}
    <div class="interpretation">
      {text_html}
    </div>
  </div>
</body>
</html>"""

    def _on_close(self):
        try:
            self.eph.close()
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    app = MainApp()
    app.mainloop()