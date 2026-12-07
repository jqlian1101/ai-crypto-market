/**
 * Agent 列表页面组件。
 */

"use client";

import { useState, useMemo } from "react";
import Link from "next/link";

import { formatInt, formatPercent, MISSING_TEXT } from "@/lib/format";

import { useAgents } from "./useAgents";
import { DataTable } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import type { DataTableColumn } from "@/components/common/DataTable";
import type { Agent } from "./useAgents";

export function AgentListView() {
  const [page, setPage] = useState(0);
  const limit = 50;
  const offset = page * limit;

  const query = useAgents(limit, offset);

  const columns = useMemo<Array<DataTableColumn<Agent>>>(
    () => [
      {
        key: "agent_name",
        header: "Agent 名称",
        sticky: true,
        render: (row) => (
          <Link
            href={`/agents/${row.agent_name}`}
            className="font-mono text-blue-600 hover:underline"
          >
            {row.agent_name}
          </Link>
        ),
      },
      {
        key: "version",
        header: "版本",
        render: (row) => <span className="text-sm text-slate-600">{row.version}</span>,
      },
      {
        key: "total_runs",
        header: "总运行数",
        align: "right",
        render: (row) => formatInt(row.total_runs),
      },
      {
        key: "success_rate",
        header: "成功率",
        align: "right",
        render: (row) => (
          <div className="flex items-center gap-2">
            <span className="font-semibold">{formatPercent(row.success_rate, 1)}</span>
            <div className="h-2 w-20 overflow-hidden rounded-full bg-slate-200">
              <div
                className={`h-full transition-all ${
                  (row.success_rate ?? 0) >= 90
                    ? "bg-green-500"
                    : (row.success_rate ?? 0) >= 70
                      ? "bg-yellow-500"
                      : "bg-red-500"
                }`}
                style={{
                  width:
                    row.success_rate === undefined
                      ? undefined
                      : `${Math.min(100, Math.max(0, row.success_rate))}%`,
                }}
              />
            </div>
          </div>
        ),
      },
      {
        key: "successful_runs",
        header: "成功运行",
        align: "right",
        render: (row) => (
          <span className="font-mono text-green-600">+{formatInt(row.successful_runs)}</span>
        ),
      },
      {
        key: "failed_runs",
        header: "失败运行",
        align: "right",
        render: (row) => (
          <span className="font-mono text-red-600">{formatInt(row.failed_runs)}</span>
        ),
      },
      {
        key: "avg_duration_ms",
        header: "平均耗时",
        align: "right",
        render: (row) => formatInt(row.avg_duration_ms, { suffix: "ms" }),
      },
      {
        key: "last_run_at",
        header: "最后运行",
        render: (row) =>
          row.last_run_at ? new Date(row.last_run_at).toLocaleString("zh-CN") : MISSING_TEXT,
      },
    ],
    [],
  );

  const totalPages = query.data ? Math.ceil(query.data.total / limit) : 1;

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">Agent 管理</h1>
          <p className="mt-1 text-sm text-slate-500">所有 Agent 的运行统计和性能指标。</p>
        </section>

        <section className="rounded border border-slate-200 bg-white p-4">
          <ResourcePage
            query={query}
            emptyReason="暂无 Agent 数据"
            className="rounded border border-slate-200 bg-white p-4"
          >
            {() => (
              <div className="space-y-4">
                <DataTable<Agent>
                  columns={columns}
                  rows={query.data?.items ?? []}
                  getRowKey={(row) => row.agent_name}
                  caption="Agent 列表"
                />

                <div className="flex items-center justify-between border-t border-slate-200 pt-4">
                  <div className="text-sm text-slate-600">
                    第 {page + 1} 页，共 {totalPages} 页 | 总计 {query.data?.total ?? 0} 条
                  </div>
                  <div className="flex gap-2">
                    <button
                      disabled={page === 0 || query.isLoading}
                      onClick={() => setPage(page - 1)}
                      className="rounded border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      上一页
                    </button>
                    <button
                      disabled={page >= totalPages - 1 || query.isLoading}
                      onClick={() => setPage(page + 1)}
                      className="rounded border border-slate-300 px-3 py-2 text-sm font-medium hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      下一页
                    </button>
                  </div>
                </div>
              </div>
            )}
          </ResourcePage>
        </section>
      </div>
    </AppShell>
  );
}
