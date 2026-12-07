/**
 * Agent 相关 Hook。
 *
 * 注意：列表接口与详情接口的**响应形状不同**，不能共用同一个类型。
 * - `GET /api/v1/agents` → 平铺的 `Agent`（统计字段在顶层）
 * - `GET /api/v1/agents/{agent_name}` → 统计字段**嵌套在 `statistics` 下**，
 *   另附 `recent_runs`
 *
 * 2026-12-04 事故：`useAgent()` 曾把详情响应当成 `Agent` 平铺类型使用，
 * 渲染期 `agent.total_runs` 为 `undefined`，`.toLocaleString()` 抛
 * `TypeError` 并整页崩溃。类型必须与后端 `routers/v1/agents.py`
 * 的 `get_agent_detail()` 实际返回键名保持一致。
 */

import { usePollingQuery } from "@/api/queries";
import type { UseQueryResult } from "@tanstack/react-query";

/** 列表项（`GET /api/v1/agents`）。统计字段在顶层。 */
export interface Agent {
  agent_name: string;
  version: string;
  model_id: string;
  /**
   * 以下数值字段在后端契约漂移或字段未落地时会缺失，
   * 故声明为可选——渲染必须走 `@/lib/format`，不得直接 `.toLocaleString()`。
   */
  total_runs?: number;
  successful_runs?: number;
  failed_runs?: number;
  success_rate?: number;
  avg_duration_ms?: number;
  last_run_at?: string | null;
}

export interface AgentListResponse {
  items: Agent[];
  total: number;
  limit: number;
  offset: number;
}

/** 详情接口的聚合统计（`statistics` 节点）。 */
export interface AgentStatistics {
  total_runs?: number;
  successful_runs?: number;
  failed_runs?: number;
  /** 百分数（0–100）。 */
  success_rate?: number;
  avg_duration_ms?: number;
}

/** 详情接口的最近运行记录（`recent_runs[]`）。 */
export interface AgentRunItem {
  run_id: string;
  status: string;
  tier: string | null;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  degraded: boolean;
  degraded_reason: string | null;
}

/** 详情（`GET /api/v1/agents/{agent_name}`）。 */
export interface AgentDetail {
  agent_name: string;
  version?: string;
  model_id?: string;
  prompt_version?: string;
  time_horizon?: string;
  statistics?: AgentStatistics;
  recent_runs?: AgentRunItem[];
}

export function useAgents(
  limit: number = 50,
  offset: number = 0,
): UseQueryResult<AgentListResponse> {
  const params = new URLSearchParams();
  params.append("limit", String(limit));
  params.append("offset", String(offset));

  return usePollingQuery<AgentListResponse>({
    queryKey: ["agents", { limit, offset }],
    path: `/api/v1/agents?${params.toString()}`,
    intervalMs: 60 * 1000,
  });
}

export function useAgent(agentName: string): UseQueryResult<AgentDetail> {
  return usePollingQuery<AgentDetail>({
    queryKey: ["agent", agentName],
    path: `/api/v1/agents/${encodeURIComponent(agentName)}`,
    intervalMs: 60 * 1000,
  });
}
