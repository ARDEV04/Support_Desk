import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { backend, live } from "../backend";
import { Loading, errMsg } from "../ui";

export default function HomePage() {
  const [params] = useSearchParams();
  const wantsNew = params.get("new") === "1";
  const orgs = useQuery({ queryKey: ["orgs"], queryFn: () => backend.listOrgs() });
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState<"" | "create" | "demo">("");
  const [error, setError] = useState("");

  if (orgs.isLoading) return <Loading />;
  if (!wantsNew && !busy && orgs.data && orgs.data.length > 0) return <Navigate to={`/o/${orgs.data[0].slug}`} replace />;

  async function run(kind: "create" | "demo", fn: () => Promise<{ slug: string }>) {
    setBusy(kind);
    setError("");
    try {
      const org = await fn();
      await qc.invalidateQueries();
      navigate(`/o/${org.slug}`);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy("");
    }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); void run("create", () => backend.createOrg(name)); };

  return (
    <div className="center-screen">
      <div className="card auth-card stack" style={{ width: "min(460px, 100%)" }}>
        <div className="brand" style={{ padding: 0 }}><span className="brand-mark">S</span>SupportDesk</div>
        <div>
          <h1>Create an organization</h1>
          <p className="muted" style={{ margin: "4px 0 0" }}>
            Everything (tickets, issues, teams, members) lives inside an organization. You'll be its admin.
          </p>
        </div>
        <form className="stack" onSubmit={submit}>
          <label className="field">Organization name
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Acme Support" minLength={2} required autoFocus />
          </label>
          <button className="btn primary" disabled={!!busy}>{busy === "create" ? "Creating…" : "Create organization"}</button>
        </form>
        {live && (
          <>
            <div className="row faint" style={{ fontSize: 12 }}><hr className="grow" style={{ border: 0, borderTop: "1px solid var(--border)" }} />or<hr className="grow" style={{ border: 0, borderTop: "1px solid var(--border)" }} /></div>
            <button className="btn" disabled={!!busy} onClick={() => run("demo", () => live!.createDemo())}>
              {busy === "demo" ? "Setting up sample data…" : "Create a demo workspace with sample tickets"}
            </button>
          </>
        )}
        {error && <div className="banner warn" style={{ margin: 0 }}>{error}</div>}
        {wantsNew && orgs.data && orgs.data.length > 0 && (
          <button className="btn ghost" onClick={() => navigate(-1)}>Cancel</button>
        )}
      </div>
    </div>
  );
}
