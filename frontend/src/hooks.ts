import { useCallback } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { backend } from "./backend";
import { ROLE_RANK, type Role } from "./rules";
import { errMsg, useUI } from "./ui";

export const useSlug = () => useParams().slug!;

export function useOrg() {
  const slug = useSlug();
  const q = useQuery({ queryKey: ["org", slug], queryFn: () => backend.getOrg(slug) });
  const can = (min: Role) => !!q.data && ROLE_RANK[q.data.role] >= ROLE_RANK[min];
  return { slug, org: q.data, isLoading: q.isLoading, error: q.error, can };
}
export function useMembers() {
  const slug = useSlug();
  return useQuery({ queryKey: ["members", slug], queryFn: () => backend.listMembers(slug) });
}
export function useTeams() {
  const slug = useSlug();
  return useQuery({ queryKey: ["teams", slug], queryFn: () => backend.listTeams(slug) });
}
export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => backend.me(), staleTime: Infinity });
}

/** Run a write, refresh every view, and surface errors as a toast. */
export function useAction() {
  const qc = useQueryClient();
  const { toast } = useUI();
  return useCallback(
    async <T,>(fn: () => Promise<T>, success?: string): Promise<{ ok: boolean; data?: T }> => {
      try {
        const data = await fn();
        await qc.invalidateQueries();
        if (success) toast(success);
        return { ok: true, data };
      } catch (e) {
        toast(errMsg(e), "error");
        await qc.invalidateQueries();
        return { ok: false };
      }
    },
    [qc, toast],
  );
}

/** Sign out: drop the token, mark "no user" and forget every org's cached data. */
export function useSignOut() {
  const qc = useQueryClient();
  return useCallback(() => {
    backend.logout();
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    qc.setQueryData(["me"], null);
  }, [qc]);
}
