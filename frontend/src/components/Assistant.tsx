import { Fragment, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { backend } from "../backend";
import { Icon } from "../icons";
import { errMsg } from "../ui";

type ActionState = "pending" | "busy" | "done" | "cancelled" | "failed";
interface Action { id: number; summary: string; state: ActionState; note?: string }
interface Message { id: number; role: "user" | "assistant"; content: string; actions?: Action[]; error?: boolean }

const SUGGESTIONS = ["Overview", "Breached tickets", "Unassigned tickets", "My tickets"];
const MAX_SENT = 4000; // the API's limit per message

/** What the model gets to see of an earlier turn, including what happened to proposed changes. */
const forHistory = (m: Message) => ({
  role: m.role,
  content: [m.content, ...(m.actions ?? []).map((a) => `[Change "${a.summary}": ${a.state}]`)].join("\n").slice(0, MAX_SENT),
});

/** Item keys in replies link to the item. */
function Linked({ text, slug }: { text: string; slug: string }) {
  return (
    <>
      {text.split(/\b((?:TKT|ISS)-\d+)\b/g).map((part, i) =>
        i % 2 ? <Link key={i} to={`/o/${slug}/items/${part}`}>{part}</Link> : <Fragment key={i}>{part}</Fragment>)}
    </>
  );
}

/** Chat button in the corner of every staff page. */
export default function Assistant({ slug }: { slug: string }) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [aiDown, setAiDown] = useState(false);
  const qc = useQueryClient();
  const nextId = useRef(1);
  const log = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const info = useQuery({ queryKey: ["assistant", slug], queryFn: () => backend.assistantInfo(slug), enabled: open, staleTime: Infinity });

  useEffect(() => { if (open) input.current?.focus(); }, [open]);
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight }); }, [messages, sending, open]);

  async function send(text: string) {
    const content = text.trim();
    if (!content || sending) return;
    const mine: Message = { id: nextId.current++, role: "user", content };
    const history = [...messages.filter((m) => !m.error), mine].slice(-10).map(forHistory);
    setMessages((all) => [...all, mine]);
    setDraft("");
    setSending(true);
    try {
      const r = await backend.assistantChat(slug, history);
      setAiDown(!!info.data?.ai && !r.ai);
      setMessages((all) => [...all, {
        id: nextId.current++, role: "assistant", content: r.reply,
        actions: r.actions.map((a) => ({ ...a, state: "pending" as const })),
      }]);
    } catch (e) {
      setMessages((all) => [...all, { id: nextId.current++, role: "assistant", content: errMsg(e), error: true }]);
    } finally {
      setSending(false);
    }
  }

  async function decide(actionId: number, approve: boolean) {
    const update = (state: ActionState, note?: string) =>
      setMessages((all) => all.map((m) => ({ ...m, actions: m.actions?.map((a) => (a.id === actionId ? { ...a, state, note } : a)) })));
    update("busy");
    try {
      const r = await backend.assistantDecide(slug, actionId, approve);
      update(approve ? "done" : "cancelled", r.result);
    } catch (e) {
      update("failed", errMsg(e));
    }
    if (approve) await qc.invalidateQueries();
  }

  const mode = !info.data ? "" : info.data.ai && !aiDown ? "AI" : "Command mode";

  return (
    <div className="assistant" onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
      {open && (
        <section className="chat" role="dialog" aria-label="Assistant">
          <header className="chat-head">
            <div className="grow"><h2>Assistant</h2><span className="faint">{mode}</span></div>
            <button className="btn ghost sm" onClick={() => setOpen(false)} aria-label="Close chat">✕</button>
          </header>
          <div className="chat-log" ref={log} aria-live="polite">
            {messages.length === 0 && (
              <div className="stack">
                <div className="bubble staff">Ask about tickets and issues, or ask me to reply, assign or update one. Nothing changes until you approve it.</div>
                <div className="chat-chips">
                  {SUGGESTIONS.map((s) => <button key={s} className="btn sm" onClick={() => void send(s)}>{s}</button>)}
                </div>
              </div>
            )}
            {messages.map((m) => (
              <Fragment key={m.id}>
                <div className={`bubble ${m.role === "user" ? "me" : "staff"}${m.error ? " error" : ""}`}>
                  {m.role === "user" ? m.content : <Linked text={m.content} slug={slug} />}
                </div>
                {m.actions?.map((a) => (
                  <div key={a.id} className={`chat-action ${a.state}`}>
                    <div><Linked text={a.summary} slug={slug} /></div>
                    {a.state === "pending" || a.state === "busy" ? (
                      <div className="row">
                        <button className="btn primary sm" disabled={a.state === "busy"} onClick={() => void decide(a.id, true)}>Approve</button>
                        <button className="btn sm" disabled={a.state === "busy"} onClick={() => void decide(a.id, false)}>Cancel</button>
                      </div>
                    ) : (
                      <div className="chat-result">{a.state === "done" ? "✓ " : ""}<Linked text={a.note ?? ""} slug={slug} /></div>
                    )}
                  </div>
                ))}
              </Fragment>
            ))}
            {sending && <div className="bubble staff faint">Working…</div>}
          </div>
          <form className="chat-input" onSubmit={(e) => { e.preventDefault(); void send(draft); }}>
            <textarea ref={input} className="textarea grow" rows={1} maxLength={2000} value={draft} placeholder="Type a message…"
              aria-label="Message" onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(draft); } }} />
            <button className="btn primary" disabled={sending || !draft.trim()}>Send</button>
          </form>
        </section>
      )}
      <button className="chat-fab" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        aria-label={open ? "Close assistant" : "Open assistant"} title="Assistant">
        <Icon name={open ? "close" : "chat"} size={24} />
      </button>
    </div>
  );
}
