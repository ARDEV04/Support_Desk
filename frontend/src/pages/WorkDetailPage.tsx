import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link as RouterLink, useNavigate, useParams } from "react-router-dom";
import { ApiError, backend, sameId, type Activity, type Comment, type ItemPatch, type WorkDetail } from "../backend";
import { useAction, useMe, useMembers, useOrg, useTeams } from "../hooks";
import { LINK_TYPES, PRIORITIES, label } from "../rules";
import { Avatar, Loading, Person, Priority, StatusPill, TypeDot, errMsg, fullDate, timeAgo, useUI } from "../ui";
import { OwnerSelect, TeamSelect, eligibleOwners } from "../components/OwnerTeamFields";
import { SlaPanel, useNow } from "../components/Sla";
import { liveSla } from "../rules";

export default function WorkDetailPage() {
  const { slug, can } = useOrg();
  const key = useParams().key!.toUpperCase();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const act = useAction();
  const { confirm, toast } = useUI();
  const me = useMe().data;
  const members = useMembers().data ?? [];
  const teams = useTeams().data ?? [];
  const item = useQuery({ queryKey: ["item", slug, key], queryFn: () => backend.getItem(slug, key) });
  const comments = useQuery({ queryKey: ["comments", slug, key], queryFn: () => backend.listComments(slug, key) });
  const activity = useQuery({ queryKey: ["activity", slug, key], queryFn: () => backend.listActivity(slug, key) });
  const editable = can("agent");
  const now = useNow();

  const [title, setTitle] = useState("");
  const [editingDesc, setEditingDesc] = useState(false);
  const [desc, setDesc] = useState("");
  const [customer, setCustomer] = useState("");
  const d = item.data;
  useEffect(() => { if (d) { setTitle(d.title); setCustomer(d.customer ?? ""); } }, [d?.title, d?.customer]); // eslint-disable-line

  if (item.isLoading) return <Loading />;
  if (item.error || !d) {
    return <div className="page"><div className="card empty">{errMsg(item.error) || "Not found"}<div style={{ marginTop: 12 }}><RouterLink className="btn" to={`/o/${slug}/tickets`}>Back to tickets</RouterLink></div></div></div>;
  }

  async function update(patch: ItemPatch, force = false): Promise<void> {
    try {
      await backend.updateItem(slug, key, patch, force);
    } catch (e) {
      if (e instanceof ApiError && e.code === "open_linked_issues") {
        const ok = await confirm({ title: "Close with open issues?", body: e.message, ok: "Close anyway", danger: true });
        if (ok) return update(patch, true);
      } else {
        toast(errMsg(e), "error");
      }
    }
    await qc.invalidateQueries();
  }

  function changeTeam(v: string) {
    const teamId = v || null;
    // Send owner with the team so the pair stays valid: keep them only if they're on the new team.
    const keep = d!.owner && eligibleOwners(members, teams, teamId).some((u) => sameId(u.id, d!.owner!.id));
    void update({ team_id: teamId, owner_id: keep ? d!.owner!.id : null });
  }

  async function remove() {
    const ok = await confirm({ title: `Delete ${d!.key}?`, body: "Its links, comments and history are deleted too. This can't be undone.", ok: "Delete", danger: true });
    if (ok && (await act(() => backend.deleteItem(slug, key), `${key} deleted`)).ok) navigate(`/o/${slug}/${d!.type === "ticket" ? "tickets" : "issues"}`);
  }

  const linkedIssues = d.links.filter((l) => l.item.type === "issue");
  const statusOptions = [d.status, ...d.allowed_statuses];

  return (
    <div className="page">
      <div className="row" style={{ marginBottom: 10, fontSize: 13 }}>
        <RouterLink className="muted" to={`/o/${slug}/${d.type === "ticket" ? "tickets" : "issues"}`}>{d.type === "ticket" ? "Tickets" : "Issues"}</RouterLink>
        <span className="faint">/</span><TypeDot type={d.type} /><span className="key">{d.key}</span>
      </div>

      {d.sla && liveSla(d.sla, now) === "breached" && !["resolved", "closed"].includes(d.status) && (
        <div className="banner warn" style={{ background: "var(--danger-soft)", color: "var(--danger)" }}>⏱ This ticket has breached its SLA. {d.owner ? `${d.owner.name} owns it.` : "Nobody owns it yet. Assign an owner."}</div>
      )}
      {d.type === "ticket" && d.open_linked_issues.length > 0 && (
        <div className="banner warn">⚠ Waiting on {d.open_linked_issues.length} open linked issue{d.open_linked_issues.length > 1 ? "s" : ""} ({d.open_linked_issues.join(", ")}). It can't be resolved until they're done, unless you override.</div>
      )}
      {d.type === "ticket" && linkedIssues.length > 0 && d.open_linked_issues.length === 0 && !["resolved", "closed"].includes(d.status) && (
        <div className="banner ok">✓ All linked issues are finished. This ticket is ready to resolve.</div>
      )}

      <div className="detail">
        <div className="stack" style={{ gap: 16 }}>
          <div>
            {editable ? (
              <input className="title-input" value={title} aria-label="Title" onChange={(e) => setTitle(e.target.value)}
                onBlur={() => title.trim() && title.trim() !== d.title ? update({ title }) : setTitle(d.title)}
                onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />
            ) : <h1>{d.title}</h1>}
          </div>

          <div className="card">
            <div className="card-head"><h3 className="grow">Description</h3>
              {editable && !editingDesc && <button className="btn ghost sm" onClick={() => { setDesc(d.description); setEditingDesc(true); }}>Edit</button>}
            </div>
            <div className="card-pad">
              {editingDesc ? (
                <div className="stack">
                  <textarea className="textarea" rows={6} value={desc} onChange={(e) => setDesc(e.target.value)} autoFocus />
                  <div className="row" style={{ justifyContent: "flex-end" }}>
                    <button className="btn" onClick={() => setEditingDesc(false)}>Cancel</button>
                    <button className="btn primary" onClick={async () => { await update({ description: desc }); setEditingDesc(false); }}>Save</button>
                  </div>
                </div>
              ) : d.description ? <div className="desc">{d.description}</div> : <div className="faint">No description.</div>}
            </div>
          </div>

          <LinksCard d={d} slug={slug} itemKey={key} editable={editable} />

          <div className="card">
            <div className="card-head"><h3>Activity</h3></div>
            <Timeline comments={comments.data ?? []} activity={activity.data ?? []}
              canDelete={(c) => !!me && (sameId(c.author?.id, me.id) || can("admin"))}
              onDelete={(c) => act(() => backend.deleteComment(slug, c.id), "Comment deleted")} />
            {editable && <CommentBox isTicket={d.type === "ticket"} customerName={d.customer} onSubmit={(body, internal) => act(() => backend.addComment(slug, key, body, internal))} />}
          </div>
        </div>

        <div className="stack" style={{ gap: 16, position: "sticky", top: 16 }}>
          <div className="card props">
            <div className="prop"><span>Status</span>
              {editable ? (
                <select className="select" value={d.status} onChange={(e) => update({ status: e.target.value })} aria-label="Status">
                  {statusOptions.map((s) => <option key={s} value={s}>{label(s)}</option>)}
                </select>
              ) : <StatusPill status={d.status} />}
            </div>
            <div className="prop"><span>Priority</span>
              {editable ? (
                <select className="select" value={d.priority} onChange={(e) => update({ priority: e.target.value })} aria-label="Priority">
                  {PRIORITIES.map((p) => <option key={p} value={p}>{label(p)}</option>)}
                </select>
              ) : <Priority p={d.priority} />}
            </div>
            <div className="prop"><span>Team</span>
              {editable ? <TeamSelect teams={teams} value={d.team?.id} onChange={changeTeam} /> : <span>{d.team?.name ?? "—"}</span>}
            </div>
            <div className="prop"><span>Owner</span>
              {editable ? <OwnerSelect members={members} teams={teams} teamId={d.team?.id} value={d.owner?.id} onChange={(v) => update({ owner_id: v || null })} /> : <Person user={d.owner} />}
            </div>
            {d.type === "ticket" && (
              <div className="prop"><span>Customer</span>
                {editable ? (
                  <input className="input" value={customer} placeholder="—" onChange={(e) => setCustomer(e.target.value)}
                    onBlur={() => customer !== (d.customer ?? "") && update({ customer: customer || null })} aria-label="Customer" />
                ) : <span>{d.customer ?? "—"}</span>}
              </div>
            )}
            <div className="prop"><span>Reporter</span><Person user={d.reporter} empty="—" /></div>
            <div className="prop"><span>Created</span><span title={fullDate(d.created_at)}>{timeAgo(d.created_at)}</span></div>
            <div className="prop"><span>Updated</span><span title={fullDate(d.updated_at)}>{timeAgo(d.updated_at)}</span></div>
            {d.closed_at && <div className="prop"><span>Closed</span><span title={fullDate(d.closed_at)}>{timeAgo(d.closed_at)}</span></div>}
          </div>
          {d.sla && <SlaPanel sla={d.sla} />}
          {d.team && d.owner == null && editable && (
            <p className="faint" style={{ fontSize: 12, margin: "-6px 4px 0" }}>Owners are limited to members of the {d.team.name} team.</p>
          )}
          {can("admin") && <button className="btn danger" onClick={remove}>Delete {d.type}</button>}
        </div>
      </div>
    </div>
  );
}

