function mapNormalizedBoxToDisplay(normalizedBox, geometry) {
  if (!geometry || !normalizedBox) return null;
  const display = geometry.display_size || {};
  const width = Number(display.width);
  const height = Number(display.height);
  if (!(width > 0 && height > 0)) return null;
  return {
    x1: Math.round(normalizedBox.nx1 * width),
    y1: Math.round(normalizedBox.ny1 * height),
    x2: Math.round(normalizedBox.nx2 * width),
    y2: Math.round(normalizedBox.ny2 * height),
  };
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { mapNormalizedBoxToDisplay };
}
