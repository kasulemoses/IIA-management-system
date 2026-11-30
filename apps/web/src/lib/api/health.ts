import { apiFetch } from "./client";

export interface HealthResponse {
  status: "ok";
  version: string;
  environment: string;
}

export interface ReadinessResponse {
  status: "ok" | "unavailable";
  database: "ok" | "unavailable";
}

export const getHealth = () => apiFetch<HealthResponse>("/health", { cache: "no-store" });
export const getReadiness = () =>
  apiFetch<ReadinessResponse>("/health/ready", { cache: "no-store" });
