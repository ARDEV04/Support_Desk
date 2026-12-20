import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { backend } from "../backend";
import { useOrg } from "../hooks";
import { STATUSES } from "../rules";
import { SlaBadge } from "../components/Sla";
import { Loading, StatusPill, TypeDot, timeAgo } from "../ui";

export default function OverviewPage() {
  const { slug, org } = useOrg();
  const navigate = useNavigate();
  const stats = useQuery({ queryKey: ["stats", slug], queryFn: () => backend.stats(slug) });
  const alerts = useQuery({ queryKey: ["items", slug, "sla-alerts"], queryFn: () => backend.listItems(slug, { type: "ticket", state: "open", sla: "breached,at_risk", sort: "sla" }) });
  const recent = useQuery({ queryKey: ["items", slug, "recent"], queryFn: () => backend.listItems(slug, { sort: "updated" }) });

  if (!stats.data) return <Loading />;
  const s = stats.data;
  const cards: [string, number, string][] = [
    ["Open tickets", s.open_tickets, "tickets?state=open"],
    ["Open issues", s.open_issues, "issues?state=open"],
    ["Assigned to me", s.my_open, "mine"],
    ["Unassigned", s.unassigned_open, "tickets?owner=none&state=open"],
    ["SLA breached", s.sla_breached, "alerts?sla=breached"],
    ["SLA at risk", s.sla_at_risk, "alerts?sla=at_risk"],
  ];

  const breakdown = (title: string, data: Record<string, number>, order: string[], to: string) => {
    const max = Math.max(1, ...Object.values(data));
    return (
      <div className="card">
        <div className="card-head"><h2 className="grow">{title}</h2><Link className="btn ghost sm" to={to}>View all →</Link></div>
        <div className="card-pad" style={{ paddingTop: 10 }}>
          {order.map((st) => (
            <div className="bar-row" key={st}>
              <StatusPill status={st} />
              <div className="bar"><span style={{ width: `${(data[st] / max) * 100}%` }} /></div>
              <span className="muted" style={{ textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{data[st]}</span>
            </div>
          ))}
        </div>
      </div>
    );
  };

  const list = (items: typeof recent.data, empty: string, sla = false) =>
    !items ? <Loading /> : items.items.length === 0 ? <div className="empty">{empty}</div> : (
      <table className="table fixed"><colgroup><col style={{ width: 96 }} /><col /><col style={{ width: sla ? 120 : 150 }} /><col className="hide-sm" style={{ width: 110 }} /></colgroup><tbody>
        {items.items.slice(0, 6).map((i) => (
          <tr key={i.key} className="click" onClick={() => navigate(`/o/${slug}/items/${i.key}`)}>
            <td style={{ width: 90 }}><span className="row" style={{ gap: 6 }}><TypeDot type={i.type} /><span className="key">{i.key}</span></span></td>
            <td title={i.title}>{i.priority === "urgent" && <span style={{ color: "var(--danger)", fontWeight: 700 }} title="Urgent">! </span>}{i.title}</td>
            <td>{sla ? <SlaBadge sla={i.sla} /> : <StatusPill status={i.status} />}</td>
            <td className="hide-sm faint">{sla ? (i.owner?.name ?? "Unassigned") : timeAgo(i.updated_at)}</td>
          </tr>
        ))}
      </tbody></table>
    );

  return (
    <div className="page">
      <div className="page-head"><h1 className="grow">{org?.name}</h1></div>
      <div className="stats">
        {cards.map(([t, v, to]) => (
          <Link key={t} to={`/o/${slug}/${to}`} className="card stat">
            <div className="muted" style={{ fontSize: 13 }}>{t}</div>
            <div className="v" style={t === "SLA breached" && v > 0 ? { color: "var(--danger)" } : t === "SLA at risk" && v > 0 ? { color: "var(--warn)" } : undefined}>{v}</div>
          </Link>
        ))}
      </div>
      <div className="grid-2" style={{ marginBottom: 16 }}>
        {breakdown("Tickets by status", s.tickets_by_status, STATUSES.ticket, `/o/${slug}/tickets`)}
        {breakdown("Issues by status", s.issues_by_status, STATUSES.issue, `/o/${slug}/issues`)}
      </div>
      <div className="grid-2">
        <div className="card"><div className="card-head"><h2 className="grow">SLA alerts</h2><Link className="btn ghost sm" to={`/o/${slug}/alerts`}>View all →</Link></div>{list(alerts.data, "No breaches or near-misses. Every open ticket is on track.", true)}</div>
        <div className="card"><div className="card-head"><h2>Recently updated</h2></div>{list(recent.data, "No work items yet. Create your first ticket.")}</div>
      </div>
    </div>
  );
}