/* links are their own component so typing in the form survives live refreshes */
function LinksCard({ d, slug, itemKey, editable }: { d: WorkDetail; slug: string; itemKey: string; editable: boolean }) {
  const act = useAction();
  const [adding, setAdding] = useState(false);
  const [type, setType] = useState("blocks");
  const [dir, setDir] = useState<"out" | "in">("in");
  const [target, setTarget] = useState("");
  const all = useQuery({ queryKey: ["items", slug, "all-for-links"], queryFn: () => backend.listItems(slug, { sort: "updated" }), enabled: adding });
  const candidates = useMemo(() => (all.data?.items ?? []).filter((i) => i.key !== itemKey && !d.links.some((l) => l.item.key === i.key)), [all.data, d.links, itemKey]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const t = target.trim().split(/\s/)[0].toUpperCase();
    // "is blocked by X" is stored as X blocks this item, so both sides read correctly.
    const res = dir === "out" || type === "relates_to"
      ? await act(() => backend.addLink(slug, itemKey, t, type), "Linked")
      : await act(() => backend.addLink(slug, t, itemKey, type), "Linked");
    if (res.ok) { setTarget(""); setAdding(false); }
  }
  const choice = `${dir}:${type}`;
  return (
    <div className="card">
      <div className="card-head"><h3 className="grow">Links ({d.links.length})</h3>
        {editable && !adding && <button className="btn ghost sm" onClick={() => setAdding(true)}>+ Link item</button>}
      </div>
      {adding && (
        <form className="row" style={{ padding: "10px 16px", borderBottom: "1px solid var(--border)", flexWrap: "wrap" }} onSubmit={submit}>
          <span className="muted" style={{ fontSize: 13 }}>{d.key}</span>
          <select className="select" value={choice} aria-label="Link type" onChange={(e) => { const [a, b] = e.target.value.split(":"); setDir(a as "out" | "in"); setType(b); }}>
            {Object.entries(LINK_TYPES).flatMap(([t, [o, i]]) => t === "relates_to"
              ? [<option key={t} value={`out:${t}`}>{o}</option>]
              : [<option key={`in${t}`} value={`in:${t}`}>{i}</option>, <option key={`out${t}`} value={`out:${t}`}>{o}</option>])}
          </select>
          <input className="input grow" list="link-candidates" placeholder="Key, e.g. ISS-3" value={target} onChange={(e) => setTarget(e.target.value)} required autoFocus aria-label="Item to link" />
          <datalist id="link-candidates">{candidates.map((c) => <option key={c.key} value={c.key}>{c.title}</option>)}</datalist>
          <button className="btn primary">Link</button>
          <button type="button" className="btn ghost" onClick={() => setAdding(false)}>Cancel</button>
        </form>
      )}
      {d.links.length === 0 && !adding ? (
        <div className="faint" style={{ padding: "14px 16px" }}>{d.type === "ticket" ? "Link the issues engineering is working on for this ticket." : "Link the customer tickets this issue affects."}</div>
      ) : d.links.map((l) => (
        <div className="link-row" key={String(l.id)}>
          <span className="link-label">{l.label}</span>
          <TypeDot type={l.item.type} />
          <RouterLink className="key" to={`/o/${slug}/items/${l.item.key}`}>{l.item.key}</RouterLink>
          <RouterLink className="grow ellipsis" to={`/o/${slug}/items/${l.item.key}`}>{l.item.title}</RouterLink>
          <StatusPill status={l.item.status} />
          <span className="hide-sm"><Avatar user={l.item.owner} /></span>
          {editable && <button className="btn ghost sm" title="Remove link" aria-label={`Remove link to ${l.item.key}`} onClick={() => act(() => backend.removeLink(slug, l.id), "Link removed")}>✕</button>}
        </div>
      ))}
    </div>
  );
}

