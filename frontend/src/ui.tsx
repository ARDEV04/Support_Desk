import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { label, type ItemType } from "./rules";
import { ApiError, type User } from "./backend";

/* ---------- formatting ---------- */
export function timeAgo(iso: string | null | undefined) {
  if (!iso) return "";
  const t = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`).getTime();
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)}d ago`;
  return new Date(t).toLocaleDateString();
}
export const fullDate = (iso: string | null | undefined) =>
  iso ? new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`).toLocaleString() : "—";
export const errMsg = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : "Something went wrong");

/* ---------- small visual atoms ---------- */
export const StatusPill = ({ status }: { status: string }) => <span className={`pill s-${status}`}>{label(status)}</span>;
export const Priority = ({ p }: { p: string }) => (
  <span className={`prio p-${p}`}><i><b /><b /><b /></i>{label(p)}</span>
);
export const TypeDot = ({ type }: { type: ItemType }) => (
  <span className={`type-dot ${type}`} title={label(type)}>{type === "ticket" ? "T" : "I"}</span>
);
const COLORS = ["#4f46e5", "#0e9f6e", "#d97706", "#db2777", "#0891b2", "#7c3aed", "#65a30d", "#dc2626"];
export function Avatar({ user, size = 22 }: { user: User | null; size?: number }) {
  if (!user) return <span className="avatar" style={{ width: size, height: size, background: "var(--border-strong)" }} title="Unassigned" />;
  const name = user.name || "?";
  const hash = [...String(user.id)].reduce((a, c) => a + c.charCodeAt(0), 0);
  const initials = name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  return (
    <span className="avatar" title={name} style={{ width: size, height: size, background: COLORS[hash % COLORS.length], fontSize: size * 0.45 }}>
      {initials}
    </span>
  );
}
export const Person = ({ user, empty = "Unassigned" }: { user: User | null; empty?: string }) => (
  <span className="row" style={{ gap: 6, minWidth: 0 }}>
    <Avatar user={user} />
    <span className={`ellipsis ${user ? "" : "faint"}`}>{user ? user.name : empty}</span>
  </span>
);
export const Spinner = () => <div className="spinner" role="status" aria-label="Loading" />;
export const Loading = () => <div className="empty"><div className="row" style={{ justifyContent: "center" }}><Spinner /></div></div>;

/* ---------- modal ---------- */
export function Modal({ title, onClose, children, footer }: { title: string; onClose: () => void; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head"><h2 className="grow">{title}</h2><button className="btn ghost sm" onClick={onClose} aria-label="Close">✕</button></div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

/* ---------- toasts & confirm (no window.confirm: it's blocked in embedded pages) ---------- */
type Toast = { id: number; text: string; kind: "info" | "error" };
type ConfirmReq = { title: string; body: string; ok: string; danger?: boolean; resolve: (v: boolean) => void };
const Ctx = createContext<{ toast: (t: string, kind?: Toast["kind"]) => void; confirm: (o: Omit<ConfirmReq, "resolve">) => Promise<boolean> }>(null!);
export const useUI = () => useContext(Ctx);

export function UIProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [req, setReq] = useState<ConfirmReq | null>(null);
  const toast = useCallback((text: string, kind: Toast["kind"] = "info") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 6000 : 3000);
  }, []);
  const confirm = useCallback((o: Omit<ConfirmReq, "resolve">) => new Promise<boolean>((resolve) => setReq({ ...o, resolve })), []);
  const close = (v: boolean) => { req?.resolve(v); setReq(null); };
  return (
    <Ctx.Provider value={{ toast, confirm }}>
      {children}
      <div className="toasts" aria-live="polite">{toasts.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.text}</div>)}</div>
      {req && (
        <Modal title={req.title} onClose={() => close(false)} footer={<>
          <button className="btn" onClick={() => close(false)}>Cancel</button>
          <button className={`btn ${req.danger ? "danger" : "primary"}`} onClick={() => close(true)} autoFocus>{req.ok}</button>
        </>}>
          <p style={{ margin: 0 }}>{req.body}</p>
        </Modal>
      )}
    </Ctx.Provider>
  );
}
