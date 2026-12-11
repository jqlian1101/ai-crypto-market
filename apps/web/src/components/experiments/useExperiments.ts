/**
 * 实验只读视图 Hook（离线配对实验）。
 *
 * 数据来源：`scripts/compare_agents.py` 生成的 `docs/experiments/*.json`，
 * 由后端 `GET /api/v1/research/experiments[/{id}]` 暴露。
 *
 * 注意：
 * - 这是**离线配对实验**的只读视图，不是完整的异步实验管理；
 * - 方向一致率**不是准确率**；`UNKNOWN`（unavailable）方向不计入有效一致样本；
 * - 成本是 decimal 字符串，前端只做展示，不重新计算。
 */

import type { UseQueryResult } from "@tanstack/react-query";

import { usePollingQuery } from "@/api/queries";

export type AgreementStatus = "OK" | "INSUFFICIENT_SAMPLE";
export type ExperimentStatus = "AVAILABLE" | "CORRUPT";
export type AgreementVerdict = "AGREE" | "DISAGREE" | "NOT_COMPARABLE";
export type Direction = "BULLISH" | "BEARISH" | "NEUTRAL" | "UNKNOWN";

export interface AgreementSummary {
  /** 两侧方向都明确的有效配对样本数。 */
  comparable_pairs: number;
  agreements: number;
  /** 方向一致率（0–1 decimal 字符串）；样本不足时为 null。 */
  agreement_rate: string | null;
  min_sample_size: number;
  status: AgreementStatus;
  can_rank: boolean;
}

export interface ExperimentSummary {
  id: string;
  kind: string;
  status: ExperimentStatus;
  generated_at: string;
  pair_count: number | null;
  origin: string;
  agreement: AgreementSummary | null;
  error_code: string | null;
}

export interface ExperimentListResponse {
  items: ExperimentSummary[];
  total: number;
  corrupt_count: number;
}

export interface PathStats {
  ok_count: number;
  failed_count: number;
  latency_p50_ms: number | null;
  latency_mean_ms: number | null;
  latency_sample_size: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost_usd: string;
}

export interface PairPath {
  ok: boolean;
  direction: Direction;
  latency_ms: number | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: string;
  /** 已由后端脱敏并截断。 */
  error: string | null;
  evidence_count: number | null;
  effective_tier: string | null;
  degraded_reason: string | null;
  missing_agents: string[];
  conflicts: number | null;
}

export interface PairDetail {
  snapshot_id: string;
  as_of: string;
  agreement: AgreementVerdict;
  single: PairPath;
  multi: PairPath;
}

export interface ExperimentDetail extends ExperimentSummary {
  source_script: string;
  read_only: boolean;
  note: string;
  paths: { single: PathStats; multi: PathStats };
  missing_agents: string[];
  pairs: PairDetail[];
}

export const EXPERIMENTS_PATH = "/api/v1/research/experiments";

export function useExperiments(): UseQueryResult<ExperimentListResponse> {
  return usePollingQuery<ExperimentListResponse>({
    queryKey: ["experiments"],
    path: EXPERIMENTS_PATH,
    intervalMs: 60_000,
  });
}

export function useExperiment(experimentId: string): UseQueryResult<ExperimentDetail> {
  return usePollingQuery<ExperimentDetail>({
    queryKey: ["experiment", experimentId],
    path: `${EXPERIMENTS_PATH}/${encodeURIComponent(experimentId)}`,
    intervalMs: 60_000,
  });
}