function describe(a: Activity): string {
  const v = (x: string | null) => (x ? label(x) : "none");
  switch (a.action) {
    case "created": return "created this item";
    case "status_changed": return `changed status from ${v(a.old_value)} to ${v(a.new_value)}`;
    case "field_changed":
      if (a.field === "owner") return a.new_value ? `assigned it to ${a.new_value}` : `unassigned ${a.old_value ?? "the owner"}`;
      if (a.field === "team") return a.new_value ? `moved it to the ${a.new_value} team` : `removed it from ${a.old_value ?? "its team"}`;
      if (a.field === "description") return "edited the description";
      if (a.field === "title") return `renamed it to “${a.new_value}”`;
      if (a.field === "priority") return `changed priority from ${v(a.old_value)} to ${v(a.new_value)}`;
      if (a.field === "customer") return a.new_value ? `set customer to ${a.new_value}` : "cleared the customer";
      return `changed ${a.field}`;
    case "link_added": return `linked: ${a.new_value}`;
    case "link_removed": return `removed link: ${a.old_value}`;
    case "linked_issue_done": return `completed linked issue ${a.new_value}`;
    case "first_response": return "sent the first response";
    case "customer_replied": return "replied from the customer portal";
    case "override": return `overrode the linked-issue check (${a.new_value})`;
    default: return a.action.replace(/_/g, " ");
  }
}

