import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { backend, live, type Org, type PortalTicketDetail } from "../backend";
import { useAction, useMe, useSignOut } from "../hooks";
import { CUSTOMER_STATUS, PRIORITIES, label } from "../rules";
import { Avatar, Loading, Modal, fullDate, timeAgo, useUI } from "../ui";
import { Icon } from "../icons";

const STATUS_CLASS: Record<string, string> = {
  open: "s-open", in_progress: "s-in_progress", awaiting_customer: "s-awaiting_customer", resolved: "s-resolved", closed: "s-closed",
};
const CustomerStatus = ({ status }: { status: string }) => (
  <span className={`pill ${STATUS_CLASS[status] ?? ""}`}>{CUSTOMER_STATUS[status] ?? label(status)}</span>
);

/** What a customer sees: only their own requests, and only the public side of each conversation. */
export default function PortalPage({ org }: { org: Org }) {
  const me = useMe().data!;
  const signOut = useSignOut();
  const navigate = useNavigate();
  const [open, setOpen] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const list = useQuery({ queryKey: ["portal", org.slug], queryFn: () => backend.portalList(org.slug) });
  const orgs = useQuery({ queryKey: ["orgs"], queryFn: () => backend.listOrgs() });

  return (
    <div className="portal">
      <header className="portal-head">
        <div className="row">
          <span className="brand-mark">S</span>
          <strong className="grow">{org.name} support</strong>
          {orgs.data && orgs.data.length > 1 && (
            <select className="select" value={org.slug} onChange={(e) => navigate(`/o/${e.target.value}`)} aria-label="Organization">
              {orgs.data.map((o) => <option key={String(o.id)} value={o.slug}>{o.name}</option>)}
            </select>
          )}
          <Avatar user={me} size={26} />
          <span className="hide-sm">{me.name}</span>
          {!live && (
            <button className="btn ghost sm" aria-label="Sign out" title="Sign out" onClick={() => { signOut(); navigate("/"); }}>
              <Icon name="logout" />
            </button>
          )}
        </div>
      </header>
      <main className="portal-main">
        {open ? (
          <RequestView slug={org.slug} reqKey={open} onBack={() => setOpen(null)} />
        ) : (
          <>
            <div className="page-head">
              <div className="grow">
                <h1>Your requests</h1>
                <p className="muted" style={{ margin: "4px 0 0" }}>Raise a problem or question and follow it here until it's solved.</p>
              </div>
              <button className="btn primary" onClick={() => setCreating(true)}>+ New request</button>
            </div>
            <div className="card">
              {list.isLoading ? <Loading /> : !list.data?.length ? (
                <div className="empty">You haven't raised any requests yet.</div>
              ) : list.data.map((t) => (
                <div className="req" key={t.key} role="button" tabIndex={0} onClick={() => setOpen(t.key)} onKeyDown={(e) => e.key === "Enter" && setOpen(t.key)}>
                  <span className="key">{t.key}</span>
                  <span className="grow ellipsis" style={{ fontWeight: 500 }}>{t.title}</span>
                  <CustomerStatus status={t.status} />
                  <span className="faint hide-sm" style={{ width: 80, textAlign: "right" }}>{timeAgo(t.updated_at)}</span>
                </div>
              ))}
            </div>
          </>
        )}
      </main>
      {creating && <NewRequest slug={org.slug} onClose={() => setCreating(false)} onCreated={(k) => { setCreating(false); setOpen(k); }} />}
    </div>
  );
}

