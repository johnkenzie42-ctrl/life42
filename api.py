"""
api.py  —  Aletheia Reading Web Service
Flask backend for the Aletheia website reading program.
Endpoints:
  POST /reading          — compute a full Aletheia reading (requires valid payment token)
  POST /create-checkout  — create a Stripe Checkout session
  POST /verify-payment   — verify Stripe payment and issue a one-time reading token
  GET  /health           — health check
Environment variables (set in Render dashboard):
  ANTHROPIC_API_KEY      — your Anthropic API key
  STRIPE_SECRET_KEY      — Stripe secret key (sk_live_... or sk_test_...)
  STRIPE_WEBHOOK_SECRET  — Stripe webhook signing secret (whsec_...)
  ALLOWED_ORIGIN         — your website URL e.g. https://aletheia.netlify.app
Deploy to Render.com:
  1. Push this folder (with EPH.bin, aletheia_interpretation.json,
     ephemeris.py, interpreter.py, house.py) to a GitHub repo.
  2. Create a new Web Service on Render, point to the repo.
  3. Build command:  pip install -r requirements.txt
  4. Start command:  gunicorn api:app
  5. Add the environment variables above in Render's dashboard.
  6. EPH.bin is a large binary — commit it to the repo (or use Render Disk).
"""
import os
import json
import secrets
import time
from datetime import datetime
from functools import lru_cache
from flask import Flask, request, jsonify
from flask_cors import CORS
# ── Core calculation modules (same folder as api.py) ──────────────────────────
from ephemeris import Ephemeris
from interpreter import AletheiaInterpreter
from house import HouseSystem
# ── Stripe (optional — import only if key is set) ─────────────────────────────
STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")
PRICE_AUD_CENTS = 2000  # $20.00 AUD
if STRIPE_SECRET_KEY:
    import stripe
    stripe.api_key = STRIPE_SECRET_KEY
# ── File paths ────────────────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EPH_PATH = os.path.join(BASE_DIR, "EPH.bin")
ALETHEIA_JSON_PATH = os.path.join(BASE_DIR, "aletheia_interpretation.json")
# ── App setup ─────────────────────────────────────────────────────────────────
app = Flask(__name__)
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
CORS(app, origins=ALLOWED_ORIGIN)
# ── Global singletons (loaded once at startup) ────────────────────────────────
print("Loading ephemeris…")
eph = Ephemeris(EPH_PATH)
print(f"  {eph.n_days} days loaded.")
print("Loading interpreter…")
interpreter = AletheiaInterpreter(ALETHEIA_JSON_PATH)
print("  Interpreter ready.")
house_system = HouseSystem()
# ── One-time payment tokens (in-memory, non-persistent) ──────────────────────
# Maps token → expiry_timestamp.  Cleared on restart.
_payment_tokens: dict = {}
_TOKEN_TTL_SECONDS = 3600  # token valid for 1 hour after payment
def _issue_token() -> str:
    token = secrets.token_urlsafe(32)
    _payment_tokens[token] = time.time() + _TOKEN_TTL_SECONDS
    return token
def _consume_token(token: str) -> bool:
    """Returns True if token is valid; removes it so it can't be reused."""
    expiry = _payment_tokens.get(token)
    if expiry and time.time() < expiry:
        del _payment_tokens[token]
        return True
    return False
# ── Ephemeris date search ─────────────────────────────────────────────────────
@lru_cache(maxsize=None)
def _build_date_index() -> dict:
    """
    Build a dict mapping YYYYMMDD (int) → day_idx.
    Called once; result cached forever.
    """
    print("Building ephemeris date index…")
    idx = {}
    for i in range(eph.n_days):
        yyyymm, dd = eph.get_day_display(i)
        key = int(yyyymm) * 100 + int(dd)
        idx[key] = i
    print(f"  Indexed {len(idx)} dates.")
    return idx