function Timeline({ comments, activity, canDelete, onDelete }: {
  comments: Comment[]; activity: Activity[]; canDelete: (c: Comment) => boolean; onDelete: (c: Comment) => void;
}) {
  const entries = [
    ...comments.map((c) => ({ at: c.created_at, c, a: null as Activity | null })),
    ...activity.filter((a) => a.action !== "commented").map((a) => ({ at: a.created_at, c: null as Comment | null, a })),
  ].sort((x, y) => x.at.localeCompare(y.at));
  if (!entries.length) return <div className="faint" style={{ padding: "14px 16px" }}>No activity yet.</div>;
  return (
    <div className="timeline">
      {entries.map((e) => e.c ? (
        <div className="tl-item" key={`c${e.c.id}`}>
          <Avatar user={e.c.author} />
          <div className={`tl-comment${e.c.internal ? " internal" : ""}`}>
            <div className="row"><strong>{e.c.author?.name ?? "Someone"}</strong>{e.c.internal && <span className="note-tag">Internal note</span>}<span className="faint" title={fullDate(e.c.created_at)}>{timeAgo(e.c.created_at)}</span>
              <span className="grow" />{canDelete(e.c) && <button className="btn ghost sm" onClick={() => onDelete(e.c!)}>Delete</button>}
            </div>
            <div className="body">{e.c.body}</div>
          </div>
        </div>
      ) : (
        <div className="tl-item" key={`a${e.a!.id}`}>
          <Avatar user={e.a!.actor} size={20} />
          <div className="muted"><span style={{ color: "var(--text)", fontWeight: 500 }}>{e.a!.actor?.name ?? "Someone"}</span> {describe(e.a!)} <span className="faint" title={fullDate(e.a!.created_at)}>· {timeAgo(e.a!.created_at)}</span></div>
        </div>
      ))}
    </div>
  );
}

function CommentBox({ onSubmit, isTicket, customerName }: {
  onSubmit: (body: string, internal: boolean) => Promise<{ ok: boolean }>; isTicket: boolean; customerName: string | null;
}) {
  const [body, setBody] = useState("");
  const [internal, setInternal] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <form className="stack" style={{ padding: "0 16px 16px" }} onSubmit={async (e) => {
      e.preventDefault();
      if (!body.trim()) return;
      setBusy(true);
      if ((await onSubmit(body, isTicket && internal)).ok) setBody("");
      setBusy(false);
    }}>
      {isTicket && (
        <div className="seg" role="group" aria-label="Reply type" style={{ alignSelf: "flex-start" }}>
          <button type="button" className={!internal ? "on" : ""} onClick={() => setInternal(false)}>Reply to customer</button>
          <button type="button" className={internal ? "on" : ""} onClick={() => setInternal(true)}>Internal note</button>
        </div>
      )}
      <textarea className="textarea" rows={3} value={body} onChange={(e) => setBody(e.target.value)} aria-label="Comment"
        style={internal && isTicket ? { background: "var(--warn-soft)" } : undefined}
        placeholder={!isTicket ? "Add a comment for the team…" : internal ? "Only your team sees internal notes…" : `Reply${customerName ? ` to ${customerName}` : ""}. Visible in the customer portal…`} />
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="btn primary" disabled={busy || !body.trim()}>{!isTicket ? "Comment" : internal ? "Add note" : "Send reply"}</button>
      </div>
    </form>
  );
}