function NewRequest({ slug, onClose, onCreated }: { slug: string; onClose: () => void; onCreated: (key: string) => void }) {
  const act = useAction();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState("medium");
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    const res = await act(() => backend.portalCreate(slug, { title, description, priority }), "Request sent");
    setBusy(false);
    if (res.ok && res.data) onCreated(res.data.key);
  }
  return (
    <Modal title="New request" onClose={onClose} footer={<>
      <button className="btn" onClick={onClose}>Cancel</button>
      <button className="btn primary" form="new-req" disabled={busy || !title.trim()}>{busy ? "Sending…" : "Send request"}</button>
    </>}>
      <form id="new-req" className="stack" onSubmit={submit}>
        <label className="field">What do you need help with?<input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required autoFocus /></label>
        <label className="field">Details<textarea className="textarea" rows={5} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What happened, what you expected, any error messages…" /></label>
        <label className="field">How urgent is it?
          <select className="select" value={priority} onChange={(e) => setPriority(e.target.value)}>
            {PRIORITIES.map((p) => <option key={p} value={p}>{label(p)}</option>)}
          </select>
        </label>
      </form>
    </Modal>
  );
}

function RequestView({ slug, reqKey, onBack }: { slug: string; reqKey: string; onBack: () => void }) {
  const act = useAction();
  const { confirm } = useUI();
  const q = useQuery({ queryKey: ["portal", slug, reqKey], queryFn: () => backend.portalGet(slug, reqKey) });
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const t: PortalTicketDetail | undefined = q.data;
  if (q.isLoading) return <Loading />;
  if (!t) return <div className="card empty">This request couldn't be found. <button className="btn" onClick={onBack}>Back</button></div>;

  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    const res = await act(() => backend.portalReply(slug, reqKey, body), "Reply sent");
    setBusy(false);
    if (res.ok) setBody("");
  }
  async function close() {
    if (await confirm({ title: "Close this request?", body: "Close it if your problem is solved. You can always raise a new request.", ok: "Close request" }))
      await act(() => backend.portalClose(slug, reqKey), "Request closed");
  }

  return (
    <div className="stack" style={{ gap: 16 }}>
      <button className="btn ghost sm" style={{ alignSelf: "flex-start" }} onClick={onBack}>← All requests</button>
      <div className="row" style={{ alignItems: "flex-start", flexWrap: "wrap" }}>
        <div className="grow">
          <span className="key">{t.key}</span>
          <h1 style={{ marginTop: 2 }}>{t.title}</h1>
          <p className="muted" style={{ margin: "4px 0 0", fontSize: 13 }}>
            Opened {fullDate(t.created_at)} · {t.agent_name ? `Handled by ${t.agent_name}` : "Waiting for an agent"}
          </p>
        </div>
        <CustomerStatus status={t.status} />
      </div>
      {t.status === "awaiting_customer" && <div className="banner warn" style={{ margin: 0 }}>The team is waiting for your reply.</div>}
      {t.status === "resolved" && <div className="banner ok" style={{ margin: 0 }}>Marked as resolved. Reply if something's still wrong, or close the request.</div>}
      <div className="card">
        <div className="convo">
          {t.description && <div className="bubble me">{t.description}</div>}
          {t.timeline.map((e, i) => e.kind === "status" ? (
            <div key={i} className="event">{e.from_staff ? `${e.author_name} changed the status to` : "Status changed to"} {CUSTOMER_STATUS[e.new_status ?? ""] ?? e.new_status} · {timeAgo(e.created_at)}</div>
          ) : (
            <div key={i} className={`bubble ${e.from_staff ? "staff" : "me"}`}>
              <div className="faint" style={{ fontSize: 12, marginBottom: 2 }}>{e.from_staff ? e.author_name : "You"} · {timeAgo(e.created_at)}</div>
              {e.body}
            </div>
          ))}
        </div>
        {t.can_reply ? (
          <form className="stack" style={{ padding: "0 16px 16px" }} onSubmit={send}>
            <textarea className="textarea" rows={3} placeholder="Write a reply…" value={body} onChange={(e) => setBody(e.target.value)} aria-label="Reply" />
            <div className="row" style={{ justifyContent: "flex-end" }}>
              {t.can_close && <button type="button" className="btn" onClick={close}>Close request</button>}
              <button className="btn primary" disabled={busy || !body.trim()}>Send reply</button>
            </div>
          </form>
        ) : <div className="faint" style={{ padding: "0 16px 16px" }}>This request is closed.</div>}
      </div>
    </div>
  );
}
