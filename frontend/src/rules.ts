// Mirrors backend/app/domain.py, which enforces these rules on the server.

export type ItemType = "ticket" | "issue";
export type Role = "admin" | "agent" | "viewer" | "customer";

export const ROLES: Role[] = ["admin", "agent", "viewer", "customer"];
// Customers rank below viewers: they only ever see the customer portal.
export const ROLE_RANK: Record<Role, number> = { customer: -1, viewer: 0, agent: 1, admin: 2 };
export const PRIORITIES = ["urgent", "high", "medium", "low"] as const;
export const PREFIX: Record<ItemType, string> = { ticket: "TKT", issue: "ISS" };

export const STATUSES: Record<ItemType, string[]> = {
  ticket: ["open", "in_progress", "awaiting_customer", "resolved", "closed"],
  issue: ["backlog", "todo", "in_progress", "in_review", "done", "cancelled"],
};
export const INITIAL_STATUS: Record<ItemType, string> = { ticket: "open", issue: "backlog" };
export const TERMINAL: Record<ItemType, string[]> = {
  ticket: ["resolved", "closed"],
  issue: ["done", "cancelled"],
};
export const TRANSITIONS: Record<ItemType, Record<string, string[]>> = {
  ticket: {
    open: ["in_progress", "awaiting_customer", "resolved", "closed"],
    in_progress: ["open", "awaiting_customer", "resolved", "closed"],
    awaiting_customer: ["in_progress", "resolved", "closed"],
    resolved: ["closed", "open", "in_progress"],
    closed: ["open"],
  },
  issue: {
    backlog: ["todo", "in_progress", "cancelled"],
    todo: ["backlog", "in_progress", "cancelled"],
    in_progress: ["todo", "in_review", "done", "cancelled"],
    in_review: ["in_progress", "done"],
    done: ["in_progress"],
    cancelled: ["backlog"],
  },
};
export const LINK_TYPES: Record<string, [string, string]> = {
  relates_to: ["relates to", "relates to"],
  blocks: ["blocks", "is blocked by"],
  duplicates: ["duplicates", "is duplicated by"],
};

export const isTerminal = (type: ItemType, status: string) => TERMINAL[type].includes(status);
export const makeKey = (type: ItemType, n: number) => `${PREFIX[type]}-${n}`;
export function parseKey(key: string): [ItemType, number] | null {
  const m = /^(TKT|ISS)-(\d+)$/i.exec(key.trim());
  if (!m) return null;
  return [m[1].toUpperCase() === "TKT" ? "ticket" : "issue", Number(m[2])];
}
export const label = (s: string) => s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
export function slugify(text: string) {
  const s = text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 50);
  return s.length >= 3 ? s : `${s || "org"}-org`;
}

/* ---------------- SLA ---------------- */
export type SlaState = "on_track" | "at_risk" | "breached" | "paused" | "met";
export interface SlaClock { due_at: string; met_at: string | null; state: SlaState; target_minutes: number }
export interface Sla { state: SlaState; paused: boolean; next_due_at: string | null; response: SlaClock; resolution: SlaClock }
export const SLA_STATES: SlaState[] = ["breached", "at_risk", "on_track", "paused", "met"];
export const DEFAULT_SLA: Record<string, [number, number]> = {
  urgent: [60, 4 * 60], high: [4 * 60, 24 * 60], medium: [8 * 60, 3 * 24 * 60], low: [24 * 60, 7 * 24 * 60],
};
const AT_RISK_FRACTION = 0.25;
export const PAUSED_STATUS = "awaiting_customer";

export const toDate = (iso: string) => new Date(/Z$|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);

/** Re-evaluate a running clock against the current time (the server's answer ages while the page is open). */
export function liveClock(c: SlaClock, now = Date.now()): SlaState {
  if (c.met_at || c.state === "paused") return c.state;
  const left = toDate(c.due_at).getTime() - now;
  return left < 0 ? "breached" : left < c.target_minutes * 60000 * AT_RISK_FRACTION ? "at_risk" : "on_track";
}
export function liveSla(s: Sla, now = Date.now()): SlaState {
  const states = [liveClock(s.response, now), liveClock(s.resolution, now)];
  return SLA_STATES.find((x) => states.includes(x))!;
}

/** Same rules as backend/app/services.py compute_sla, for engines that run without the API. */
export function computeSla(t: {
  type: ItemType; priority: string; status: string; createdAt: string; closedAt: string | null;
  firstResponseAt: string | null; slaPausedAt: string | null; slaPausedSeconds: number;
}, policy: Record<string, [number, number]>, now = Date.now()): Sla | null {
  if (t.type !== "ticket") return null;
  const [respMin, resMin] = policy[t.priority] ?? DEFAULT_SLA.medium;
  const created = toDate(t.createdAt).getTime();
  const closed = TERMINAL.ticket.includes(t.status) && t.closedAt ? toDate(t.closedAt).getTime() : null;
  const pausedAt = !closed && t.slaPausedAt ? toDate(t.slaPausedAt).getTime() : null;
  const iso = (ms: number) => new Date(ms).toISOString();
  const clock = (due: number, done: number | null, target: number, paused = false): SlaClock => {
    let state: SlaState;
    if (done != null) state = done <= due ? "met" : "breached";
    else if (paused) state = "paused";
    else state = due - now < 0 ? "breached" : due - now < target * 60000 * AT_RISK_FRACTION ? "at_risk" : "on_track";
    return { due_at: iso(due), met_at: done != null ? iso(done) : null, state, target_minutes: target };
  };
  const first = t.firstResponseAt ? toDate(t.firstResponseAt).getTime() : null;
  const response = clock(created + respMin * 60000, first ?? closed, respMin);
  const pausedMs = (t.slaPausedSeconds || 0) * 1000 + (pausedAt ? now - pausedAt : 0);
  const resolution = clock(created + resMin * 60000 + pausedMs, closed, resMin, pausedAt != null);
  const state = SLA_STATES.find((x) => x === response.state || x === resolution.state)!;
  const pending = [response, resolution].filter((c) => !c.met_at && c.state !== "paused").map((c) => toDate(c.due_at).getTime());
  return { state, paused: pausedAt != null, next_due_at: pending.length ? iso(Math.min(...pending)) : null, response, resolution };
}

export function fmtDuration(ms: number) {
  const m = Math.round(Math.abs(ms) / 60000);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 48) return m % 60 && h < 10 ? `${h}h ${m % 60}m` : `${h}h`;
  return `${Math.round(h / 24)}d`;
}
export const fmtTarget = (min: number) => (min % 1440 === 0 ? `${min / 1440}d` : min % 60 === 0 ? `${min / 60}h` : `${min}m`);

/* ---------------- customer-facing wording ---------------- */
export const CUSTOMER_STATUS: Record<string, string> = {
  open: "Received", in_progress: "In progress", awaiting_customer: "Waiting for your reply",
  resolved: "Resolved", closed: "Closed",
};
