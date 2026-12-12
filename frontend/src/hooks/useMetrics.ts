import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, apiFetch, apiJson } from "../api";

export interface RequestMetric {
  request_id: string;
  model: string;
  provider: string;
  status: string;
  latency_ms: number;
  cache_hit: boolean | number;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  cost_saved_usd: number;
  timestamp: string;
}

export interface DashboardData {
  demo_mode: boolean;
  cache_enabled: boolean;
  semantic_cache_enabled: boolean;
  embedding_model_status: string;
  similarity_threshold: number | null;
  metrics: {
    total_requests: number;
    cache_hits: number;
    cache_hit_rate: number;
    total_prompt_tokens: number;
    total_completion_tokens: number;
    blocked_guardrail_events: number;
    secrets_scrubbed: number;
    budget?: { spent_today_usd: number; limit_usd: number; percent_used: number };
    recent_requests: RequestMetric[];
  };
  summary: {
    total_requests: number;
    total_tokens: number;
    total_cost_usd: number;
    total_saved_usd: number;
    cache_hits: number;
    cache_hit_rate_pct: number;
    errors: number;
    blocked_requests: number;
  };
  latency: {
    sample_count: number;
    p50_ms: number;
    p95_ms: number;
    p99_ms: number;
    histogram: Record<string, number>;
  };
  models: Array<{
    model: string;
    provider: string;
    requests: number;
    tokens: number;
    cost_usd: number;
    avg_latency_ms: number;
    errors: number;
  }>;
  spend: {
    today: { spend_usd: number; reserved_usd: number; uncertain_usd: number; request_count: number };
    month: { spend_usd: number; reserved_usd: number; uncertain_usd: number; request_count: number };
  };
  providers: Record<string, { status: string; failures: number; cooldown_remaining_sec: number }>;
  audit: Array<{ timestamp: number | string; event_type: string; action: string; outcome: string; request_id?: string }>;
  readiness: { status?: string; ready?: boolean };
}

type LoadState = {
  data: DashboardData | null;
  loading: boolean;
  error: string | null;
  authRequired: boolean;
  lastUpdated: Date | null;
};

const REFRESH_MS = 10_000;

export function useMetrics() {
  const [state, setState] = useState<LoadState>({
    data: null,
    loading: true,
    error: null,
    authRequired: false,
    lastUpdated: null,
  });
  const [isLive, setIsLive] = useState(true);
  const [refreshIndex, setRefreshIndex] = useState(0);
  const activeRequest = useRef<AbortController | null>(null);

  const refresh = useCallback(() => setRefreshIndex((index) => index + 1), []);

  useEffect(() => {
    let disposed = false;
    let timer: number | undefined;
    const controller = new AbortController();
    activeRequest.current = controller;

    async function load() {
      setState((current) => ({ ...current, loading: current.data === null, error: null }));
      try {
        // Use one protected request as the authentication check before fanning out.
        const metricsResponse = await apiFetch("/api/metrics", { signal: controller.signal });
        const metrics = (await metricsResponse.json()) as DashboardData["metrics"] & {
          demo_mode?: boolean;
          cache_enabled?: boolean;
          semantic_cache_enabled?: boolean;
          embedding_model_status?: string;
          similarity_threshold?: number;
        };
        const [summary, latency, modelData, spend, providerData, auditData, readiness] =
          await Promise.all([
            apiJson<DashboardData["summary"]>("/api/analytics/summary", controller.signal),
            apiJson<DashboardData["latency"]>("/api/analytics/latency", controller.signal),
            apiJson<{ models: DashboardData["models"] }>("/api/analytics/models", controller.signal),
            apiJson<DashboardData["spend"]>("/api/analytics/budget", controller.signal),
            apiJson<{ providers: DashboardData["providers"] }>("/v1/providers/health", controller.signal),
            apiJson<{ events: DashboardData["audit"] }>("/api/audit/events?limit=20&exclude_event_type=auth.success", controller.signal),
            apiJson<DashboardData["readiness"]>("/health/ready", controller.signal),
          ]);
        if (disposed) return;
        setState({
          data: {
            demo_mode: metrics.demo_mode === true,
            cache_enabled: metrics.cache_enabled === true,
            semantic_cache_enabled: metrics.semantic_cache_enabled === true,
            embedding_model_status: metrics.embedding_model_status ?? "unavailable",
            similarity_threshold:
              typeof metrics.similarity_threshold === "number" ? metrics.similarity_threshold : null,
            metrics,
            summary,
            latency,
            models: modelData.models,
            spend,
            providers: providerData.providers,
            audit: auditData.events,
            readiness,
          },
          loading: false,
          error: null,
          authRequired: false,
          lastUpdated: new Date(),
        });
      } catch (error) {
        if (disposed || (error instanceof DOMException && error.name === "AbortError")) return;
        const authRequired = error instanceof ApiError && (error.status === 401 || error.status === 403);
        setState((current) => ({
          ...current,
          loading: false,
          authRequired,
          error: authRequired ? null : error instanceof Error ? error.message : "Could not load gateway data.",
        }));
      } finally {
        if (!disposed && isLive) timer = window.setTimeout(load, REFRESH_MS);
      }
    }

    void load();
    return () => {
      disposed = true;
      controller.abort();
      activeRequest.current = null;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [isLive, refreshIndex]);

  const signOut = useCallback(() => {
    activeRequest.current?.abort();
    setState({ data: null, loading: false, error: null, authRequired: true, lastUpdated: null });
  }, []);

  return { ...state, isLive, setIsLive, refresh, signOut };
}
