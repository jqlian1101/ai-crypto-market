/**
 * Agent 详情页面组件。
 *
 * 数据形状以 `GET /api/v1/agents/{agent_name}` 为准：统计字段在
 * `statistics` 节点下，运行记录在 `recent_runs` 下（**不是**平铺的 `Agent`）。
 * 数值一律走 `@/lib/format`，缺失时渲染 `—` 而不是崩溃或伪造 0。
 */

"use client";

import Link from "next/link";

import { formatInt, formatPercent, MISSING_TEXT } from "@/lib/format";

import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";

import { useAgent, type AgentRunItem, type AgentStatistics } from "./useAgents";

export interface AgentDetailViewProps {
  agentName: string;
}

const RUN_COLUMNS: Array<DataTableColumn<AgentRunItem>> = [
  {
    key: "started_at",
    header: "开始时间",
    sticky: true,
    render: (row) =>
      row.started_at ? new Date(row.started_at).toLocaleString("zh-CN") : MISSING_TEXT,
  },
  {
    key: "status",
    header: "状态",
    render: (row) => (
      <span
        className={`font-mono text-xs ${
          row.status === "SUCCESS"
            ? "text-green-600"
            : row.status === "FAILED"
              ? "text-red-600"
              : "text-slate-600"
        }`}
      >
        {row.status}
      </span>
    ),
  },
  {
    key: "duration_ms",
    header: "耗时",
    align: "right",
    render: (row) => formatInt(row.duration_ms, { suffix: "ms" }),
  },
  {
    key: "degraded",
    header: "降级",
    align: "right",
    render: (row) => (row.degraded ? (row.degraded_reason ?? "是") : "否"),
  },
];

export function AgentDetailView({ agentName }: AgentDetailViewProps) {
  const query = useAgent(agentName);

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <Link href="/agents" className="text-sm text-blue-600 hover:underline">
            ← 返回 Agent 列表
          </Link>
        </div>

        <section>
          <h1 className="text-xl font-semibold tracking-tight">Agent 详情</h1>
          <p className="mt-1 text-sm text-slate-500">
            Agent: <code className="font-mono text-xs text-slate-700">{agentName}</code>
          </p>
        </section>

        <ResourcePage
          query={query}
          emptyReason="找不到该 Agent"
          className="rounded border border-slate-200 bg-white p-6"
        >
          {(agent) => {
            // 后端可能因契约漂移未返回 statistics / recent_runs，这里兜底成空对象
            const stats: AgentStatistics = agent.statistics ?? {};
            const runs = agent.recent_runs ?? [];
            const successRate = stats.success_rate;

            return (
              <div className="space-y-6">
                {/* 基本信息 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">基本信息</h2>
                  <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
                    <div>
                      <p className="text-sm text-slate-600">Agent 名称</p>
                      <p className="mt-1 font-mono text-lg font-semibold">{agent.agent_name}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">版本</p>
                      <p className="mt-1 text-lg font-semibold">{agent.version ?? MISSING_TEXT}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">模型 ID</p>
                      <p className="mt-1 font-mono text-sm">{agent.model_id ?? MISSING_TEXT}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">时间视野</p>
                      <p className="mt-1 font-mono text-sm">{agent.time_horizon ?? MISSING_TEXT}</p>
                    </div>
                  </div>
                </section>

                {/* 运行统计 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">运行统计</h2>
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="rounded border border-slate-200 bg-gradient-to-br from-blue-50 to-blue-100 p-4">
                      <p className="text-sm text-slate-600">总运行数</p>
                      <p className="mt-2 text-3xl font-bold text-blue-900">
                        {formatInt(stats.total_runs)}
                      </p>
                    </div>
                    <div className="rounded border border-slate-200 bg-gradient-to-br from-green-50 to-green-100 p-4">
                      <p className="text-sm text-slate-600">成功运行</p>
                      <p className="mt-2 text-3xl font-bold text-green-900">
                        {formatInt(stats.successful_runs)}
                      </p>
                    </div>
                    <div className="rounded border border-slate-200 bg-gradient-to-br from-red-50 to-red-100 p-4">
                      <p className="text-sm text-slate-600">失败运行</p>
                      <p className="mt-2 text-3xl font-bold text-red-900">
                        {formatInt(stats.failed_runs)}
                      </p>
                    </div>
                    <div className="rounded border border-slate-200 bg-gradient-to-br from-purple-50 to-purple-100 p-4">
                      <p className="text-sm text-slate-600">平均耗时</p>
                      <p className="mt-2 text-3xl font-bold text-purple-900">
                        {formatInt(stats.avg_duration_ms, { suffix: "ms" })}
                      </p>
                    </div>
                  </div>
                </section>

                {/* 性能指标 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">性能指标</h2>
                  <div className="rounded border-2 border-slate-200 p-6">
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-sm font-medium text-slate-600">成功率</span>
                      <span className="text-sm font-semibold text-slate-900">
                        {formatPercent(successRate, 1)}
                      </span>
                    </div>
                    <div className="h-4 w-full overflow-hidden rounded-full bg-slate-100">
                      <div
                        className={`h-full transition-all ${
                          (successRate ?? 0) >= 90
                            ? "bg-green-500"
                            : (successRate ?? 0) >= 70
                              ? "bg-yellow-500"
                              : "bg-red-500"
                        }`}
                        style={{
                          // 缺失时不给宽度，避免把「未知」画成 0% 或满格
                          width:
                            successRate === undefined
                              ? undefined
                              : `${Math.min(100, Math.max(0, successRate))}%`,
                        }}
                      />
                    </div>
                  </div>
                </section>

                {/* 最近运行 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">最近运行</h2>
                  <DataTable<AgentRunItem>
                    columns={RUN_COLUMNS}
                    rows={runs}
                    getRowKey={(row) => row.run_id}
                    caption="最近运行记录"
                    emptyMessage="暂无运行记录"
                  />
                </section>
              </div>
            );
          }}
        </ResourcePage>
      </div>
    </AppShell>
  );
}
