// Relative paths by default: in production FastAPI serves this bundle, so "/api/..."
// is same-origin. In `npm run dev`, Vite proxies "/api" to the backend (see vite.config.js).
// Set VITE_API_BASE_URL (e.g. https://api.example.com) to point at a separate backend.
const BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, { sql = null, status = 0 } = {}) {
    super(message);
    this.name = "ApiError";
    this.sql = sql;
    this.status = status;
  }
}

function parseDetail(body, status) {
  const detail = body && body.detail;
  if (typeof detail === "string") return new ApiError(detail, { status });
  if (Array.isArray(detail)) {
    return new ApiError(detail.map((d) => d.msg).join("; "), { status });
  }
  if (detail && typeof detail === "object") {
    return new ApiError(detail.message || "Request failed.", { sql: detail.sql || null, status });
  }
  return new ApiError(`Request failed (HTTP ${status}).`, { status });
}

async function request(path, options) {
  let res;
  try {
    res = await fetch(`${BASE}${path}`, options);
  } catch {
    throw new ApiError(`Cannot reach the backend${BASE ? ` at ${BASE}` : ""}. Is the server running?`);
  }
  if (res.status === 204) return null;
  let body = null;
  try {
    body = await res.json();
  } catch {
    /* non-JSON response */
  }
  if (!res.ok) throw parseDetail(body, res.status);
  return body;
}

export const getHealth = () => request("/api/health");

export function uploadDataset(file) {
  const form = new FormData();
  form.append("file", file);
  return request("/api/upload", { method: "POST", body: form });
}

export const getSchema = (workspaceId) => request(`/api/workspaces/${workspaceId}/schema`);

export const runQuery = (workspaceId, question) =>
  request("/api/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ workspace_id: workspaceId, question }),
  });

export const deleteWorkspace = (workspaceId) =>
  request(`/api/workspaces/${workspaceId}`, { method: "DELETE" });
