// renderer.js — port of renderer.py + declination_renderer.py to HTML5 canvas.
// Canvas y-axis points down, same as the Tk canvas this was ported from,
// so all polar_xy math carries over unchanged.

class ChartRenderer {
  constructor(images, glyphSize) {
    this.images = images; // { sun, mercury, ..., zodiac_wheel, dec, signature }
    this.glyphSize = glyphSize;
  }

  static polarXY(cx, cy, r, degClockwiseFromLeft) {
    const theta = (180 + degClockwiseFromLeft) * Math.PI / 180;
    const x = cx + r * Math.cos(theta);
    const y = cy + r * Math.sin(theta);
    return [x, y];
  }

  static _groupAngles(items, maxGapDeg = 30.0) {
    if (items.length === 0) return [];

    items = items.map(([n, a]) => [n, ((a % 360.0) + 360.0) % 360.0]);
    items.sort((a, b) => a[1] - b[1]);

    const groups = [];
    let cur = [items[0]];

    for (let i = 1; i < items.length; i++) {
      const [n, a] = items[i];
      const prevA = cur[cur.length - 1][1];
      if ((a - prevA) <= maxGapDeg) {
        cur.push([n, a]);
      } else {
        groups.push(cur);
        cur = [[n, a]];
      }
    }
    groups.push(cur);

    if (groups.length >= 2) {
      const firstA = groups[0][0][1];
      const lastA = groups[groups.length - 1][groups[groups.length - 1].length - 1][1];
      const wrapGap = (firstA + 360.0) - lastA;
      if (wrapGap <= maxGapDeg) {
        const merged = groups[groups.length - 1].concat(groups[0]);
        groups[0] = merged;
        groups.pop();
      }
    }

    return groups;
  }

  _drawMindStick(ctx, cx, cy, angleDeg, r0, r1, color, width = 3) {
    const [x0, y0] = ChartRenderer.polarXY(cx, cy, r0, angleDeg);
    const [x1, y1] = ChartRenderer.polarXY(cx, cy, r1, angleDeg);
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
  }

  _drawMindSegment(ctx, cx, cy, startDeg, endDeg, radius, fill) {
    // Sweep from startDeg to endDeg (wrapping through 360 if needed),
    // matching the ascending/wrap-merged order produced by _groupAngles.
    let end = endDeg;
    if (end < startDeg) end += 360.0;

    ctx.fillStyle = fill;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    const stepDeg = 2.0;
    for (let d = startDeg; d < end; d += stepDeg) {
      const [x, y] = ChartRenderer.polarXY(cx, cy, radius, d);
      ctx.lineTo(x, y);
    }
    const [xe, ye] = ChartRenderer.polarXY(cx, cy, radius, end);
    ctx.lineTo(xe, ye);
    ctx.closePath();
    ctx.fill();
  }

  _drawGlyph(ctx, name, x, y) {
    const img = this.images[name];
    if (!img) return;
    const s = this.glyphSize;
    ctx.drawImage(img, x - s / 2, y - s / 2, s, s);
  }

