// Mirrors backend/app/domain.py, which enforces these rules on the server.

export type ItemType = "ticket" | "issue";
export type Role = "admin" | "agent" | "viewer";

export const ROLES: Role[] = ["admin", "agent", "viewer"];
export const ROLE_RANK: Record<Role, number> = { viewer: 0, agent: 1, admin: 2 };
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
