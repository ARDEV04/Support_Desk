import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { backend, type ItemFilters } from "../backend";
import { useOrg, useTeams, useMembers } from "../hooks";
import { PRIORITIES, STATUSES, label, type ItemType } from "../rules";
import { Loading, Person, Priority, StatusPill, TypeDot, timeAgo } from "../ui";
import CreateItemModal from "../components/CreateItemModal";
import { SlaBadge } from "../components/Sla";

export default function WorkListPage({ kind }: { kind: ItemType | "mine" | "alerts" }) {
  const { slug, can } = useOrg();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [creating, setCreating] = useState(false);
  const members = useMembers().data ?? [];
  const teams = useTeams().data ?? [];

  const alerts = kind === "alerts";
  const f: ItemFilters = {
    type: kind === "mine" ? (params.get("type") as ItemType) || undefined : alerts ? "ticket" : kind,
    owner: kind === "mine" ? "me" : params.get("owner") || undefined,
    state: (params.get("state") as "open" | "closed" | null) ?? (params.has("status") ? undefined : "open"),
    status: params.get("status") || undefined,
    priority: params.get("priority") || undefined,
    team_id: params.get("team") || undefined,
    q: params.get("q") || undefined,
    sla: params.get("sla") || (alerts ? "breached,at_risk" : undefined),
    sort: (params.get("sort") as ItemFilters["sort"]) || (alerts ? "sla" : "updated"),
  };
  if (params.get("state") === "all") f.state = undefined;
  const items = useQuery({ queryKey: ["items", slug, f], queryFn: () => backend.listItems(slug, f) });

  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params);
    v ? next.set(k, v) : next.delete(k);
    if (k === "status" && v) next.delete("state");
    setParams(next, { replace: true });
  };
  const statusOptions = useMemo(() => (kind === "mine" ? [...STATUSES.ticket, ...STATUSES.issue.filter((s) => s !== "in_progress")] : STATUSES[kind === "alerts" ? "ticket" : kind]), [kind]);
  const title = kind === "ticket" ? "Tickets" : kind === "issue" ? "Issues" : kind === "alerts" ? "SLA alerts" : "My work";
  const showSla = kind !== "issue";
  const stateValue = params.get("status") ? "" : params.get("state") ?? "open";

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="grow">{title}</h1>
        {can("agent") && !alerts && (
          <button className="btn primary" onClick={() => setCreating(true)}>+ New {kind === "issue" ? "issue" : "ticket"}</button>
        )}
      </div>

      <div className="filters">
        <input className="input" placeholder="Search title or key (TKT-12)…" defaultValue={params.get("q") ?? ""}
          onChange={(e) => set("q", e.target.value)} aria-label="Search" />
        <div className="seg" role="group" aria-label="State">
          {(["open", "closed", "all"] as const).map((s) => (
            <button key={s} className={stateValue === s ? "on" : ""} onClick={() => { const n = new URLSearchParams(params); n.delete("status"); n.set("state", s); setParams(n, { replace: true }); }}>{label(s)}</button>
          ))}
        </div>
        <select className="select" value={params.get("status") ?? ""} onChange={(e) => set("status", e.target.value)} aria-label="Status">
          <option value="">Any status</option>
          {statusOptions.map((s) => <option key={s} value={s}>{label(s)}</option>)}
        </select>
        <select className="select" value={params.get("priority") ?? ""} onChange={(e) => set("priority", e.target.value)} aria-label="Priority">
          <option value="">Any priority</option>
          {PRIORITIES.map((p) => <option key={p} value={p}>{label(p)}</option>)}
        </select>
        {kind !== "mine" && (
          <select className="select" value={params.get("owner") ?? ""} onChange={(e) => set("owner", e.target.value)} aria-label="Owner">
            <option value="">Any owner</option>
            <option value="me">Me</option>
            <option value="none">Unassigned</option>
            {members.filter((m) => m.role !== "viewer").map((m) => <option key={String(m.user.id)} value={String(m.user.id)}>{m.user.name}</option>)}
          </select>
        )}
        <select className="select" value={params.get("team") ?? ""} onChange={(e) => set("team", e.target.value)} aria-label="Team">
          <option value="">Any team</option>
          {teams.map((t) => <option key={String(t.id)} value={String(t.id)}>{t.name}</option>)}
        </select>
        {showSla && (
          <select className="select" value={params.get("sla") ?? (alerts ? "breached,at_risk" : "")} onChange={(e) => set("sla", e.target.value)} aria-label="SLA">
            {!alerts && <option value="">Any SLA</option>}
            <option value="breached,at_risk">Breached or at risk</option>
            <option value="breached">Breached</option>
            <option value="at_risk">At risk</option>
            <option value="on_track">On track</option>
            <option value="paused">Paused</option>
            <option value="met">Met</option>
          </select>
        )}
        <select className="select" value={f.sort} onChange={(e) => set("sort", e.target.value)} aria-label="Sort">
          {showSla && <option value="sla">SLA urgency</option>}
          <option value="updated">Recently updated</option>
          <option value="created">Newest</option>
          <option value="priority">Priority</option>
        </select>
      </div>

      <div className="card">
        {items.isLoading ? <Loading /> : !items.data?.items.length ? (
          <div className="empty">
            <div>{alerts ? "No SLA alerts. Every open ticket is on track." : `No ${title.toLowerCase()} match these filters.`}</div>
            {can("agent") && kind !== "mine" && !alerts && <button className="btn" style={{ marginTop: 12 }} onClick={() => setCreating(true)}>Create one</button>}
          </div>
        ) : (
          <table className="table">
            <thead><tr>
              <th style={{ width: 96 }}>Key</th><th>Title</th><th>Status</th><th className="hide-sm">Priority</th>
              {showSla && <th>SLA</th>}<th className="hide-sm">Owner</th><th className="hide-sm">Team</th>{kind !== "issue" && <th className="hide-sm">Customer</th>}<th className="hide-sm">Updated</th>
            </tr></thead>
            <tbody>
              {items.data.items.map((i) => (
                <tr key={i.key} className="click" onClick={() => navigate(`/o/${slug}/items/${i.key}`)}>
                  <td><span className="row" style={{ gap: 6 }}><TypeDot type={i.type} /><span className="key">{i.key}</span></span></td>
                  <td style={{ fontWeight: 500, maxWidth: 380 }} className="ellipsis">{i.title}</td>
                  <td><StatusPill status={i.status} /></td>
                  <td className="hide-sm"><Priority p={i.priority} /></td>
                  {showSla && <td><SlaBadge sla={i.sla} /></td>}
                  <td className="hide-sm" style={{ maxWidth: 160 }}><Person user={i.owner} /></td>
                  <td className="hide-sm muted">{i.team?.name ?? <span className="faint">—</span>}</td>
                  {kind !== "issue" && <td className="hide-sm muted ellipsis" style={{ maxWidth: 140 }}>{i.customer ?? <span className="faint">—</span>}</td>}
                  <td className="hide-sm faint" style={{ whiteSpace: "nowrap" }}>{timeAgo(i.updated_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {items.data && items.data.total > 0 && <p className="faint" style={{ fontSize: 12 }}>{items.data.total} item{items.data.total === 1 ? "" : "s"}</p>}
      {creating && <CreateItemModal defaultType={kind === "issue" ? "issue" : "ticket"} onClose={() => setCreating(false)} />}
    </div>
  );
}
