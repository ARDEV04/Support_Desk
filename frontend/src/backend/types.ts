import type { ItemType, Role } from "../rules";

/** User ids are numbers from the FastAPI backend and opaque strings in live mode. */
export type Id = number | string;
export const sameId = (a: Id | null | undefined, b: Id | null | undefined) =>
  a != null && b != null && String(a) === String(b);

export interface User { id: Id; name: string; email: string }
export interface Org { id: Id; name: string; slug: string; role: Role }
export interface Member { user: User; role: Role; joined_at: string }
export interface Team { id: Id; name: string; description: string; members: User[] }
export interface TeamRef { id: Id; name: string }

export interface WorkItem {
  id: Id;
  key: string;
  type: ItemType;
  number: number;
  title: string;
  description: string;
  status: string;
  priority: string;
  customer: string | null;
  owner: User | null;
  team: TeamRef | null;
  reporter: User | null;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
}
export interface WorkSummary { key: string; type: ItemType; title: string; status: string; priority: string; owner: User | null }
export interface Link { id: Id; link_type: string; direction: "outgoing" | "incoming"; label: string; item: WorkSummary }
export interface WorkDetail extends WorkItem { links: Link[]; allowed_statuses: string[]; open_linked_issues: string[] }
export interface Comment { id: Id; body: string; author: User | null; created_at: string }
export interface Activity {
  id: Id; action: string; field: string | null; old_value: string | null; new_value: string | null;
  actor: User | null; created_at: string;
}
export interface Stats {
  open_tickets: number; open_issues: number; unassigned_open: number; my_open: number; urgent_open: number;
  tickets_by_status: Record<string, number>; issues_by_status: Record<string, number>;
}
export interface ItemFilters {
  type?: ItemType; state?: "open" | "closed"; status?: string; priority?: string;
  owner?: string; team_id?: string; q?: string; sort?: "updated" | "created" | "priority";
}
export interface ItemInput {
  type: ItemType; title: string; description?: string; priority?: string;
  owner_id?: Id | null; team_id?: Id | null; customer?: string | null;
}
export type ItemPatch = Partial<Omit<ItemInput, "type">> & { status?: string };

/** Errors carry the same {detail, code} shape in both modes. */
export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) { super(message); }
}

export interface Backend {
  mode: "http" | "live";
  // session
  me(): Promise<User | null>;
  login(email: string, password: string): Promise<User>;
  register(name: string, email: string, password: string): Promise<User>;
  logout(): void;
  /** Live mode: notify when shared data changes so views refresh. */
  subscribe(onChange: () => void): () => void;
  // orgs & members
  listOrgs(): Promise<Org[]>;
  createOrg(name: string, slug?: string): Promise<Org>;
  getOrg(slug: string): Promise<Org>;
  listMembers(slug: string): Promise<Member[]>;
  addMember(slug: string, who: { email?: string; userId?: Id }, role: Role): Promise<void>;
  changeRole(slug: string, userId: Id, role: Role): Promise<void>;
  removeMember(slug: string, userId: Id): Promise<void>;
  /** Live mode only: find people to add (the hosted page knows who it's shared with). */
  searchPeople?(q: string): Promise<User[]>;
  // teams
  listTeams(slug: string): Promise<Team[]>;
  createTeam(slug: string, name: string, description: string): Promise<void>;
  deleteTeam(slug: string, teamId: Id): Promise<void>;
  addTeamMember(slug: string, teamId: Id, userId: Id): Promise<void>;
  removeTeamMember(slug: string, teamId: Id, userId: Id): Promise<void>;
  // work items
  listItems(slug: string, f: ItemFilters): Promise<{ items: WorkItem[]; total: number }>;
  stats(slug: string): Promise<Stats>;
  createItem(slug: string, input: ItemInput): Promise<WorkDetail>;
  getItem(slug: string, key: string): Promise<WorkDetail>;
  updateItem(slug: string, key: string, patch: ItemPatch, force?: boolean): Promise<WorkDetail>;
  deleteItem(slug: string, key: string): Promise<void>;
  addLink(slug: string, key: string, targetKey: string, linkType: string): Promise<void>;
  removeLink(slug: string, linkId: Id): Promise<void>;
  listComments(slug: string, key: string): Promise<Comment[]>;
  addComment(slug: string, key: string, body: string): Promise<void>;
  deleteComment(slug: string, commentId: Id): Promise<void>;
  listActivity(slug: string, key: string): Promise<Activity[]>;
}
