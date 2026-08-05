// map_picker.js — port of map_picker.py
// Click-to-pick lat/lon on the world map, shown as a modal overlay.

function openMapPicker(mapImage) {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.className = "map-overlay";

    const box = document.createElement("div");
    box.className = "map-box";

    const topbar = document.createElement("div");
    topbar.className = "map-topbar";

    const returnBtn = document.createElement("button");
    returnBtn.textContent = "Return to Main";

    const status = document.createElement("span");
    status.className = "map-status";
    status.textContent = "Click map to choose latitude and longitude";

    topbar.appendChild(returnBtn);
    topbar.appendChild(status);

    const canvasWrap = document.createElement("div");
    canvasWrap.className = "map-canvas-wrap";

    const canvas = document.createElement("canvas");
    canvas.className = "map-canvas";
    canvasWrap.appendChild(canvas);

    box.appendChild(topbar);
    box.appendChild(canvasWrap);
    overlay.appendChild(box);
    document.body.appendChild(overlay);

    const w0 = mapImage.naturalWidth;
    const h0 = mapImage.naturalHeight;

    let pickedLat = null;
    let pickedLon = null;
    let markerX = null;
    let markerY = null;
    let dispW = 1, dispH = 1, scale = 1.0;

    function fitSize(cw, ch) {
      cw = Math.max(cw, 50);
      ch = Math.max(ch, 50);
      const sx = cw / w0;
      const sy = ch / h0;
      const s = Math.min(sx, sy);
      return [Math.max(1, Math.floor(w0 * s)), Math.max(1, Math.floor(h0 * s)), s];
    }

    function redraw() {
      const ctx = canvas.getContext("2d");
      canvas.width = dispW;
      canvas.height = dispH;
      // Pin CSS size to the backing store exactly — flexbox would otherwise
      // stretch the canvas element to fill the row, decoupling click
      // coordinates (measured in CSS pixels) from image pixel coordinates.
      canvas.style.width = dispW + "px";
      canvas.style.height = dispH + "px";
      ctx.drawImage(mapImage, 0, 0, dispW, dispH);

      if (markerX !== null && markerY !== null) {
        const r = 5;
        ctx.strokeStyle = "red";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(markerX, markerY, r, 0, Math.PI * 2);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(markerX - 8, markerY);
        ctx.lineTo(markerX + 8, markerY);
        ctx.moveTo(markerX, markerY - 8);
        ctx.lineTo(markerX, markerY + 8);
        ctx.stroke();
      }
    }

    function resizeToBox() {
      const rect = canvasWrap.getBoundingClientRect();
      const [dw, dh, s] = fitSize(rect.width, rect.height);
      dispW = dw; dispH = dh; scale = s;
      redraw();
    }

    const ro = new ResizeObserver(resizeToBox);
    ro.observe(canvasWrap);

    canvas.addEventListener("click", (e) => {
      const rect = canvas.getBoundingClientRect();
      const ex = e.clientX - rect.left;
      const ey = e.clientY - rect.top;
      if (ex < 0 || ex >= dispW || ey < 0 || ey >= dispH) return;

      const ox = Math.min(w0 - 1, Math.max(0, Math.round(ex / scale)));
      const oy = Math.min(h0 - 1, Math.max(0, Math.round(ey / scale)));

      const lon = (ox / (w0 - 1)) * 360 - 180;
      const lat = 90 - (oy / (h0 - 1)) * 180;

      pickedLat = lat;
      pickedLon = lon;
      markerX = ex;
      markerY = ey;

      status.textContent = `lat=${lat.toFixed(4)}  lon=${lon.toFixed(4)}`;
      redraw();
    });

    function close() {
      ro.disconnect();
      document.body.removeChild(overlay);
      resolve(pickedLat !== null ? { lat: pickedLat, lon: pickedLon } : null);
    }

    returnBtn.addEventListener("click", close);
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) close();
    });

    // Initial layout after insertion (synchronous — rAF can be throttled
    // in backgrounded/non-composited tabs and would leave the canvas at
    // its default 300x150 size).
    resizeToBox();
  });
}
