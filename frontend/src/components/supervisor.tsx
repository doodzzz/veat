import { Link } from "react-router-dom";
import type { Row } from "../api";
import { Icon, StatusGlyph } from "./icons";

/** A Supervisor's state as one tone: configuration first, then Kubernetes health. */
export function supervisorTone(s: Row): "crit" | "warn" | "good" {
  if (s.config_status === "ERROR" || s.k8s_status === "ERROR") return "crit";
  if ((s.config_status && s.config_status !== "RUNNING") || (s.k8s_status && s.k8s_status !== "READY")) return "warn";
  return "good";
}

const minor = (v: unknown) => String(v ?? "").split(".").slice(0, 2).join(".");

/** Supervisors running on a cluster (topology cards, cluster page), each linking to the Supervisors page. */
export function SupervisorChips({ items, pid }: { items?: Row[]; pid: string }) {
  if (!items?.length) return null;
  return (
    <span className="role-tags">
      {items.map((s) => {
        const t = supervisorTone(s);
        return (
          <Link key={s.supervisor} className="sv-chip" to={`/p/${pid}/supervisors`}
            title={`vSphere Supervisor ${s.supervisor}: Kubernetes ${s.k8s_label ?? "?"}, ${s.networking ?? "?"}`
              + `${s.lb ? ` + ${s.lb}` : ""}, ${s.size ? s.size.toLowerCase() : "?"} control plane, ${s.namespaces ?? 0} namespace(s)`
              + `${s.clusters > 1 ? `, zonal across ${s.clusters} clusters` : ""}`
              + `${t !== "good" ? ` · ${s.config_status !== "RUNNING" ? s.config_status : `Kubernetes ${s.k8s_status}`}` : ""}`}>
            <Icon name="namespace" size={12} />
            {s.supervisor}
            <span className="muted">{minor(s.k8s_label)}</span>
            {t !== "good" && <StatusGlyph tone={t} size={12} />}
          </Link>
        );
      })}
    </span>
  );
}
