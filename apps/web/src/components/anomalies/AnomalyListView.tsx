/**
 * 异动事件列表组件。
 */

"use client";

import { useState } from "react";
import Link from "next/link";
import { useAnomalies } from "./useAnomalies";
import { DataTable } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import type { DataTableColumn } from "@/components/common/DataTable";
import type { Anomaly } from "./useAnomalies";

function getSeverityColor(severity: string): string {
  switch (severity) {
    case "CRITICAL":
      return "bg-red-100 text-red-800";
    case "HIGH":
      return "bg-orange-100 text-orange-800";
    case "MEDIUM":
      return "bg-yellow-100 text-yellow-800";
    case "LOW":
      return "bg-green-100 text-green-800";
    default:
      return "bg-slate-100 text-slate-800";
  }
}

export function AnomalyListView() {
  const [page, setPage] = useState(0);
  const limit = 50;
  const offset = page * limit;

  const query = useAnomalies(limit, offset);

  const columns: Array<DataTableColumn<Anomaly>> = [
    {
      key: "symbol",
      header: "资产",
      sticky: true,
      render: (row) => (
        <Link
          href={`/anomalies/${row.anomaly_id}`}
          className="font-mono text-blue-600 hover:underline"
        >
          {row.symbol}
        </Link>
      ),
    },
    {
      key: "rule_name",
      header: "规则",
      render: (row) => <span className="text-sm">{row.rule_name}</span>,
    },
    {
      key: "severity",
      header: "严重程度",
      render: (row) => (
        <span
          className={`inline-block rounded px-2 py-1 text-xs font-semibold ${getSeverityColor(row.severity)}`}
        >
          {row.severity}
        </span>
      ),
    },
    {
      key: "triggered_at",
      header: "触发时间",
      render: (row) => new Date(row.triggered_at).toLocaleString("zh-CN"),
    },
    {
      key: "status",
      header: "状态",
      render: (row) => <span className="text-sm text-slate-600">{row.status}</span>,
    },
  ];

  const totalPages = query.data ? Math.ceil(query.data.total / limit) : 1;

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">异动事件</h1>
          <p className="mt-1 text-sm text-slate-500">市场异动检测规则的触发事件。</p>
        </section>

        <section className="rounded border border-slate-200 bg-white p-4">
          <ResourcePage
            query={query}
            emptyReason="暂无异动事件"
            className="rounded border border-slate-200 bg-white p-4"
          >
            {() => (
              <div className="space-y-4">
                <DataTable<Anomaly>
                  columns={columns}
                  rows={query.data?.items ?? []}
                  getRowKey={(row) => row.anomaly_id}
                  caption="异动事件列表"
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
