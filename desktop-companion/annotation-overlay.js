/**
 * Click-through SVG annotation renderer for external desktop applications.
 * Renders accessible highlights, dashed error regions, guidance paths, and labels.
 */

const svg = document.getElementById("annotationSvg");
const SVG_NS = "http://www.w3.org/2000/svg";

function el(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
}

function renderAnnotations(annotations = []) {
  svg.innerHTML = "";
  for (const ann of annotations) {
    const style = ann.visual_style || {};
    const stroke = style.stroke || "#38bdf8";
    const fill = style.fill || "rgba(56, 189, 248, 0.16)";
    const dash = style.strokeDash && style.strokeDash !== "none" ? style.strokeDash : "";
    const badge = style.badgeLabel || ann.annotation_type;

    let box = ann.bounding_box;
    if (!box && ann.normalized_box) {
      const nb = ann.normalized_box;
      // Backend box_snapper already applies normalized padding; avoid double-padding!
      const padX = ann.already_padded === false ? 4 : 0;
      const padY = ann.already_padded === false ? 4 : 0;
      box = mapNormalizedBoxToDisplay(nb, ann.capture_geometry) || {
        x1: Math.max(0, Math.round(nb.nx1 * window.innerWidth) - padX),
        y1: Math.max(0, Math.round(nb.ny1 * window.innerHeight) - padY),
        x2: Math.min(window.innerWidth, Math.round(nb.nx2 * window.innerWidth) + padX),
        y2: Math.min(window.innerHeight, Math.round(nb.ny2 * window.innerHeight) + padY),
      };
    }

    if (box) {
      const { x1, y1, x2, y2 } = box;
      const w = Math.max(4, x2 - x1);
      const h = Math.max(4, y2 - y1);
      const rectAttrs = {
        x: x1,
        y: y1,
        width: w,
        height: h,
        rx: 6,
        fill,
        stroke,
        "stroke-width": style.strokeWidth || 3,
      };
      if (dash) rectAttrs["stroke-dasharray"] = dash;
      svg.appendChild(el("rect", rectAttrs));

      // Accessible non-color-only badge label above the box
      const pillY = Math.max(4, y1 - 22);
      svg.appendChild(
        el("rect", {
          x: x1,
          y: pillY,
          width: Math.max(54, badge.length * 8 + 14),
          height: 18,
          rx: 4,
          fill: stroke,
        })
      );
      const label = el("text", {
        x: x1 + 7,
        y: pillY + 13,
        fill: "#0f172a",
        class: "hv-badge",
      });
      label.textContent = badge;
      svg.appendChild(label);
    }

    if (Array.isArray(ann.path_points) && ann.path_points.length >= 2) {
      const pts = ann.path_points.map((p) => `${p.x},${p.y}`).join(" ");
      svg.appendChild(
        el("polyline", {
          points: pts,
          fill: "none",
          stroke,
          "stroke-width": style.strokeWidth || 3,
          "stroke-dasharray": dash || "10 6",
        })
      );
    }
  }
}

window.addEventListener("DOMContentLoaded", () => {
  if (window.hunarverseAnnotations && window.hunarverseAnnotations.onUpdate) {
    window.hunarverseAnnotations.onUpdate((_evt, annotations) => {
      renderAnnotations(annotations);
    });
  }
});
