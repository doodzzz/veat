// Cluster roles (Plan › Cluster roles): shared vocabulary and the small tags shown wherever clusters are listed.

import type { ReactNode } from "react";

export const ROLES = [
  { id: "management", label: "Management" },
  { id: "workload_compute", label: "Workload compute" },
  { id: "workload_edge", label: "Workload edge" },
] as const;

export type RoleId = (typeof ROLES)[number]["id"];

export const roleLabel = (id: string) => ROLES.find((r) => r.id === id)?.label ?? id;

/** Keep tags in the canonical order. */
export const orderRoles = (tags: string[]) => ROLES.map((r) => r.id).filter((id) => tags.includes(id));

export const rolesText = (tags: string[] | null | undefined) => orderRoles(tags ?? []).map(roleLabel).join(", ");

/** Read-only tags. Each role has its own marker shape, so it never depends on colour alone. */
export function RoleTags({ tags, empty = null }: { tags: string[] | null | undefined; empty?: ReactNode }) {
  const list = orderRoles(tags ?? []);
  if (!list.length) return <>{empty}</>;
  return (
    <span className="role-tags">
      {list.map((t) => <span key={t} className={`role-tag ${t}`}>{roleLabel(t)}</span>)}
    </span>
  );
}
