/**
 * Agent 相关 Hook。
 */

import { usePollingQuery } from "@/api/queries";
import type { UseQueryResult } from "@tanstack/react-query";

export interface Agent {
  agent_name: string;
  version: string;
  model_id: string;
  total_runs: number;
  successful_runs: number;
  failed_runs: number;
  success_rate: number;
  avg_duration_ms: number;
  last_run_at: string | null;
}

export interface AgentListResponse {
  items: Agent[];
  total: number;
  limit: number;
  offset: number;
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

export function useAgent(agentName: string): UseQueryResult<Agent> {
  return usePollingQuery<Agent>({
    queryKey: ["agent", agentName],
    path: `/api/v1/agents/${agentName}`,
    intervalMs: 60 * 1000,
  });
}
