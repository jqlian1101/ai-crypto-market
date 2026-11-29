/**
 * 异动事件相关 Hook。
 */

import { usePollingQuery } from "@/api/queries";
import type { UseQueryResult } from "@tanstack/react-query";

export interface Anomaly {
  anomaly_id: string;
  symbol: string;
  rule_name: string;
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  triggered_at: string;
  status: string;
  rule_description: string | null;
}

export interface AnomalyListResponse {
  items: Anomaly[];
  total: number;
  limit: number;
  offset: number;
}

export function useAnomalies(
  limit: number = 50,
  offset: number = 0,
): UseQueryResult<AnomalyListResponse> {
  const params = new URLSearchParams();
  params.append("limit", String(limit));
  params.append("offset", String(offset));

  return usePollingQuery<AnomalyListResponse>({
    queryKey: ["anomalies", { limit, offset }],
    path: `/api/v1/anomalies?${params.toString()}`,
    intervalMs: 30 * 1000,
  });
}

export function useAnomaly(anomalyId: string): UseQueryResult<Anomaly> {
  return usePollingQuery<Anomaly>({
    queryKey: ["anomaly", anomalyId],
    path: `/api/v1/anomalies/${anomalyId}`,
    intervalMs: 30 * 1000,
  });
}
