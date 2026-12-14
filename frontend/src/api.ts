// Thin fetch wrapper. Every call is same-origin and cookie-authenticated.

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

let onUnauthorized: (() => void) | null = null;
export const setUnauthorizedHandler = (fn: () => void) => {
  onUnauthorized = fn;
};

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: "same-origin", headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const res = await fetch(`/api${path}`, init);
  if (res.status === 401 && !path.startsWith("/auth/")) onUnauthorized?.();
  if (!res.ok) {
    let message = res.statusText;
    try {
      const data = await res.json();
      const first = Array.isArray(data.detail) ? data.detail[0] : null;
      const field = first?.loc?.length ? String(first.loc[first.loc.length - 1]).replace(/_/g, " ") : "";
      message = typeof data.detail === "string" ? data.detail : first?.msg ? `${field ? `${field}: ` : ""}${first.msg}` : message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  del: <T>(path: string) => request<T>("DELETE", path),
};

export const qs = (params: Record<string, unknown>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    p.set(k, typeof v === "object" ? JSON.stringify(v) : String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
};

// ---- shared types ---------------------------------------------------------------------------

export type Row = Record<string, any>;
export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type Verdict = "blocked" | "remediate" | "review" | "ready";

export interface ProjectStats {
  sources?: number;
  vms?: number;
  hosts?: number;
  clusters?: number;
  datastores?: number;
  high_findings?: number;
  vcf_blockers?: number;
  /** vSphere Supervisors and NSX VPCs (VEAT Collector 1.3+ exports only). */
  supervisors?: number;
  vpcs?: number;
  /** Physical GPUs of the hosts and GPU devices of the VMs (VEAT Collector 1.6+ exports only). */
  gpus?: number;
  vm_gpus?: number;
  /** vCenter exports, and VMware Cloud Director exports with their organizations and VMs (VEAT Collector 1.8+). */
  vcenters?: number;
  vcd_sites?: number;
  vcd_orgs?: number;
  vcd_vms?: number;
  vcfops_sites?: number;
  vcf_instances?: number;
  vcf_domains?: number;
  /** Imported exports per source kind: vcenter, vcd, vcfops and the as-built sources (VEAT Collector 1.11+). */
  kinds?: Record<string, number>;
  asbuilt_sources?: number;
  /** vCenter exports with the configuration sheets (VEAT Collector 1.11+). */
  config_vcenters?: number;
  refpack?: string;
  target_version?: string;
  analysis_seconds?: number;
}

export interface Project {
  id: string;
  name: string;
  customer: string;
  description: string;
  settings: Record<string, any>;
  stats: ProjectStats;
  created_at: number;
  updated_at: number;
}

export interface ColumnDef {
  key: string;
  label: string;
  fmt: string;
  default: boolean;
}

export interface EntityDef {
  key: string;
  label: string;
  group: string;
  sort: string;
  /** The data source: vcenter, vcd, vcfops, nsx, sddcm, vcfa, avi, recovery or logs. */
  source: string;
  source_label: string;
  columns: ColumnDef[];
}

export interface Filter {
  col: string;
  op: "eq" | "ne" | "in" | "contains" | "gt" | "ge" | "lt" | "le" | "null" | "notnull";
  val?: unknown;
}

export interface RuleSummary {
  id: string;
  title: string;
  category: string;
  severity?: Severity;
  default_severity?: Severity;
  readiness: "blocker" | "remediate" | "review" | null;
  description: string;
  recommendation: string;
  reference: string | null;
  n: number;
  clusters?: number;
  critical?: number;
  high?: number;
}

/** Download a generated file, keeping the server's file name and showing errors in the page instead of navigating away. */
export async function fetchFile(url: string): Promise<void> {
  const res = await fetch(url, { credentials: "same-origin" });
  if (!res.ok) {
    let message = res.statusText;
    try {
      message = (await res.json()).detail ?? message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, String(message));
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? url.split("/").pop() ?? "download";
  const href = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10_000);
}
