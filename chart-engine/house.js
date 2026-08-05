// house.js — direct port of house.py
// House system based on local sunrise and sunset.
//
// Wheel angles: 0°=left, 90°=down, 180°=right, 270°=up.
// Solar noon is always forced to 270° (straight up); solar midnight is 90° (down).
// H1 cusp = sunrise, H7 cusp = sunset. Day arc split into 6 houses, night arc into 6 houses.

class HouseSystem {
  constructor(zenithDeg = 90.833) {
    this.zenithDeg = zenithDeg;
  }

  static _dayOfYear(y, m, d) {
    const start = Date.UTC(y, 0, 1);
    const cur = Date.UTC(y, m - 1, d);
    return Math.round((cur - start) / 86400000) + 1;
  }

  _fractionalYearRad(y, m, d) {
    const n = HouseSystem._dayOfYear(y, m, d);
    return (2.0 * Math.PI / 365.0) * (n - 1);
  }

  static _equationOfTimeMinutes(gamma) {
    return 229.18 * (
      0.000075
      + 0.001868 * Math.cos(gamma)
      - 0.032077 * Math.sin(gamma)
      - 0.014615 * Math.cos(2 * gamma)
      - 0.040849 * Math.sin(2 * gamma)
    );
  }

  static _solarDeclinationRad(gamma) {
    return (
      0.006918
      - 0.399912 * Math.cos(gamma)
      + 0.070257 * Math.sin(gamma)
      - 0.006758 * Math.cos(2 * gamma)
      + 0.000907 * Math.sin(2 * gamma)
      - 0.002697 * Math.cos(3 * gamma)
      + 0.00148 * Math.sin(3 * gamma)
    );
  }

  _sunriseSunsetUtcMinutes(latitudeDeg, longitudeDeg, y, m, d) {
    const gamma = this._fractionalYearRad(y, m, d);
    const eqtime = HouseSystem._equationOfTimeMinutes(gamma);
    let decl = HouseSystem._solarDeclinationRad(gamma);

    if (latitudeDeg < 0) decl = -decl;

    const lat = latitudeDeg * Math.PI / 180.0;
    const zenith = this.zenithDeg * Math.PI / 180.0;

    const cosHa = (
      Math.cos(zenith) / (Math.cos(lat) * Math.cos(decl))
      - Math.tan(lat) * Math.tan(decl)
    );

    if (cosHa < -1.0) return [null, null]; // sun above horizon all day
    if (cosHa > 1.0) return [null, null];  // sun below horizon all day

    const haDeg = Math.acos(cosHa) * 180.0 / Math.PI;

    const sunriseUtc = 720.0 - 4.0 * (longitudeDeg + haDeg) - eqtime;
    const sunsetUtc = 720.0 - 4.0 * (longitudeDeg - haDeg) - eqtime;
    return [sunriseUtc, sunsetUtc];
  }

  static _minutesToLocalHours(minutesUtc, tzOffsetHours) {
    if (minutesUtc === null) return null;
    let localMinutes = (minutesUtc + tzOffsetHours * 60.0) % 1440.0;
    if (localMinutes < 0) localMinutes += 1440.0;
    return localMinutes / 60.0;
  }

  static _wrap24(hours) {
    let h = hours % 24.0;
    if (h < 0) h += 24.0;
    return h;
  }

  static _forwardDiffHours(startH, endH) {
    let d = (endH - startH) % 24.0;
    if (d < 0) d += 24.0;
    return d;
  }

