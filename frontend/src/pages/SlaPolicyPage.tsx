import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { backend, type SlaPolicyRow } from "../backend";
import { useAction, useOrg } from "../hooks";
import { label } from "../rules";
import { Loading, Priority } from "../ui";

type Unit = "m" | "h" | "d";
const UNIT_MIN: Record<Unit, number> = { m: 1, h: 60, d: 1440 };
const split = (min: number): [number, Unit] => (min % 1440 === 0 ? [min / 1440, "d"] : min % 60 === 0 ? [min / 60, "h"] : [min, "m"]);

export default function SlaPolicyPage() {
  const { slug, can } = useOrg();
  const act = useAction();
  const q = useQuery({ queryKey: ["sla", slug], queryFn: () => backend.getSla(slug) });
  const [rows, setRows] = useState<{ priority: string; r: [number, Unit]; x: [number, Unit] }[]>([]);
  const editable = can("admin");
  useEffect(() => {
    if (q.data) setRows(q.data.map((p) => ({ priority: p.priority, r: split(p.response_minutes), x: split(p.resolution_minutes) })));
  }, [q.data]);

  const toRows = (): SlaPolicyRow[] => rows.map((p) => ({
    priority: p.priority, response_minutes: p.r[0] * UNIT_MIN[p.r[1]], resolution_minutes: p.x[0] * UNIT_MIN[p.x[1]],
  }));
  const set = (i: number, which: "r" | "x", v: [number, Unit]) => setRows((rs) => rs.map((row, j) => (j === i ? { ...row, [which]: v } : row)));

  const field = (i: number, which: "r" | "x") => {
    const [n, u] = rows[i][which];
    const name = `${label(rows[i].priority)} ${which === "r" ? "first response" : "resolution"}`;
    return editable ? (
      <span className="row" style={{ gap: 4 }}>
        <input className="input" type="number" min={1} value={n} aria-label={`${name} amount`} onChange={(e) => set(i, which, [Math.max(1, Number(e.target.value) || 1), u])} />
        <select className="select" value={u} aria-label={`${name} unit`} onChange={(e) => set(i, which, [n, e.target.value as Unit])}>
          <option value="m">minutes</option><option value="h">hours</option><option value="d">days</option>
        </select>
      </span>
    ) : <span>{n} {u === "m" ? "minutes" : u === "h" ? "hours" : "days"}</span>;
  };

  return (
    <div className="page" style={{ maxWidth: 820 }}>
      <div className="page-head"><h1 className="grow">SLA policy</h1></div>
      <p className="muted" style={{ marginTop: -8 }}>
        Targets for customer tickets, by priority. <strong>First response</strong> stops when an agent posts a public reply (internal notes don't count).
        {" "}<strong>Resolution</strong> stops when the ticket is resolved or closed, and is paused while it's waiting on the customer.
        Tickets turn <span className="sla sla-at_risk">At risk</span> when less than 25% of the time is left.
      </p>
      <div className="card">
        {q.isLoading || !rows.length ? <Loading /> : (
          <table className="table policy">
            <thead><tr><th>Priority</th><th>First response within</th><th>Resolve within</th></tr></thead>
            <tbody>{rows.map((p, i) => (
              <tr key={p.priority}><td><Priority p={p.priority} /></td><td>{field(i, "r")}</td><td>{field(i, "x")}</td></tr>
            ))}</tbody>
          </table>
        )}
      </div>
      {editable && (
        <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
          <button className="btn primary" onClick={() => act(() => backend.setSla(slug, toRows()), "SLA policy saved")}>Save policy</button>
        </div>
      )}
      {!editable && <p className="faint" style={{ fontSize: 12 }}>Only admins can change the policy.</p>}
    </div>
  );
}
