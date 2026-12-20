import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { backend, live, sameId, type User } from "../backend";
import { useAction, useMe, useMembers, useOrg } from "../hooks";
import { ROLES, label, type Role } from "../rules";
import { Loading, Person, timeAgo, useUI } from "../ui";

const ROLE_HELP: Record<Role, string> = {
  admin: "Manages members, teams and deletes items",
  agent: "Creates, updates, links and owns work",
  viewer: "Read-only access",
  customer: "Uses the customer portal: raises and follows only their own requests",
};

export default function MembersPage() {
  const { slug, org, can } = useOrg();
  const members = useMembers();
  const me = useMe().data!;
  const act = useAction();
  const { confirm } = useUI();
  const navigate = useNavigate();
  const isAdmin = can("admin");

  async function remove(user: User) {
    const self = sameId(user.id, me.id);
    const ok = await confirm({
      title: self ? `Leave ${org?.name}?` : `Remove ${user.name}?`,
      body: "Their open items become unassigned and they're removed from every team in this organization.",
      ok: self ? "Leave" : "Remove", danger: true,
    });
    if (!ok) return;
    const res = await act(() => backend.removeMember(slug, user.id), self ? "You left the organization" : `${user.name} removed`);
    if (res.ok && self) navigate("/");
  }

  async function changeRole(user: User, role: Role) {
    if (role === "viewer" || role === "customer") {
      const ok = await confirm({ title: `Make ${user.name} a ${role}?`, body: role === "customer" ? "Customers only see the portal. Their open items will be unassigned and they'll leave every team." : "Viewers can't own work, so their open items will be unassigned.", ok: "Change role" });
      if (!ok) return;
    }
    await act(() => backend.changeRole(slug, user.id, role), "Role updated");
  }

  return (
    <div className="page" style={{ maxWidth: 900 }}>
      <div className="page-head"><h1 className="grow">Members</h1></div>
      {isAdmin && <AddMember slug={slug} existing={members.data?.map((m) => m.user.id) ?? []} />}
      <div className="card">
        {members.isLoading ? <Loading /> : (
          <table className="table">
            <thead><tr><th>Person</th><th>Role</th><th className="hide-sm">Joined</th><th /></tr></thead>
            <tbody>
              {members.data!.map((m) => (
                <tr key={String(m.user.id)}>
                  <td><div className="stack" style={{ gap: 0 }}><Person user={m.user} /><span className="faint" style={{ fontSize: 12, marginLeft: 28 }}>{[m.company, m.user.email].filter(Boolean).join(" · ")}</span></div></td>
                  <td>
                    {isAdmin ? (
                      <select className="select" value={m.role} onChange={(e) => changeRole(m.user, e.target.value as Role)} aria-label={`Role for ${m.user.name}`} title={ROLE_HELP[m.role]}>
                        {ROLES.map((r) => <option key={r} value={r}>{label(r)}</option>)}
                      </select>
                    ) : <span className={`role ${m.role}`}>{m.role}</span>}
                  </td>
                  <td className="hide-sm faint">{timeAgo(m.joined_at)}</td>
                  <td style={{ textAlign: "right" }}>
                    {(isAdmin || sameId(m.user.id, me.id)) && (
                      <button className="btn ghost sm" onClick={() => remove(m.user)}>{sameId(m.user.id, me.id) ? "Leave" : "Remove"}</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className="card card-pad" style={{ marginTop: 16 }}>
        <h3 style={{ marginBottom: 8 }}>Roles</h3>
        {ROLES.map((r) => <div key={r} className="row" style={{ padding: "3px 0" }}><span className={`role ${r}`} style={{ width: 64, textAlign: "center" }}>{r}</span><span className="muted">{ROLE_HELP[r]}</span></div>)}
      </div>
    </div>
  );
}

function AddMember({ slug, existing }: { slug: string; existing: (string | number)[] }) {
  const act = useAction();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("agent");
  const [company, setCompany] = useState("");
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<User[]>([]);
  const [picked, setPicked] = useState<User | null>(null);

  async function search(text: string) {
    setQ(text);
    setPicked(null);
    const found = (await backend.searchPeople?.(text)) ?? [];
    setHits(found.filter((u) => !existing.some((id) => sameId(id, u.id))));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const who = live ? { userId: picked?.id } : { email };
    const res = await act(() => backend.addMember(slug, who, role, company), "Member added");
    if (res.ok) { setEmail(""); setQ(""); setPicked(null); setHits([]); setCompany(""); }
  }

  return (
    <form className="card card-pad" style={{ marginBottom: 16 }} onSubmit={submit}>
      <h2 style={{ marginBottom: 10 }}>Add a member</h2>
      <div className="row" style={{ flexWrap: "wrap", alignItems: "flex-start" }}>
        {live ? (
          <div className="grow" style={{ position: "relative", minWidth: 220 }}>
            <input className="input" style={{ width: "100%" }} placeholder="Search people this page is shared with…" value={picked ? picked.name : q}
              onFocus={() => !picked && search(q)} onChange={(e) => search(e.target.value)} aria-label="Person" />
            {!picked && hits.length > 0 && (
              <div className="card" style={{ position: "absolute", top: 36, left: 0, right: 0, zIndex: 5, boxShadow: "var(--shadow)", maxHeight: 240, overflowY: "auto" }}>
                {hits.slice(0, 8).map((u) => (
                  <button type="button" key={String(u.id)} className="btn ghost" style={{ width: "100%", justifyContent: "flex-start", borderRadius: 0 }} onClick={() => { setPicked(u); setHits([]); }}>
                    <Person user={u} />
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          <input className="input grow" type="email" placeholder="teammate@company.com" value={email} onChange={(e) => setEmail(e.target.value)} required style={{ minWidth: 220 }} aria-label="Email" />
        )}
        <select className="select" value={role} onChange={(e) => setRole(e.target.value as Role)} aria-label="Role">
          {ROLES.map((r) => <option key={r} value={r}>{label(r)}</option>)}
        </select>
        {role === "customer" && <input className="input" placeholder="Company" value={company} onChange={(e) => setCompany(e.target.value)} aria-label="Company" style={{ width: 160 }} />}
        <button className="btn primary" disabled={live ? !picked : !email}>Add</button>
      </div>
      <p className="faint" style={{ fontSize: 12, margin: "8px 0 0" }}>
        {live ? "Only people who can open this page are listed. Share the page with them first." : "They need a SupportDesk account first. Ask them to sign up, then add their email here."}
      </p>
    </form>
  );
}
