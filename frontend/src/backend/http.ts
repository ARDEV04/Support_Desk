import { ApiError, type Backend, type Id, type ItemFilters, type User } from "./types";

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "";
const TOKEN_KEY = "supportdesk.token";

function token(): string | null {
  try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
}
function setToken(t: string | null) {
  try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY); } catch { /* storage off */ }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const t = token();
  if (t) headers.Authorization = `Bearer ${t}`;
  const res = await fetch(`${BASE}/api${path}`, {
    method, headers, body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // FastAPI validation errors arrive as a list; business-rule errors as {detail, code}.
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d: { msg: string; loc?: string[] }) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg}`).join("; ")
      : data.detail ?? res.statusText;
    if (res.status === 401) setToken(null);
    throw new ApiError(res.status, detail, data.code);
  }
  return data as T;
}

const num = (id: Id | null | undefined) => (id == null || id === "" ? null : Number(id));
const org = (slug: string) => `/orgs/${encodeURIComponent(slug)}`;

export const httpBackend: Backend = {
  mode: "http",
  async me() {
    if (!token()) return null;
    try { return await call<User>("GET", "/auth/me"); } catch { return null; }
  },
  async login(email, password) {
    const r = await call<{ access_token: string; user: User }>("POST", "/auth/login", { email, password });
    setToken(r.access_token);
    return r.user;
  },
  async register(name, email, password) {
    const r = await call<{ access_token: string; user: User }>("POST", "/auth/register", { name, email, password });
    setToken(r.access_token);
    return r.user;
  },
  logout: () => setToken(null),
  subscribe: () => () => {},

  listOrgs: () => call("GET", "/orgs"),
  createOrg: (name, slug) => call("POST", "/orgs", { name, slug: slug || null }),
  getOrg: (slug) => call("GET", org(slug)),
  listMembers: (slug) => call("GET", `${org(slug)}/members`),
  addMember: (slug, who, role) => call("POST", `${org(slug)}/members`, { email: who.email, role }),
  changeRole: (slug, userId, role) => call("PATCH", `${org(slug)}/members/${userId}`, { role }),
  removeMember: (slug, userId) => call("DELETE", `${org(slug)}/members/${userId}`),

  listTeams: (slug) => call("GET", `${org(slug)}/teams`),
  createTeam: (slug, name, description) => call("POST", `${org(slug)}/teams`, { name, description }),
  deleteTeam: (slug, teamId) => call("DELETE", `${org(slug)}/teams/${teamId}`),
  addTeamMember: (slug, teamId, userId) => call("POST", `${org(slug)}/teams/${teamId}/members`, { user_id: num(userId) }),
  removeTeamMember: (slug, teamId, userId) => call("DELETE", `${org(slug)}/teams/${teamId}/members/${userId}`),

  listItems(slug, f: ItemFilters) {
    const p = new URLSearchParams({ limit: "200" });
    Object.entries(f).forEach(([k, v]) => { if (v) p.set(k, String(v)); });
    return call("GET", `${org(slug)}/items?${p}`);
  },
  stats: (slug) => call("GET", `${org(slug)}/stats`),
  createItem: (slug, input) =>
    call("POST", `${org(slug)}/items`, { ...input, owner_id: num(input.owner_id), team_id: num(input.team_id) }),
  getItem: (slug, key) => call("GET", `${org(slug)}/items/${key}`),
  updateItem(slug, key, patch, force) {
    const body: Record<string, unknown> = { ...patch };
    if ("owner_id" in patch) body.owner_id = num(patch.owner_id);
    if ("team_id" in patch) body.team_id = num(patch.team_id);
    return call("PATCH", `${org(slug)}/items/${key}${force ? "?force=true" : ""}`, body);
  },
  deleteItem: (slug, key) => call("DELETE", `${org(slug)}/items/${key}`),
  addLink: (slug, key, target_key, link_type) => call("POST", `${org(slug)}/items/${key}/links`, { target_key, link_type }),
  removeLink: (slug, linkId) => call("DELETE", `${org(slug)}/links/${linkId}`),
  listComments: (slug, key) => call("GET", `${org(slug)}/items/${key}/comments`),
  addComment: (slug, key, body) => call("POST", `${org(slug)}/items/${key}/comments`, { body }),
  deleteComment: (slug, id) => call("DELETE", `${org(slug)}/comments/${id}`),
  listActivity: (slug, key) => call("GET", `${org(slug)}/items/${key}/activity`),
};
