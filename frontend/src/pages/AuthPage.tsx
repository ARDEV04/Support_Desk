import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { backend } from "../backend";
import { errMsg } from "../ui";

export default function AuthPage() {
  const qc = useQueryClient();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const user = mode === "login" ? await backend.login(email, password) : await backend.register(name, email, password);
      qc.setQueryData(["me"], user);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="center-screen">
      <form className="card auth-card stack" onSubmit={submit}>
        <div className="brand" style={{ padding: 0 }}><span className="brand-mark">S</span>SupportDesk</div>
        <div>
          <h1>{mode === "login" ? "Sign in" : "Create your account"}</h1>
          <p className="muted" style={{ margin: "4px 0 0" }}>Tickets, issues and teams for your whole organization.</p>
        </div>
        {mode === "register" && (
          <label className="field">Name<input className="input" value={name} onChange={(e) => setName(e.target.value)} required autoFocus /></label>
        )}
        <label className="field">Email<input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus={mode === "login"} /></label>
        <label className="field">Password<input className="input" type="password" minLength={mode === "register" ? 8 : 1} value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
        {error && <div className="banner warn" style={{ margin: 0 }}>{error}</div>}
        <button className="btn primary" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button>
        <div className="muted" style={{ fontSize: 13, textAlign: "center" }}>
          {mode === "login" ? "New here? " : "Already have an account? "}
          <button type="button" className="btn ghost sm" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>
            {mode === "login" ? "Create an account" : "Sign in"}
          </button>
        </div>
        {mode === "login" && <p className="faint" style={{ fontSize: 12, margin: 0, textAlign: "center" }}>Demo data: asha@acme.example.com / password123</p>}
      </form>
    </div>
  );
}
