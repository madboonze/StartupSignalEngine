export type Point = { date: string; mentions: number; authors: number };
export type Signal = {
  id: string; slug: string; company: string; signal_type: string; observed_on: string;
  baseline_start: string; baseline_end: string; score: number; severity: "low" | "medium" | "high";
  confidence: string; sample_size: number; detector_version: string; explanation: string;
};
export type Summary = {
  slug: string; name: string; sector: string | null; mentions: number; contributors: number;
  mentions_7d: number; change_7d_pct: number | null; positive_pct: number | null;
  purchase_intent: number; developer_interest: number; signal_count: number;
  series: Point[]; sources: Record<string, number>;
};
export type Profile = Omit<Summary, "signal_count"> & {
  match_rule: string | null; website: string | null; description: string | null; aliases: string[]; signals: Signal[];
  sentiment: Record<string, number>; intent: Record<string, number>;
  recent: { id: string; source: string; text: string; url: string | null; published_at: string;
            sentiment: string | null; intent: string | null }[];
};
export type Article = { title: string; url: string; publisher: string; published_at: string };
export type Watch = { slug: string; name: string; note: string; alert_min_severity: string; alerts: Signal[] };
export type Overview = {
  sources: Record<string, number>; match_status: Record<string, number>;
  model_version: string; latest_post_at: string | null; synthetic: boolean;
};

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: { "X-Terminal": "1", ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null))?.detail;
    throw new Error(typeof detail === "string" ? detail : `${response.status} ${response.statusText}`);
  }
  return response.json();
}
