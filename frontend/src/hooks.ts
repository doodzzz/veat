import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { useParams } from "react-router-dom";
import { api } from "./api";
import type { EntityDef, Project } from "./api";

export const usePid = () => useParams().pid as string;

export function useProject() {
  const pid = usePid();
  return useQuery({ queryKey: ["project", pid], queryFn: () => api.get<Project>(`/projects/${pid}`) });
}

/** GET a project-scoped read model. */
export function useView<T>(view: string, enabled = true) {
  const pid = usePid();
  return useQuery({ queryKey: ["view", pid, view], queryFn: () => api.get<T>(`/projects/${pid}/${view}`), enabled });
}

export function useEntities() {
  const pid = usePid();
  return useQuery({
    queryKey: ["entities", pid],
    queryFn: () => api.get<EntityDef[]>(`/projects/${pid}/inventory`),
    staleTime: Infinity,
  });
}

/** Call after anything that changes analysis results (import, settings, checklist). */
export function useRefreshProject() {
  const qc = useQueryClient();
  const pid = usePid();
  return useCallback(async () => {
    await Promise.all([
      qc.invalidateQueries({ queryKey: ["project", pid] }),
      qc.invalidateQueries({ queryKey: ["projects"] }),
      qc.invalidateQueries({ queryKey: ["view", pid] }),
      qc.invalidateQueries({ queryKey: ["grid", pid] }),
      qc.invalidateQueries({ queryKey: ["facets", pid] }),
    ]);
  }, [qc, pid]);
}
