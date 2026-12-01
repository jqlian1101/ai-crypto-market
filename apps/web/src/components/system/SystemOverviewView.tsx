/**
 * 系统健康总览（PRD 第 35.6 节）。
 *
 * 数据来源：
 * - `GET /ready`：数据库 / Redis 就绪探针（根路径，不鉴权）
 * - `GET /api/v1/system/events`：系统事件流（鉴权）
 */

"use client";

import { usePollingQuery } from "@/api/queries";
import type { ReadyPayload } from "@/api/types";
import { AppShell } from "@/components/common/AppShell";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";

import { SystemHealthPanel } from "./SystemHealthPanel";

export interface SystemEventItem {
  id: string;
  occurred_at: string;
  severity: "INFO" | "WARN" | "CRITICAL";
  category: string;
  message: string;
  context: Record<string, unknown>;
}

function severityClass(severity: SystemEventItem["severity"]): string {
  switch (severity) {
    case "CRITICAL":
      return "bg-red-100 text-red-800";
    case "WARN":
      return "bg-amber-100 text-amber-800";
    default:
      return "bg-slate-100 text-slate-700";
  }
}

const EVENT_COLUMNS: Array<DataTableColumn<SystemEventItem>> = [
  {
    key: "occurred_at",
    header: "发生时间",
    sticky: true,
    render: (row) => new Date(row.occurred_at).toLocaleString("zh-CN"),
  },
  {
    key: "severity",
    header: "级别",
    render: (row) => (
      <span className={`inline-block rounded px-2 py-1 text-xs font-semibold ${severityClass(row.severity)}`}>
        {row.severity}
      </span>
    ),
  },
  { key: "category", header: "类别" },
  { key: "message", header: "内容" },
];

export function SystemOverviewView() {
  const ready = usePollingQuery<ReadyPayload>({
    queryKey: ["system", "ready"],
    path: "/ready",
    intervalMs: 30_000,
  });

  const events = usePollingQuery<SystemEventItem[]>({
    queryKey: ["system", "events", { limit: 50 }],
    path: "/api/v1/system/events?limit=50",
    intervalMs: 30_000,
  });

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">系统健康</h1>
          <p className="mt-1 text-sm text-slate-500">依赖探针状态与系统事件流。</p>
        </section>

        <ResourcePage
          query={ready}
          emptyReason="探针未返回结果"
          className="rounded border border-slate-200 bg-white p-4"
        >
          {(data) => (
            <SystemHealthPanel
              status={data.status}
              checks={data.checks}
              metadata={{ 探针: "/ready（就绪）" }}
            />
          )}
        </ResourcePage>

        <section className="rounded border border-slate-200 bg-white p-4">
          <h2 className="mb-3 text-sm font-semibold">最近系统事件</h2>
          <ResourcePage
            query={events}
            isEmpty={(rows) => rows.length === 0}
            emptyReason="近期无系统事件"
            emptyNextStep="系统事件由调度与探针产生；本列表为空表示最近没有记录。"
          >
            {(rows) => (
              <DataTable<SystemEventItem>
                columns={EVENT_COLUMNS}
                rows={rows}
                getRowKey={(row) => row.id}
                caption="系统事件列表"
              />
            )}
          </ResourcePage>
        </section>
      </div>
    </AppShell>
  );
}