  getSolarTimes(y, m, d, latitudeDeg, longitudeDeg, tzOffsetHours) {
    const [sunriseUtc, sunsetUtc] = this._sunriseSunsetUtcMinutes(latitudeDeg, longitudeDeg, y, m, d);

    const sunriseH = HouseSystem._minutesToLocalHours(sunriseUtc, tzOffsetHours);
    const sunsetH = HouseSystem._minutesToLocalHours(sunsetUtc, tzOffsetHours);

    if (sunriseH === null || sunsetH === null) {
      return { sunriseHours: null, sunsetHours: null, solarNoonHours: null, solarMidnightHours: null, dayLengthHours: null, nightLengthHours: null };
    }

    const dayLen = HouseSystem._forwardDiffHours(sunriseH, sunsetH);
    const nightLen = 24.0 - dayLen;

    const solarNoon = HouseSystem._wrap24(sunriseH + dayLen / 2.0);
    const solarMidnight = HouseSystem._wrap24(solarNoon + 12.0);

    return {
      sunriseHours: sunriseH,
      sunsetHours: sunsetH,
      solarNoonHours: solarNoon,
      solarMidnightHours: solarMidnight,
      dayLengthHours: dayLen,
      nightLengthHours: nightLen,
    };
  }

  static _clockHoursToRawAngle(localHours) {
    let a = (90.0 - 15.0 * localHours) % 360.0;
    if (a < 0) a += 360.0;
    return a;
  }

  _rotationToPutSolarNoonUp(solarNoonHours) {
    const rawNoon = HouseSystem._clockHoursToRawAngle(solarNoonHours);
    let r = (270.0 - rawNoon) % 360.0;
    if (r < 0) r += 360.0;
    return r;
  }

  timeToHouseAngle(localHours, solarNoonHours) {
    const raw = HouseSystem._clockHoursToRawAngle(localHours);
    const rot = this._rotationToPutSolarNoonUp(solarNoonHours);
    let a = (raw + rot) % 360.0;
    if (a < 0) a += 360.0;
    return a;
  }

  getHouseCuspTimes(y, m, d, latitudeDeg, longitudeDeg, tzOffsetHours) {
    const st = this.getSolarTimes(y, m, d, latitudeDeg, longitudeDeg, tzOffsetHours);
    if (st.sunriseHours === null || st.sunsetHours === null) return null;

    const sunrise = st.sunriseHours;
    const sunset = st.sunsetHours;
    const dayLen = st.dayLengthHours;
    const nightLen = st.nightLengthHours;

    const dayStep = dayLen / 6.0;
    const nightStep = nightLen / 6.0;

    const cuspTimes = {};
    for (let i = 0; i < 6; i++) {
      cuspTimes[`H${i + 1}`] = HouseSystem._wrap24(sunrise + i * dayStep);
    }
    for (let i = 0; i < 6; i++) {
      cuspTimes[`H${i + 7}`] = HouseSystem._wrap24(sunset + i * nightStep);
    }
    return cuspTimes;
  }

  getHouseCuspAngles(y, m, d, latitudeDeg, longitudeDeg, tzOffsetHours) {
    const st = this.getSolarTimes(y, m, d, latitudeDeg, longitudeDeg, tzOffsetHours);
    const cuspTimes = this.getHouseCuspTimes(y, m, d, latitudeDeg, longitudeDeg, tzOffsetHours);
    if (st.solarNoonHours === null || cuspTimes === null) return null;

    const solarNoon = st.solarNoonHours;
    const cuspAngles = {};
    for (const houseName in cuspTimes) {
      cuspAngles[houseName] = this.timeToHouseAngle(cuspTimes[houseName], solarNoon);
    }
    return cuspAngles;
  }

  getAnchorAngles(y, m, d, latitudeDeg, longitudeDeg, tzOffsetHours) {
    const st = this.getSolarTimes(y, m, d, latitudeDeg, longitudeDeg, tzOffsetHours);
    if (st.solarNoonHours === null || st.solarMidnightHours === null) return null;

    const anchors = {
      sunrise: st.sunriseHours,
      sunset: st.sunsetHours,
      solar_noon: st.solarNoonHours,
      solar_midnight: st.solarMidnightHours,
    };

    const out = {};
    for (const name in anchors) {
      const t = anchors[name];
      if (t !== null) out[name] = this.timeToHouseAngle(t, st.solarNoonHours);
    }
    return out;
  }
}