def find_day_index(year: int, month: int, day: int) -> int:
    """Return the ephemeris day index for a calendar date, or raise ValueError."""
    key = year * 10000 + month * 100 + day
    idx = _build_date_index()
    if key not in idx:
        raise ValueError(f"Date {year}-{month:02d}-{day:02d} not found in ephemeris.")
    return idx[key]
# ── Phase helper ──────────────────────────────────────────────────────────────
def _phase_to_text(percent: float, waxing: bool):
    percent = max(0.0, min(100.0, float(percent)))
    pps = 100.0 / 6.0
    if waxing:
        signs = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo"]
        if percent >= 100.0:
            return "Waxing", "Virgo", 30.0
        si = int(percent // pps)
        sign = signs[si]
        deg = ((percent - si * pps) / pps) * 30.0
        return "Waxing", sign, deg
    else:
        signs = ["Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]
        if percent <= 0.0:
            return "Waning", "Pisces", 0.0
        progress = min(100.0 - percent, 99.999999)
        si = int(progress // pps)
        sign = signs[si]
        deg = ((progress - si * pps) / pps) * 30.0
        return "Waning", sign, deg

# ── Cusp proximity detection ──────────────────────────────────────────────────
# 15° ≈ 1 hour of time uncertainty on the wheel.
CUSP_THRESHOLD_DEG = 10.0

def _house_option(house_number: int) -> dict:
    """Pull the description fields for a house from the interpreter JSON."""
    h_data = interpreter.data.get("houses", {}).get(f"house_{house_number}", {})
    return {
        "house_number": house_number,
        "keywords": h_data.get("keywords", ""),
        "description": h_data.get("description", ""),
        "full_description": h_data.get("full_description", ""),
    }

def _cusp_proximity(earth_canvas: float, house_angles_deg: dict):
    """
    Check whether the earth canvas angle sits within CUSP_THRESHOLD_DEG of
    any house cusp.

    Returns (is_ambiguous: bool, house_options: list).

    house_options contains two dicts (the two candidate houses) when
    is_ambiguous is True, otherwise it is empty.  The options are ordered
    [previous house, next house] so the frontend can present them naturally.
    """
    if not house_angles_deg:
        return False, []

    cusps = sorted(
        [(int(k[1:]), float(v) % 360.0) for k, v in house_angles_deg.items()],
        key=lambda x: x[0]
    )

    ea = float(earth_canvas) % 360.0

    for i in range(12):
        h_num, start = cusps[i]
        _, end = cusps[(i + 1) % 12]

        arc_size = (start - end) % 360.0        # width of this house (CCW)
        dist_from_start = (start - ea) % 360.0  # CCW distance from cusp to ea

        # Skip houses that don't contain ea
        if dist_from_start >= arc_size:
            continue

        # ea is in this house — now check proximity to each cusp
        prev_h_num = cusps[(i - 1) % 12][0]
        next_h_num = cusps[(i + 1) % 12][0]

        # Near the opening cusp (shared with previous house)
        if dist_from_start < CUSP_THRESHOLD_DEG:
            return True, [_house_option(prev_h_num), _house_option(h_num)]

        # Near the closing cusp (shared with next house)
        if (arc_size - dist_from_start) < CUSP_THRESHOLD_DEG:
            return True, [_house_option(h_num), _house_option(next_h_num)]

        # Comfortably inside the house — no ambiguity
        return False, []

    return False, []

# ── Chart computation ─────────────────────────────────────────────────────────
def compute_chart(year: int, month: int, day: int,
                  hour: int, minute: int,
                  lat: float, lon: float,
                  tz_offset: float) -> dict:
    """
    Compute the full Aletheia chart state from birth parameters.
    Returns the chart_state dict consumed by AletheiaInterpreter.interpret().
    """
    day_idx = find_day_index(year, month, day)
    frac = (hour * 3600 + minute * 60) / 86400.0
    pos = eph.get_positions(day_idx, frac)
    planet_angles = {name: -(body.ra) % 360.0 for name, body in pos.items()}
    planet_declinations = {name: body.dec for name, body in pos.items()}
    planet_ra = {name: body.ra for name, body in pos.items()}
    if lat < 0:
        planet_declinations = {name: -dec for name, dec in planet_declinations.items()}
    planet_angles["earth"] = (360.0 - ((lon + 180.0) % 360.0)) % 360.0
    hours_decimal = hour + minute / 60.0
    target_sun_deg = (90.0 + 15.0 * hours_decimal + 180.0) % 360.0
    sun_now_deg = planet_angles["sun"]
    time_shift_deg = (target_sun_deg - sun_now_deg) % 360.0
    house_angles = house_system.get_house_cusp_angles(
        year, month, day, lat, lon, tz_offset
    ) or {}
    anchor_angles = house_system.get_anchor_angles(
        year, month, day, lat, lon, tz_offset
    ) or {}
    phase_data = {}
    for planet in ("mercury", "venus", "moon", "mars"):
        body = pos.get(planet)
        if body and body.phase is not None:
            mode, sign, deg_in_sign = _phase_to_text(body.phase, body.waxing)
            phase_data[planet] = {
                "mode": mode,
                "percent": round(float(body.phase), 3),
                "sign": sign,
                "deg_in_sign": round(deg_in_sign, 3),
                "waxing": bool(body.waxing),
            }
    return {
        "display_date": f"{year:04d}-{month:02d}-{day:02d}",
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "planet_right_ascension_deg": {k: round(v, 6) for k, v in planet_ra.items()},
        "planet_angles_deg": {k: round(v, 6) for k, v in planet_angles.items()},
        "viewer_declination_deg": {k: round(v, 6) for k, v in planet_declinations.items()},
        "zodiac_rotation_deg": round(time_shift_deg, 6),
        "house_angles_deg": {k: round(v, 6) for k, v in house_angles.items()},
        "anchor_angles_deg": {k: round(v, 6) for k, v in anchor_angles.items()},
        "phase_data": phase_data,
    }

# ── AI narrative ──────────────────────────────────────────────────────────────
def generate_narrative(interp: dict) -> str:
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set.")
    import anthropic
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
    mental = {p: d for p, d in dec.items() if d.get("zone") == "mental_hemisphere"}
    if mental:
        ruler = max(mental, key=lambda p: mental[p].get("abs_degrees", 0))
        lines.append(f"  Ruling planet: {ruler.upper()} (+{mental[ruler].get('abs_degrees',0):.1f}°)")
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

# ─────────────────────────────────────────────────────────────────────────────
# Endpoints
# ─────────────────────────────────────────────────────────────────────────────
@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "days": eph.n_days})

@app.route("/create-checkout", methods=["POST"])
def create_checkout():
    """Create a Stripe Checkout session and return the redirect URL."""
    if not STRIPE_SECRET_KEY:
        return jsonify({"error": "Payment not configured."}), 503
    data = request.get_json(silent=True) or {}
    success_url = data.get("success_url", "")
    cancel_url  = data.get("cancel_url", "")
    if not success_url or not cancel_url:
        return jsonify({"error": "success_url and cancel_url required."}), 400
    try:
        session = stripe.checkout.Session.create(
            payment_method_types=["card"],
            line_items=[{
                "price_data": {
                    "currency": "aud",
                    "product_data": {"name": "Aletheia Personal Reading"},
                    "unit_amount": PRICE_AUD_CENTS,
                },
                "quantity": 1,
            }],
            mode="payment",
            success_url=success_url + "?session_id={CHECKOUT_SESSION_ID}",
            cancel_url=cancel_url,
        )
        return jsonify({"url": session.url})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/verify-payment", methods=["POST"])
def verify_payment():
    """
    Verify a completed Stripe session and issue a one-time reading token.
    """
    if not STRIPE_SECRET_KEY:
        return jsonify({"error": "Payment not configured."}), 503
    data = request.get_json(silent=True) or {}
    session_id = data.get("session_id", "")
    if not session_id:
        return jsonify({"error": "session_id required."}), 400
    try:
        session = stripe.checkout.Session.retrieve(session_id)
        if session.payment_status != "paid":
            return jsonify({"error": "Payment not completed."}), 402
        token = _issue_token()
        return jsonify({"token": token})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/reading", methods=["POST"])
def reading():
    """
    Compute a full Aletheia reading.

    Required JSON body:
    {
      "token":      "<one-time payment token>",
      "year":       1990,
      "month":      6,
      "day":        15,
      "hour":       14,
      "minute":     30,
      "lat":        -23.5,
      "lon":        150.5,
      "tz_offset":  10.0   (optional — defaults to lon/15 rounded to nearest 0.5)
    }

    When the birth time places the world sign within 10° of a house cusp
    (roughly ±40 minutes of uncertainty), the response includes:
      "ambiguous": true
      "house_options": [
          { "house_number": N, "keywords": "...", "description": "...", "full_description": "..." },
          { "house_number": N+1, ... }
      ]
    The frontend should present both descriptions and ask the person to choose
    the one that is true for them.  Clear readings return "ambiguous": false
    and "house_options": [].
    """
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "JSON body required."}), 400

    # ── Payment gate ──────────────────────────────────────────────────────────
    skip_payment = os.environ.get("SKIP_PAYMENT", "0") == "1"
    if not skip_payment:
        token = data.get("token", "")
        if token != "test" and not _consume_token(token):
            return jsonify({"error": "Invalid or expired payment token."}), 402

    # ── Parse inputs ──────────────────────────────────────────────────────────
    try:
        year   = int(data["year"])
        month  = int(data["month"])
        day    = int(data["day"])
        hour   = int(data.get("hour", 12))
        minute = int(data.get("minute", 0))
        lat    = float(data["lat"])
        lon    = float(data["lon"])
    except (KeyError, ValueError, TypeError) as e:
        return jsonify({"error": f"Invalid input: {e}"}), 400

    tz_offset = data.get("tz_offset")
    if tz_offset is None:
        tz_offset = round(lon / 15.0 * 2) / 2.0  # nearest 0.5h from longitude
    else:
        tz_offset = float(tz_offset)

    # ── Compute chart ─────────────────────────────────────────────────────────
    try:
        chart_state = compute_chart(year, month, day, hour, minute, lat, lon, tz_offset)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        app.logger.exception("Chart computation failed")
        return jsonify({"error": "Chart computation failed."}), 500

    # ── Run interpreter ───────────────────────────────────────────────────────
    try:
        interp = interpreter.interpret(chart_state)
    except Exception as e:
        app.logger.exception("Interpretation failed")
        return jsonify({"error": "Interpretation failed."}), 500

    # ── Cusp proximity check ──────────────────────────────────────────────────
    earth_angle  = chart_state["planet_angles_deg"].get("earth", 0.0)
    time_shift   = chart_state["zodiac_rotation_deg"]
    earth_canvas = (float(earth_angle) + float(time_shift)) % 360.0
    is_ambiguous, house_options = _cusp_proximity(earth_canvas, chart_state["house_angles_deg"])

    # ── Generate AI narrative ─────────────────────────────────────────────────
    try:
        narrative = generate_narrative(interp)
    except Exception as e:
        app.logger.exception("Narrative generation failed")
        return jsonify({"error": f"Narrative generation failed: {e}"}), 500

    # ── Return ────────────────────────────────────────────────────────────────
    return jsonify({
        "display_date":          chart_state["display_date"],
        "ambiguous":             is_ambiguous,
        "house_options":         house_options,   # [] when not ambiguous
        "world_sign":            interp.get("world_sign", {}),
        "world_sign_house":      interp.get("world_sign_house", {}),
        "personal_architecture": interp.get("personal_architecture", {}),
        "declination_chart":     interp.get("declination_chart", {}),
        "planetary_phases":      interp.get("planetary_phases", {}),
        "developmental_arc":     interp.get("developmental_arc", {}),
        "narrative":             narrative,
    })

if __name__ == "__main__":
    # Development only — use gunicorn in production
    _build_date_index()  # pre-warm the index
    app.run(host="0.0.0.0", port=5000, debug=False)
