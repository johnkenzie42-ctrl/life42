// ephemeris.js
// Reads EPH.bin: 144-byte records = 36 float32 LE each.
// Layout (float indices):
//  0: YYYYMM   1: DD
//  2-4:   Sun      (RA, Dec, Dist)
//  5-8:   Mercury  (RA, Dec, Dist, PhaseShift)
//  9-12:  Venus    (RA, Dec, Dist, PhaseShift)
// 13-16:  Moon     (RA, Dec, Dist, PhaseShift)
// 17-20:  Mars     (RA, Dec, Dist, PhaseShift)
// 21-23:  Jupiter  (RA, Dec, Dist)
// 24-26:  Saturn   (RA, Dec, Dist)
// 27-29:  Uranus   (RA, Dec, Dist)
// 30-32:  Neptune  (RA, Dec, Dist)
// 33-35:  Pluto    (RA, Dec, Dist)

const REC_BYTES = 144;
const NFLOATS = 36;

const BODY_MAP = {
  sun:     [2,  false],
  mercury: [5,  true],
  venus:   [9,  true],
  moon:    [13, true],
  mars:    [17, true],
  jupiter: [21, false],
  saturn:  [24, false],
  uranus:  [27, false],
  neptune: [30, false],
  pluto:   [33, false],
};

function wrapDeg(a) {
  a = a % 360.0;
  if (a < 0) a += 360.0;
  return a;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function lerpAngleDeg(a, b, t) {
  a = wrapDeg(a);
  b = wrapDeg(b);
  let d = (b - a) % 360.0;
  if (d < 0) d += 360.0;
  if (d > 180.0) d -= 360.0;
  return wrapDeg(a + d * t);
}

class Ephemeris {
  constructor(arrayBuffer) {
    this.buf = arrayBuffer;
    this.view = new DataView(arrayBuffer);
    if (arrayBuffer.byteLength % REC_BYTES !== 0) {
      throw new Error(`EPH.bin size ${arrayBuffer.byteLength} not divisible by record size ${REC_BYTES}.`);
    }
    this.n_days = arrayBuffer.byteLength / REC_BYTES;
  }

  _wrapDay(dayIdx) {
    let d = dayIdx % this.n_days;
    if (d < 0) d += this.n_days;
    return d;
  }

  _readRecord(dayIdx) {
    const idx = this._wrapDay(dayIdx);
    const off = idx * REC_BYTES;
    const vals = new Float32Array(NFLOATS);
    for (let i = 0; i < NFLOATS; i++) {
      vals[i] = this.view.getFloat32(off + i * 4, true); // little-endian
    }
    return vals;
  }

  getDayDisplay(dayIdx) {
    const vals = this._readRecord(dayIdx);
    return [Math.trunc(vals[0]), Math.trunc(vals[1])]; // [yyyymm, dd]
  }

  getPositions(dayIdx, dayFraction = 0.0, clampFraction = true) {
    if (clampFraction) {
      if (dayFraction < 0.0) dayFraction = 0.0;
      else if (dayFraction > 1.0) dayFraction = 1.0;
    }

    const v0 = this._readRecord(dayIdx);
    const v1 = this._readRecord(dayIdx + 1);

    const out = {};
    for (const body in BODY_MAP) {
      const [start, hasPhase] = BODY_MAP[body];
      const ra0 = v0[start], dec0 = v0[start + 1], dist0 = v0[start + 2];
      const ra1 = v1[start], dec1 = v1[start + 1], dist1 = v1[start + 2];

      const ra = lerpAngleDeg(ra0, ra1, dayFraction);
      const dec = lerp(dec0, dec1, dayFraction);
      const dist = lerp(dist0, dist1, dayFraction);

      if (hasPhase) {
        const ph0 = v0[start + 3];
        const ph1 = v1[start + 3];
        const phase = lerp(ph0, ph1, dayFraction);
        const waxing = ph1 > ph0;
        out[body] = { ra, dec, dist, phase, waxing };
      } else {
        out[body] = { ra, dec, dist, phase: null, waxing: null };
      }
    }
    return out;
  }
}
