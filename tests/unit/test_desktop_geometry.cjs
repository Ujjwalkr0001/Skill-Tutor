const assert = require("assert");
const { mapNormalizedBoxToDisplay } = require("../../desktop-companion/geometry.js");

for (const scale of [1, 1.25, 1.5]) {
  const box = mapNormalizedBoxToDisplay(
    { nx1: 0.25, ny1: 0.20, nx2: 0.75, ny2: 0.80 },
    {
      display_id: "display-2",
      scale_factor: scale,
      origin: { x: -1920, y: 0 },
      display_size: { width: 1920, height: 1080 },
      capture_size: { width: Math.round(1920 * scale), height: Math.round(1080 * scale) },
    },
  );
  assert.deepStrictEqual(box, { x1: 480, y1: 216, x2: 1440, y2: 864 });
}

console.log("desktop geometry: 100%, 125%, 150% and negative-origin display passed");
