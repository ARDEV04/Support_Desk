import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { backend, sameId } from "../backend";
import { useAction, useMembers, useSlug, useTeams } from "../hooks";
import { PRIORITIES, label, type ItemType } from "../rules";
import { Modal } from "../ui";
import { OwnerSelect, TeamSelect, eligibleOwners } from "./OwnerTeamFields";

export default function CreateItemModal({ defaultType, onClose }: { defaultType: ItemType; onClose: () => void }) {
  const slug = useSlug();
  const navigate = useNavigate();
  const act = useAction();
  const members = useMembers().data ?? [];
  const teams = useTeams().data ?? [];
  const [type, setType] = useState<ItemType>(defaultType);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState("medium");
  const [customer, setCustomer] = useState("");
  const [teamId, setTeamId] = useState("");
  const [ownerId, setOwnerId] = useState("");
  const [busy, setBusy] = useState(false);

  function pickTeam(v: string) {
    setTeamId(v);
    // Keep the form consistent: drop an owner who isn't on the new team.
    if (ownerId && !eligibleOwners(members, teams, v || null).some((u) => sameId(u.id, ownerId))) setOwnerId("");
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    const res = await act(() => backend.createItem(slug, {
      type, title, description, priority,
      customer: type === "ticket" ? customer || null : null,
      team_id: teamId || null, owner_id: ownerId || null,
    }));
    setBusy(false);
    if (res.ok && res.data) { onClose(); navigate(`/o/${slug}/items/${res.data.key}`); }
  }

  return (
    <Modal title={`New ${type}`} onClose={onClose} footer={<>
      <button className="btn" type="button" onClick={onClose}>Cancel</button>
      <button className="btn primary" form="create-item" disabled={busy || !title.trim()}>{busy ? "Creating…" : `Create ${type}`}</button>
    </>}>
      <form id="create-item" className="stack" onSubmit={submit}>
        <div className="seg" role="group" aria-label="Type" style={{ alignSelf: "flex-start" }}>
          {(["ticket", "issue"] as const).map((t) => (
            <button type="button" key={t} className={type === t ? "on" : ""} onClick={() => setType(t)}>{label(t)}</button>
          ))}
        </div>
        <p className="faint" style={{ margin: "-4px 0 0", fontSize: 12.5 }}>
          {type === "ticket" ? "A request or problem reported by a customer." : "Internal engineering work, often linked to tickets."}
        </p>
        <label className="field">Title<input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required autoFocus /></label>
        <label className="field">Description<textarea className="textarea" rows={4} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
        <div className="grid-2" style={{ gap: 12 }}>
          <label className="field">Priority
            <select className="select" value={priority} onChange={(e) => setPriority(e.target.value)}>
              {PRIORITIES.map((p) => <option key={p} value={p}>{label(p)}</option>)}
            </select>
          </label>
          {type === "ticket" ? (
            <label className="field">Customer<input className="input" value={customer} onChange={(e) => setCustomer(e.target.value)} placeholder="Company or contact" /></label>
          ) : <span />}
          <label className="field">Team<TeamSelect teams={teams} value={teamId} onChange={pickTeam} /></label>
          <label className="field">Owner<OwnerSelect members={members} teams={teams} teamId={teamId} value={ownerId} onChange={setOwnerId} /></label>
        </div>
      </form>
    </Modal>
  );
}
