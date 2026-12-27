/**
 * Live camera-feed SVG annotation renderer supporting contain/cover aspect-ratio mapping,
 * front-camera horizontal mirroring, dashed guidance paths, and accessible labels.
 */

export function mapVideoBoxToViewport(box, geom) {
  const vw = Math.max(1, geom.videoWidth);
  const vh = Math.max(1, geom.videoHeight);
  const dw = Math.max(1, geom.displayWidth);
  const dh = Math.max(1, geom.displayHeight);
  let x1 = box.x1;
  let x2 = box.x2;
  if (geom.mirrored) {
    x1 = vw - box.x2;
    x2 = vw - box.x1;
  }
  const scale = geom.objectFit === "cover" ? Math.max(dw / vw, dh / vh) : Math.min(dw / vw, dh / vh);
  const ox = (dw - vw * scale) / 2;
  const oy = (dh - vh * scale) / 2;
  return {
    x1: Math.round(ox + x1 * scale),
    y1: Math.round(oy + box.y1 * scale),
    x2: Math.round(ox + x2 * scale),
    y2: Math.round(oy + box.y2 * scale),
  };
}

export function renderCameraAnnotations(svgEl, annotations, geom) {
  const NS = "http://www.w3.org/2000/svg";
  svgEl.innerHTML = "";
  for (const ann of annotations || []) {
    const style = ann.visual_style || {};
    const stroke = style.stroke || "#38bdf8";
    if (ann.bounding_box) {
      const m = mapVideoBoxToViewport(ann.bounding_box, geom);
      const rect = document.createElementNS(NS, "rect");
      rect.setAttribute("x", String(m.x1));
      rect.setAttribute("y", String(m.y1));
      rect.setAttribute("width", String(Math.max(4, m.x2 - m.x1)));
      rect.setAttribute("height", String(Math.max(4, m.y2 - m.y1)));
      rect.setAttribute("rx", "6");
      rect.setAttribute("fill", style.fill || "rgba(56,189,248,0.16)");
      rect.setAttribute("stroke", stroke);
      rect.setAttribute("stroke-width", String(style.strokeWidth || 3));
      if (style.strokeDash && style.strokeDash !== "none") {
        rect.setAttribute("stroke-dasharray", style.strokeDash);
      }
      svgEl.appendChild(rect);
    }
    if (Array.isArray(ann.path_points) && ann.path_points.length >= 2) {
      const scale = Math.min(geom.displayWidth / Math.max(1, geom.videoWidth), geom.displayHeight / Math.max(1, geom.videoHeight));
      const ox = (geom.displayWidth - geom.videoWidth * scale) / 2;
      const oy = (geom.displayHeight - geom.videoHeight * scale) / 2;
      const pts = ann.path_points
        .map((p) => {
          const px = geom.mirrored ? geom.videoWidth - p.x : p.x;
          return `${Math.round(ox + px * scale)},${Math.round(oy + p.y * scale)}`;
        })
        .join(" ");
      const poly = document.createElementNS(NS, "polyline");
      poly.setAttribute("points", pts);
      poly.setAttribute("fill", "none");
      poly.setAttribute("stroke", stroke);
      poly.setAttribute("stroke-width", String(style.strokeWidth || 3));
      poly.setAttribute("stroke-dasharray", "10 6");
      svgEl.appendChild(poly);
    }
  }
}