  render(ctx, w, h, {
    planetAnglesDeg,
    planetDeclinationsDeg = null,
    timeShiftDeg = 0.0,
    houseAnglesDeg = null,
    anchorAnglesDeg = null,
  }) {
    ctx.clearRect(0, 0, w, h);

    const cx = Math.floor(w / 2);
    const cy = Math.floor(h / 2) - 90;

    let wheelSize = Math.floor(Math.min(w, h) * 1.24);
    wheelSize = Math.max(400, wheelSize);

    // Hard cap so the wheel can never draw past the canvas edge — without
    // this, "bigger" silently becomes "clipped" on any window where the
    // canvas isn't generously taller than it is wide.
    const maxDiameter = 2 * Math.min(cx, w - cx, cy, h - cy) - 20;
    if (maxDiameter > 0) wheelSize = Math.min(wheelSize, maxDiameter);

    const rWheel = wheelSize / 2;
    const rInner = rWheel - (this.glyphSize * 0.6);
    const rOuter = rWheel + (this.glyphSize * 1.0);

    // House lines
    if (houseAnglesDeg) {
      const houseInnerR = 0;
      const houseOuterR = rWheel * 1.15;
      ctx.strokeStyle = "#888888";
      ctx.lineWidth = 2;
      for (const ang of Object.values(houseAnglesDeg)) {
        const [x0, y0] = ChartRenderer.polarXY(cx, cy, houseInnerR, ang);
        const [x1, y1] = ChartRenderer.polarXY(cx, cy, houseOuterR, ang);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      }
    }

    // Anchor lines (sunrise/sunset/solar noon/midnight)
    if (anchorAnglesDeg) {
      const anchorR0 = rWheel * 0.78;
      const anchorR1 = rWheel * 1.15;
      ctx.strokeStyle = "#cc4444";
      ctx.lineWidth = 3;
      for (const ang of Object.values(anchorAnglesDeg)) {
        const [x0, y0] = ChartRenderer.polarXY(cx, cy, anchorR0, ang);
        const [x1, y1] = ChartRenderer.polarXY(cx, cy, anchorR1, ang);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      }
    }

    // Zodiac wheel, rotated clockwise by timeShiftDeg
    const wheelImg = this.images.zodiac_wheel;
    if (wheelImg) {
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate((((timeShiftDeg % 360) + 360) % 360) * Math.PI / 180);
      ctx.drawImage(wheelImg, -wheelSize / 2, -wheelSize / 2, wheelSize, wheelSize);
      ctx.restore();
    }

    const names = Object.keys(planetAnglesDeg).filter(n => this.images[n]).sort();

    // Mind shape (segments/sticks)
    const mindNames = names.filter(n => n !== "earth" && n !== "pluto");
    const shifted = mindNames.map(name => [
      name,
      ((parseFloat(planetAnglesDeg[name]) + parseFloat(timeShiftDeg)) % 360.0 + 360.0) % 360.0
    ]);
    const groups = ChartRenderer._groupAngles(shifted, 30.0);

    const segmentColor = "#4A90E2";
    const stickColor = "#E67E22";
    const mindOuterR = rWheel * 0.42;

    for (const group of groups) {
      if (group.length === 1) {
        const [, ang] = group[0];
        this._drawMindStick(ctx, cx, cy, ang, 0, mindOuterR, stickColor, 3);
      } else {
        const startDeg = group[0][1];
        const endDeg = group[group.length - 1][1];
        this._drawMindSegment(ctx, cx, cy, startDeg, endDeg, mindOuterR, segmentColor);
      }
    }

    // Wheel glyphs
    const count = names.length;
    names.forEach((name, i) => {
      const ang = planetAnglesDeg[name];
      const a = parseFloat(ang) + parseFloat(timeShiftDeg);
      const t = count > 1 ? i / (count - 1) : 0.5;
      const r = rInner + t * (rOuter - rInner);
      const [x, y] = ChartRenderer.polarXY(cx, cy, r, a);
      this._drawGlyph(ctx, name, x, y);
    });

    // Declination panel
    if (planetDeclinationsDeg) {
      const sideMargin = 50;
      const fullPanelWidth = Math.max(100, w - (2 * sideMargin));
      const panelWidth = fullPanelWidth * 0.7;
      const panelLeft = sideMargin + (fullPanelWidth - panelWidth) / 2;
      const declinationGap = -20;
      const panelTop = Math.floor(cy + rWheel + declinationGap - 10 + 20 - 10);

      this._renderDeclination(ctx, panelLeft, panelTop, panelWidth, planetDeclinationsDeg, h);
    }

    return { cx, cy, rWheel, wheelSize };
  }

  // ── Declination bowtie panel (declination_renderer.py port) ──────────────

  static LEFT_ORDER = ["sun", "mercury", "venus", "moon", "mars"];
  static RIGHT_ORDER = ["jupiter", "saturn", "uranus", "neptune"];

  static LEFT_LANES = {
    sun:     { center: 0.2,   top: 0.21,  bottom: 0.21,  y_offset: 0.9 },
    mercury: { center: 0.165, top: 0.175, bottom: 0.175, y_offset: 1.02 },
    venus:   { center: 0.130, top: 0.14,  bottom: 0.14,  y_offset: 1.12 },
    moon:    { center: 0.095, top: 0.1,   bottom: 0.1,   y_offset: 1.3 },
    mars:    { center: 0.060, top: 0.07,  bottom: 0.07,  y_offset: 1.4 },
  };

