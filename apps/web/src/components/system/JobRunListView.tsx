/**
 * 任务运行列表组件。
 */

"use client";

import { useState } from "react";
import Link from "next/link";
import { useJobRuns } from "./useSystemData";
import { DataTable } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import type { DataTableColumn } from "@/components/common/DataTable";
import type { JobRun } from "./useSystemData";

function getStatusColor(status: string): string {
  switch (status) {
    case "SUCCESS":
      return "bg-green-100 text-green-800";
    case "FAILED":
      return "bg-red-100 text-red-800";
    case "RUNNING":
      return "bg-blue-100 text-blue-800";
    case "PENDING":
      return "bg-yellow-100 text-yellow-800";
    default:
      return "bg-slate-100 text-slate-800";
  }
}

export function JobRunListView() {
  const [page, setPage] = useState(0);
  const limit = 50;
  const offset = page * limit;

  const query = useJobRuns(limit, offset);

  const columns: Array<DataTableColumn<JobRun>> = [
    {
      key: "run_id",
      header: "运行 ID",
      sticky: true,
      render: (row) => (
        <Link
          href={`/jobs/${row.run_id}`}
          className="font-mono text-xs text-blue-600 hover:underline"
        >
          {row.run_id.substring(0, 8)}...
        </Link>
      ),
    },
    {
      key: "job_name",
      header: "任务名",
      render: (row) => <span className="font-medium">{row.job_name}</span>,
    },
    {
      key: "status",
      header: "状态",
      render: (row) => (
        <span
          className={`inline-block rounded px-2 py-1 text-xs font-semibold ${getStatusColor(row.status)}`}
        >
          {row.status}
        </span>
      ),
    },
    {
      key: "started_at",
      header: "开始时间",
      render: (row) => new Date(row.started_at).toLocaleString("zh-CN"),
    },
    {
      key: "duration_ms",
      header: "耗时",
      align: "right",
      render: (row) => (row.duration_ms ? `${row.duration_ms}ms` : "—"),
    },
  ];

  const totalPages = query.data ? Math.ceil(query.data.total / limit) : 1;

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">任务运行</h1>
          <p className="mt-1 text-sm text-slate-500">后台任务的运行历史和状态。</p>
        </section>

        <section className="rounded border border-slate-200 bg-white p-4">
          <ResourcePage
            query={query}
            emptyReason="暂无任务运行记录"
            className="rounded border border-slate-200 bg-white p-4"
          >
            {() => (
              <div className="space-y-4">
                <DataTable<JobRun>
                  columns={columns}
                  rows={query.data?.items ?? []}
                  getRowKey={(row) => row.run_id}
                  caption="任务运行列表"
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
