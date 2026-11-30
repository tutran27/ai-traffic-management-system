/** REST API client for the traffic management backend. */

export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(formatApiError(err, res.status));
  }
  return res.json();
}

function formatApiError(err: unknown, status: number): string {
  const e = err as { detail?: unknown };
  const d = e?.detail;
  if (typeof d === "string" && d.length > 0) return d;
  if (Array.isArray(d)) {
    return d
      .map((row: { loc?: unknown; msg?: string }) => {
        const loc = Array.isArray(row.loc) ? row.loc.join(".") : "";
        const msg = row.msg ?? JSON.stringify(row);
        return loc ? `${loc} — ${msg}` : msg;
      })
      .join("; ");
  }
  if (d && typeof d === "object") return JSON.stringify(d);
  return `API error: ${status}`;
}

export const api = {
  // Simulation
  startSimulation: (config?: Record<string, unknown>) =>
    request("/sim/start", { method: "POST", body: JSON.stringify(config || {}) }),
  stopSimulation: () => request("/sim/stop", { method: "POST" }),
  pauseSimulation: () => request("/sim/pause", { method: "POST" }),
  resumeSimulation: () => request("/sim/resume", { method: "POST" }),
  getSimStatus: () => request("/sim/status"),

  // Signals
  getAllSignals: () => request("/signals/"),
  getSignal: (id: string) => request(`/signals/${id}`),
  getSignalTargets: (id: string) => request(`/signals/${id}/targets`),
  setSignal: (id: string, command: Record<string, unknown>) =>
    request(`/signals/${id}`, { method: "PUT", body: JSON.stringify(command) }),

  // Metrics
  getCurrentMetrics: () => request("/metrics/current"),
  getMetricsHistory: (limit = 100) => request(`/metrics/history?limit=${limit}`),
};