  static RIGHT_LANES = {
    jupiter: { center: 0.710, top: 0.70,  bottom: 0.70,  y_offset: 1 },
    saturn:  { center: 0.745, top: 0.735, bottom: 0.735, y_offset: 1.1 },
    uranus:  { center: 0.780, top: 0.77,  bottom: 0.77,  y_offset: 1.3 },
    neptune: { center: 0.815, top: 0.805, bottom: 0.805, y_offset: 1.4 },
  };

  static _clampDec(dec) {
    return Math.max(-30.0, Math.min(30.0, dec));
  }

  _lanePoint(spec, dec, left, top, width, height) {
    dec = ChartRenderer._clampDec(dec);

    const xCenter = spec.center * (width * 1.27);
    const xTop = spec.top * (width * 1.27);
    const xBottom = spec.bottom * (width * 1.27);

    const yTopFrac = 0.11, yEqFrac = 0.50, yBottomFrac = 0.89;
    const yTop = top + yTopFrac * height;
    const yEq = top + yEqFrac * height;
    const yBottom = top + yBottomFrac * height;

    let x, y;
    if (dec >= 0.0) {
      const t = dec / 30.0;
      x = xCenter + (xTop - xCenter) * t;
      y = yEq + (yTop - yEq) * t;
    } else {
      const t = Math.abs(dec) / 30.0;
      x = xCenter + (xBottom - xCenter) * t;
      y = yEq + (yBottom - yEq) * t;
    }

    y = yEq + (y - yEq) * (spec.y_offset ?? 1.0);

    return [left + x, y];
  }

  _centerMarkerPoint(isHighest, left, top, width, height) {
    const centerXFrac = 0.50, centerTopYFrac = 0.38, centerBottomYFrac = 0.62;
    const x = left + centerXFrac * width;
    const y = isHighest ? top + centerTopYFrac * height : top + centerBottomYFrac * height;
    return [x, y];
  }

  _renderDeclination(ctx, panelLeft, panelTop, panelWidth, declinationsIn, canvasHeight) {
    const ALL_PLANETS = ChartRenderer.LEFT_ORDER.concat(ChartRenderer.RIGHT_ORDER);
    const declinations = {};
    for (const name of ALL_PLANETS) {
      if (name in declinationsIn && this.images[name]) declinations[name] = declinationsIn[name];
    }
    if (Object.keys(declinations).length === 0) return 0;

    const bg = this.images.dec;
    if (!bg) return 0;

    const bgW = panelWidth;
    const bgH = bg.naturalHeight * (panelWidth / bg.naturalWidth);

    ctx.drawImage(bg, panelLeft, panelTop, bgW, bgH);

    for (const name of ChartRenderer.LEFT_ORDER) {
      if (name in declinations) {
        const [x, y] = this._lanePoint(ChartRenderer.LEFT_LANES[name], declinations[name], panelLeft, panelTop, bgW, bgH);
        this._drawGlyph(ctx, name, x, y);
      }
    }
    for (const name of ChartRenderer.RIGHT_ORDER) {
      if (name in declinations) {
        const [x, y] = this._lanePoint(ChartRenderer.RIGHT_LANES[name], declinations[name], panelLeft, panelTop, bgW, bgH);
        this._drawGlyph(ctx, name, x, y);
      }
    }

    const names = Object.keys(declinations);
    const highestName = names.reduce((a, b) => (declinations[a] >= declinations[b] ? a : b));
    const lowestName = names.reduce((a, b) => (declinations[a] <= declinations[b] ? a : b));

    const [hx, hy] = this._centerMarkerPoint(true, panelLeft, panelTop, bgW, bgH);
    const [lx, ly] = this._centerMarkerPoint(false, panelLeft, panelTop, bgW, bgH);

    this._drawGlyph(ctx, highestName, hx - 10, hy);
    this._drawGlyph(ctx, lowestName, lx + 10, ly);

    return bgH;
  }
}
