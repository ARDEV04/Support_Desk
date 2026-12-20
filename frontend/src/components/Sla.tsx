import { useEffect, useState } from "react";
import { fmtDuration, fmtTarget, liveClock, liveSla, toDate, type Sla, type SlaClock, type SlaState } from "../rules";

/** Re-render every 30s so countdowns stay honest while the page is open. */
export function useNow(ms = 30000) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(t);
  }, [ms]);
  return now;
}

const STATE_LABEL: Record<SlaState, string> = {
  breached: "Breached", at_risk: "At risk", on_track: "On track", paused: "Paused", met: "Met",
};

function clockText(c: SlaClock, state: SlaState, now: number) {
  const due = toDate(c.due_at).getTime();
  if (c.met_at) {
    const took = toDate(c.met_at).getTime() - (due - c.target_minutes * 60000);
    return state === "met" ? `Met in ${fmtDuration(took)}` : `Missed by ${fmtDuration(toDate(c.met_at).getTime() - due)}`;
  }
  if (state === "paused") return "Paused · waiting on customer";
  return due < now ? `Overdue by ${fmtDuration(now - due)}` : `Due in ${fmtDuration(due - now)}`;
}

/** Compact badge for lists: the most urgent running clock. */
export function SlaBadge({ sla }: { sla: Sla | null | undefined }) {
  const now = useNow();
  if (!sla) return <span className="faint">—</span>;
  const state = liveSla(sla, now);
  const running = [sla.response, sla.resolution].find((c) => !c.met_at && c.state !== "paused");
  let text = STATE_LABEL[state];
  if (running && (state === "breached" || state === "at_risk" || state === "on_track")) {
    const due = toDate(running.due_at).getTime();
    text = due < now ? `Overdue ${fmtDuration(now - due)}` : `${fmtDuration(due - now)} left`;
  }
  return <span className={`sla sla-${state}`} title={`SLA: ${STATE_LABEL[state]}`}>{text}</span>;
}

/** Both clocks with targets, for the ticket sidebar. */
export function SlaPanel({ sla }: { sla: Sla }) {
  const now = useNow();
  const rows: [string, SlaClock][] = [["First response", sla.response], ["Resolution", sla.resolution]];
  return (
    <div className="card props">
      <div className="row" style={{ padding: "10px 0 4px" }}>
        <h3 className="grow">SLA</h3>
        <span className={`sla sla-${liveSla(sla, now)}`}>{STATE_LABEL[liveSla(sla, now)]}</span>
      </div>
      {rows.map(([label, c]) => {
        const state = liveClock(c, now);
        return (
          <div className="prop" key={label} style={{ gridTemplateColumns: "110px 1fr" }}>
            <span>{label}<br /><span className="faint" style={{ fontSize: 11.5 }}>target {fmtTarget(c.target_minutes)}</span></span>
            <span className={`sla-text sla-${state}`}>{clockText(c, state, now)}</span>
          </div>
        );
      })}
    </div>
  );
}
