/**
 * 评估数据 Hook。
 *
 * 提供评估系统的各种数据查询。
 */

import { usePollingQuery } from "@/api/queries";
import type { UseQueryResult } from "@tanstack/react-query";

export interface EvaluationSummary {
  total_predictions: number;
  evaluated_predictions: number;
  pending_predictions: number;
  accuracy_mean: number | null;
  brier_mean: number | null;
  last_evaluation_at: string | null;
}

export function useEvaluationSummary(pollSeconds: number = 60): UseQueryResult<EvaluationSummary> {
  return usePollingQuery<EvaluationSummary>({
    queryKey: ["evaluation-summary"],
    path: "/api/v1/evaluation/summary",
    intervalMs: pollSeconds * 1000,
  });
}

export interface AccuracyRankingItem {
  agent_id: string;
  agent_name: string;
  accuracy: number;
  total_predictions: number;
  correct_predictions: number;
}

export interface UseAccuracyRankingOptions {
  limit?: number;
  windowDays?: number;
  pollSeconds?: number;
}

export function useAccuracyRanking(
  options: UseAccuracyRankingOptions = {},
): UseQueryResult<AccuracyRankingItem[]> {
  const { limit = 20, windowDays = 7, pollSeconds = 60 } = options;

  const params = new URLSearchParams();
  params.append("limit", String(limit));
  params.append("window_days", String(windowDays));

  return usePollingQuery<AccuracyRankingItem[]>({
    queryKey: ["accuracy-ranking", { limit, windowDays }],
    path: `/api/v1/evaluation/accuracy-ranking?${params.toString()}`,
    intervalMs: pollSeconds * 1000,
  });
}

export interface BrierTimeseriesPoint {
  timestamp: string;
  brier_score: number;
  sample_count: number;
}

export interface UseBrierTimeseriesOptions {
  agentId: string;
  intervalHours?: number;
  lookbackDays?: number;
  pollSeconds?: number;
}

export function useBrierTimeseries(
  options: UseBrierTimeseriesOptions,
): UseQueryResult<BrierTimeseriesPoint[]> {
  const { agentId, intervalHours = 1, lookbackDays = 7, pollSeconds = 60 } = options;

  const params = new URLSearchParams();
  params.append("agent_id", agentId);
  params.append("interval_hours", String(intervalHours));
  params.append("lookback_days", String(lookbackDays));

  return usePollingQuery<BrierTimeseriesPoint[]>({
    queryKey: ["brier-timeseries", { agentId, intervalHours, lookbackDays }],
    path: `/api/v1/evaluation/brier-timeseries?${params.toString()}`,
    intervalMs: pollSeconds * 1000,
  });
}

export interface RuleEffectivenessItem {
  rule_id: string;
  rule_name: string;
  accuracy: number;
  total_signals: number;
  correct_signals: number;
}

export interface UseRuleEffectivenessOptions {
  limit?: number;
  windowDays?: number;
  pollSeconds?: number;
}

export function useRuleEffectiveness(
  options: UseRuleEffectivenessOptions = {},
): UseQueryResult<RuleEffectivenessItem[]> {
  const { limit = 20, windowDays = 7, pollSeconds = 60 } = options;

  const params = new URLSearchParams();
  params.append("limit", String(limit));
  params.append("window_days", String(windowDays));

  return usePollingQuery<RuleEffectivenessItem[]>({
    queryKey: ["rule-effectiveness", { limit, windowDays }],
    path: `/api/v1/evaluation/rule-effectiveness?${params.toString()}`,
    intervalMs: pollSeconds * 1000,
  });
}

export interface HeatmapData {
  assets: string[];
  agents: string[];
  matrix: Array<Array<number | null>>;
}

export interface UseAssetHeatmapOptions {
  windowDays?: number;
  pollSeconds?: number;
}

export function useAssetHeatmap(options: UseAssetHeatmapOptions = {}): UseQueryResult<HeatmapData> {
  const { windowDays = 7, pollSeconds = 60 } = options;

  const params = new URLSearchParams();
  params.append("window_days", String(windowDays));

  return usePollingQuery<HeatmapData>({
    queryKey: ["asset-heatmap", { windowDays }],
    path: `/api/v1/evaluation/asset-heatmap?${params.toString()}`,
    intervalMs: pollSeconds * 1000,
  });
}
