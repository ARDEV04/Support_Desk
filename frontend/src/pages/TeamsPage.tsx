import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { backend, sameId, type Team, type User } from "../backend";
import { useAction, useMembers, useOrg, useTeams } from "../hooks";
import { Loading, Person, useUI } from "../ui";

export default function TeamsPage() {
  const { slug, can } = useOrg();
  const teams = useTeams();
  const act = useAction();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const isAdmin = can("admin");

  async function create(e: FormEvent) {
    e.preventDefault();
    const res = await act(() => backend.createTeam(slug, name, description), `Team ${name} created`);
    if (res.ok) { setName(""); setDescription(""); }
  }

  return (
    <div className="page" style={{ maxWidth: 1000 }}>
      <div className="page-head"><h1 className="grow">Teams</h1></div>
      <p className="muted" style={{ marginTop: -8 }}>Items can be routed to a team. When an item has a team, only that team's members can own it.</p>
      {isAdmin && (
        <form className="card card-pad row" style={{ marginBottom: 16, flexWrap: "wrap" }} onSubmit={create}>
          <input className="input" placeholder="Team name" value={name} onChange={(e) => setName(e.target.value)} required aria-label="Team name" />
          <input className="input grow" placeholder="What does this team handle?" value={description} onChange={(e) => setDescription(e.target.value)} aria-label="Description" style={{ minWidth: 200 }} />
          <button className="btn primary" disabled={!name.trim()}>Create team</button>
        </form>
      )}
      {teams.isLoading ? <Loading /> : !teams.data?.length ? (
        <div className="card empty">No teams yet.{isAdmin ? " Create one above, e.g. Payments or Platform." : ""}</div>
      ) : (
        <div className="grid-2">{teams.data.map((t) => <TeamCard key={String(t.id)} team={t} slug={slug} isAdmin={isAdmin} />)}</div>
      )}
    </div>
  );
}

function TeamCard({ team, slug, isAdmin }: { team: Team; slug: string; isAdmin: boolean }) {
  const act = useAction();
  const { confirm } = useUI();
  const members = useMembers().data ?? [];
  const addable = members.filter((m) => !team.members.some((u) => sameId(u.id, m.user.id)));

  async function removeMember(u: User) {
    const ok = await confirm({ title: `Remove ${u.name} from ${team.name}?`, body: `Their open items in ${team.name} become unassigned, since owners must be on the item's team.`, ok: "Remove" });
    if (ok) await act(() => backend.removeTeamMember(slug, team.id, u.id));
  }
  async function del() {
    const ok = await confirm({ title: `Delete ${team.name}?`, body: "Items stay, but they'll no longer belong to a team.", ok: "Delete team", danger: true });
    if (ok) await act(() => backend.deleteTeam(slug, team.id), "Team deleted");
  }

  return (
    <div className="card">
      <div className="card-head">
        <div className="grow"><h2>{team.name}</h2>{team.description && <div className="muted" style={{ fontSize: 13 }}>{team.description}</div>}</div>
        <Link className="btn ghost sm" to={`/o/${slug}/tickets?team=${team.id}&state=all`}>Items →</Link>
        {isAdmin && <button className="btn ghost sm" onClick={del} aria-label={`Delete ${team.name}`}>Delete</button>}
      </div>
      <div style={{ padding: "6px 16px 12px" }}>
        {team.members.length === 0 && <div className="faint" style={{ padding: "8px 0" }}>No members yet.</div>}
        {team.members.map((u) => (
          <div className="row" key={String(u.id)} style={{ padding: "6px 0" }}>
            <span className="grow"><Person user={u} /></span>
            {isAdmin && <button className="btn ghost sm" onClick={() => removeMember(u)}>Remove</button>}
          </div>
        ))}
        {isAdmin && addable.length > 0 && (
          <select className="select" style={{ marginTop: 8, width: "100%" }} value="" aria-label={`Add member to ${team.name}`}
            onChange={(e) => e.target.value && act(() => backend.addTeamMember(slug, team.id, e.target.value), "Added to team")}>
            <option value="">+ Add member…</option>
            {addable.map((m) => <option key={String(m.user.id)} value={String(m.user.id)}>{m.user.name} ({m.role})</option>)}
          </select>
        )}
      </div>
    </div>
  );
}
