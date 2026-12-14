import type { ProjectStats } from "./api";

/** The data sources a project can hold, in menu order, with the first inventory grid of each. */
export const SOURCES: { kind: string; label: string; first: string; prefix?: string }[] = [
  { kind: "vcenter", label: "vCenter", first: "vms" },
  { kind: "vcd", label: "Cloud Director", first: "cd_site", prefix: "cd_" },
  { kind: "vcfops", label: "VCF Operations", first: "vo_site", prefix: "vo_" },
  { kind: "sddcm", label: "SDDC Manager", first: "sm_manager", prefix: "sm_" },
  { kind: "nsx", label: "NSX", first: "nx_manager", prefix: "nx_" },
  { kind: "vcfa", label: "VCF Automation", first: "fa_site", prefix: "fa_" },
  { kind: "avi", label: "Avi Load Balancer", first: "av_controller", prefix: "av_" },
  { kind: "recovery", label: "Protection & Recovery", first: "dr_site", prefix: "dr_" },
  { kind: "logs", label: "Operations for logs", first: "lg_site", prefix: "lg_" },
];

/** The data source an inventory grid belongs to (vCenter for the vCenter grids and configuration sheets). */
export function sourceOf(entity: string | undefined): string {
  return SOURCES.find((s) => s.prefix && entity?.startsWith(s.prefix))?.kind ?? "vcenter";
}

/** Imported exports per source kind; projects analysed before 1.13 only have the per-kind counters. */
export function sourceKinds(stats: ProjectStats): Record<string, number> {
  return stats.kinds ?? { vcenter: stats.vcenters ?? (stats.sources ? 1 : 0), vcd: stats.vcd_sites ?? 0, vcfops: stats.vcfops_sites ?? 0 };
}

/** The sources present in a project, in menu order. */
export function presentSources(stats: ProjectStats) {
  const kinds = sourceKinds(stats);
  return SOURCES.filter((s) => (kinds[s.kind] ?? 0) > 0);
}
