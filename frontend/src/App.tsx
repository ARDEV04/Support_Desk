import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { backend, live } from "./backend";
import { useMe, useOrg, useSignOut } from "./hooks";
import { Avatar, Spinner, errMsg } from "./ui";
import { Icon } from "./icons";
import Assistant from "./components/Assistant";
import AuthPage from "./pages/AuthPage";
import HomePage from "./pages/HomePage";
import OverviewPage from "./pages/OverviewPage";
import WorkListPage from "./pages/WorkListPage";
import WorkDetailPage from "./pages/WorkDetailPage";
import MembersPage from "./pages/MembersPage";
import TeamsPage from "./pages/TeamsPage";
import PortalPage from "./pages/PortalPage";
import SlaPolicyPage from "./pages/SlaPolicyPage";

export default function App() {
  const qc = useQueryClient();
  const me = useMe();

  // Live mode: other people's changes arrive through the database; refresh views when they do.
  useEffect(() => backend.subscribe(() => void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "me" })), [qc]);

  if (me.isLoading) return <div className="center-screen"><div className="stack" style={{ alignItems: "center" }}><Spinner /><span className="muted">Connecting…</span></div></div>;
  if (me.error) return <div className="center-screen"><div className="card card-pad" style={{ maxWidth: 440 }}><h2>Can't reach the workspace</h2><p className="muted">{errMsg(me.error)}</p></div></div>;
  if (!me.data) return <AuthPage />;

  return (
    <Routes>
      <Route path="/" element={<HomePage />} />
      <Route path="/o/:slug/*" element={<OrgShell />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function OrgShell() {
  const { slug, org, error, isLoading } = useOrg();
  const me = useMe().data!;
  const navigate = useNavigate();
  const signOut = useSignOut();
  const orgs = useQuery({ queryKey: ["orgs"], queryFn: () => backend.listOrgs() });
  const isCustomer = org?.role === "customer";
  const stats = useQuery({ queryKey: ["stats", slug], queryFn: () => backend.stats(slug), enabled: !!org && !isCustomer, refetchInterval: 60000 });

  if (isLoading) return <div className="center-screen"><Spinner /></div>;
  if (error || !org) return <Navigate to="/" replace />;
  if (isCustomer) return <PortalPage org={org} />;

  const alerts = (stats.data?.sla_breached ?? 0) + (stats.data?.sla_at_risk ?? 0);
  const nav = (to: string, text: string, icon: string, count?: number, alert = false) => (
    <NavLink to={`/o/${slug}${to}`} end={to === ""} className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}>
      <Icon name={icon} />{text}
      {count != null && count > 0 && <span className={`count${alert ? " alert" : ""}`}>{count}</span>}
    </NavLink>
  );

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand"><span className="brand-mark">S</span>SupportDesk</div>
        <select className="select" style={{ marginBottom: 10 }} value={slug} aria-label="Organization"
          onChange={(e) => e.target.value === "__new" ? navigate("/?new=1") : navigate(`/o/${e.target.value}`)}>
          {orgs.data?.map((o) => <option key={String(o.id)} value={o.slug}>{o.name}</option>)}
          <option value="__new">+ New organization…</option>
        </select>
        {nav("", "Overview", "overview")}
        {nav("/tickets", "Tickets", "ticket", stats.data?.open_tickets)}
        {nav("/issues", "Issues", "issue", stats.data?.open_issues)}
        {nav("/mine", "My work", "mine", stats.data?.my_open)}
        {nav("/alerts", "SLA alerts", "alert", alerts, (stats.data?.sla_breached ?? 0) > 0)}
        <h3 className="nav-section">Organization</h3>
        {nav("/teams", "Teams", "teams")}
        {nav("/members", "Members", "members")}
        {nav("/sla", "SLA policy", "clock")}
        <div className="sidebar-foot">
          <Avatar user={me} size={26} />
          <div className="grow" style={{ lineHeight: 1.25 }}>
            <div className="ellipsis" style={{ fontWeight: 500 }}>{me.name}</div>
            <div className="faint" style={{ fontSize: 12, textTransform: "capitalize" }}>{org.role}</div>
          </div>
          {!live && <button className="btn ghost sm" title="Sign out" aria-label="Sign out" onClick={() => { signOut(); navigate("/"); }}><Icon name="logout" /></button>}
        </div>
      </aside>
      <main className="main">
        <Routes>
          <Route index element={<OverviewPage />} />
          <Route path="tickets" element={<WorkListPage kind="ticket" />} />
          <Route path="issues" element={<WorkListPage kind="issue" />} />
          <Route path="mine" element={<WorkListPage kind="mine" />} />
          <Route path="alerts" element={<WorkListPage kind="alerts" />} />
          <Route path="sla" element={<SlaPolicyPage />} />
          <Route path="items/:key" element={<WorkDetailPage />} />
          <Route path="members" element={<MembersPage />} />
          <Route path="teams" element={<TeamsPage />} />
          <Route path="*" element={<Navigate to="" replace />} />
        </Routes>
      </main>
      <Assistant key={slug} slug={slug} />
    </div>
  );
}
