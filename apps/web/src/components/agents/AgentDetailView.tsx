/**
 * Agent 详情页面组件。
 */

"use client";

import { useAgent } from "./useAgents";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import Link from "next/link";

export interface AgentDetailViewProps {
  agentName: string;
}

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
          {() => {
            const agent = query.data!;

            return (
              <div className="space-y-6">
                {/* 基本信息 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">基本信息</h2>
                  <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
                    <div>
                      <p className="text-sm text-slate-600">Agent 名称</p>
                      <p className="mt-1 font-mono text-lg font-semibold">{agent.agent_name}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">版本</p>
                      <p className="mt-1 text-lg font-semibold">{agent.version}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">模型 ID</p>
                      <p className="mt-1 font-mono text-sm">{agent.model_id}</p>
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
                        {agent.total_runs.toLocaleString()}
                      </p>
                    </div>
                    <div className="rounded border border-slate-200 bg-gradient-to-br from-green-50 to-green-100 p-4">
                      <p className="text-sm text-slate-600">成功运行</p>
                      <p className="mt-2 text-3xl font-bold text-green-900">
                        {agent.successful_runs.toLocaleString()}
                      </p>
                    </div>
                    <div className="rounded border border-slate-200 bg-gradient-to-br from-red-50 to-red-100 p-4">
                      <p className="text-sm text-slate-600">失败运行</p>
                      <p className="mt-2 text-3xl font-bold text-red-900">
                        {agent.failed_runs.toLocaleString()}
                      </p>
                    </div>
                    <div className="rounded border border-slate-200 bg-gradient-to-br from-purple-50 to-purple-100 p-4">
                      <p className="text-sm text-slate-600">平均耗时</p>
                      <p className="mt-2 text-3xl font-bold text-purple-900">
                        {agent.avg_duration_ms.toLocaleString()}ms
                      </p>
                    </div>
                  </div>
                </section>

                {/* 性能指标 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">性能指标</h2>
                  <div className="rounded border-2 border-slate-200 p-6">
                    <div>
                      <div className="mb-2 flex items-center justify-between">
                        <span className="text-sm font-medium text-slate-600">成功率</span>
                        <span className="text-sm font-semibold text-slate-900">
                          {agent.success_rate.toFixed(1)}%
                        </span>
                      </div>
                      <div className="h-4 w-full overflow-hidden rounded-full bg-slate-100">
                        <div
                          className={`h-full transition-all ${
                            agent.success_rate >= 90
                              ? "bg-green-500"
                              : agent.success_rate >= 70
                                ? "bg-yellow-500"
                                : "bg-red-500"
                          }`}
                          style={{
                            width: `${Math.min(100, agent.success_rate)}%`,
                          }}
                        />
                      </div>
                    </div>
                  </div>
                </section>

                {/* 最后更新 */}
                {agent.last_run_at && (
                  <section className="rounded border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
                    <p>最后运行时间：{new Date(agent.last_run_at).toLocaleString("zh-CN")}</p>
                  </section>
                )}
              </div>
            );
          }}
        </ResourcePage>
      </div>
    </AppShell>
  );
}
