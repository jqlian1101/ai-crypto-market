/**
 * 评估数据 Hook。
 *
 * 字段名**必须**与后端 DTO 一致（`services/evaluation_api.py`）：
 * 这里曾经用 `evaluated_predictions` / `accuracy_mean` 等自造字段名，
 * 与后端返回的 `evaluated` / `accuracy_avg` 不符，导致 `/performance`
 * 渲染时读到 `undefined` 并抛 `TypeError`（2026-12-04 事故）。
 * 修改本文档类型前，先确认后端 `to_dict()` 的实际键名。
 */

import { usePollingQuery } from "@/api/queries";
import type { UseQueryResult } from "@tanstack/react-query";

/**
 * 评估总体统计（`GET /api/v1/evaluation/summary`）。
 *
 * 注意单位差异：
 * - `accuracy_avg` 后端已换算为**百分数**（0–100），不要再乘 100；
 * - `brier_avg` 是 **0–2** 的原始 Brier 分数，越低越好。
 * 两者在无有效样本时为 `null`，前端必须渲染为 `—`。
 */
export interface EvaluationSummary {
  total_predictions: number;
  evaluated: number;
  pending: number;
  /** 平均方向准确率，百分数（0–100）。 */
  accuracy_avg: number | null;
  /** 平均 Brier 分数（0–2）。 */
  brier_avg: number | null;
  last_evaluation_at: string | null;
  next_evaluation_at: string | null;
}

export function useEvaluationSummary(pollSeconds: number = 60): UseQueryResult<EvaluationSummary> {
  return usePollingQuery<EvaluationSummary>({
    queryKey: ["evaluation-summary"],
    path: "/api/v1/evaluation/summary",
    intervalMs: pollSeconds * 1000,
  });
}

/**
 * Agent 方向准确率排行项（`GET /api/v1/evaluation/accuracy-ranking`）。
 *
 * 字段与 `EvaluationApiService.PredictionAccuracyRankItem.to_dict()` 对齐。
 * `accuracy_pct` 为百分数（0–100），样本不足时为 `null`；
 * `can_rank=false` 表示样本量未达 PRD 33.6 门槛，不得参与排名。
 */
export interface AccuracyRankingItem {
  rank: number;
  agent_id: string;
  model_name: string | null;
  /** 准确率百分数（0–100），样本不足时 `null`。 */
  accuracy_pct: number | null;
  sample_size: number;
  /** INSUFFICIENT / LOW_CONFIDENCE / SUFFICIENT。 */
  status: string;
  can_rank: boolean;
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
  agent_id: string;
  /** 平均 Brier 分数，无有效样本时 `null`。 */
  brier_score: number | null;
  sample_count: number;
  is_valid: boolean;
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

/**
 * 规则有效性排行项（`GET /api/v1/evaluation/rule-effectiveness`）。
 *
 * 字段与 `EvaluationApiService.RuleEffectivenessRankItem.to_dict()` 对齐。
 * 后端目前**不返回**规则名（只有 `rule_id`），故不再声明 `rule_name`。
 * `accuracy_pct` 为百分数（0–100），样本不足时为 `null`。
 */
export interface RuleEffectivenessItem {
  rank: number;
  rule_id: string;
  /**
   * 事后评估窗口（`1h` / `4h`）。
   *
   * **不同 horizon 的准确率不可比**：同一规则会按 horizon 各占一行，
   * 展示时必须带上 horizon，不能把两行合并成一个数字。
   */
  horizon: string | null;
  /** 有效率百分数（0–100），样本不足时 `null`。 */
  accuracy_pct: number | null;
  triggered_count: number;
  correct_count: number;
  sample_size: number;
  status: string;
  can_rank: boolean;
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

/**
 * 资产表现热力图（`GET /api/v1/evaluation/asset-heatmap`）。
 *
 * 后端契约是**长表** `symbols` / `agents` / `data[{symbol, agent, accuracy}]`，
 * 不是矩阵；矩阵视图由前端按 `symbols × agents` 透视生成（见 `HeatmapView`）。
 * 这些字段时可能为 `undefined`（后端未落地时返回空对象），调用方需容错。
 */
export interface HeatmapCell {
  symbol: string;
  agent: string;
  /** 准确率（0–1 比率）。 */
  accuracy: number | null;
}

export interface HeatmapData {
  symbols?: string[];
  agents?: string[];
  data?: HeatmapCell[];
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
