const DEFAULT_API_BASE_URL = "http://127.0.0.1:8000";

function getApiBaseUrl() {
  const configured = (process.env.HUNARVERSE_API_BASE_URL || DEFAULT_API_BASE_URL).trim();
  const url = new URL(configured);
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (url.protocol !== "https:" && !(local && url.protocol === "http:")) {
    throw new Error("HUNARVERSE_API_BASE_URL must use HTTPS for a remote backend");
  }
  if (url.username || url.password || url.pathname !== "/" || url.search || url.hash) {
    throw new Error("HUNARVERSE_API_BASE_URL must be an origin without credentials or a path");
  }
  return url.origin;
}

module.exports = { getApiBaseUrl };
