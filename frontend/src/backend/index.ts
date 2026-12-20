import { httpBackend } from "./http";
import type { Backend, Org } from "./types";

export const backend: Backend = httpBackend;
/** Optional extras some deployments add (e.g. a demo-workspace generator). Not used here. */
export const live: (Backend & { createDemo(): Promise<Org>; isReadOnly(): boolean }) | null = null;
export * from "./types";
