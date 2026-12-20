import { sameId, type Id, type Member, type Team } from "../backend";

/** Owners must be agents/admins and, when a team is chosen, members of that team. */
export function eligibleOwners(members: Member[], teams: Team[], teamId: Id | null | undefined) {
  const team = teamId ? teams.find((t) => sameId(t.id, teamId)) : null;
  return members
    .filter((m) => m.role !== "viewer")
    .filter((m) => !team || team.members.some((u) => sameId(u.id, m.user.id)))
    .map((m) => m.user);
}

export function OwnerSelect({ members, teams, teamId, value, onChange, id }: {
  members: Member[]; teams: Team[]; teamId: Id | null | undefined; value: Id | null | undefined;
  onChange: (v: string) => void; id?: string;
}) {
  const options = eligibleOwners(members, teams, teamId);
  return (
    <select id={id} aria-label="Owner" className="select" value={value == null ? "" : String(value)} onChange={(e) => onChange(e.target.value)}>
      <option value="">Unassigned</option>
      {options.map((u) => <option key={String(u.id)} value={String(u.id)}>{u.name}</option>)}
    </select>
  );
}

export function TeamSelect({ teams, value, onChange, id }: { teams: Team[]; value: Id | null | undefined; onChange: (v: string) => void; id?: string }) {
  return (
    <select id={id} aria-label="Team" className="select" value={value == null ? "" : String(value)} onChange={(e) => onChange(e.target.value)}>
      <option value="">No team</option>
      {teams.map((t) => <option key={String(t.id)} value={String(t.id)}>{t.name}</option>)}
    </select>
  );
}
