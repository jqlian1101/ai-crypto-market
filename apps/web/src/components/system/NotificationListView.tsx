/**
 * 通知投递列表组件。
 */

"use client";

import { useState } from "react";
import Link from "next/link";
import { useNotifications } from "./useSystemData";
import { DataTable } from "@/components/common/DataTable";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import type { DataTableColumn } from "@/components/common/DataTable";
import type { Notification } from "./useSystemData";

function getStatusColor(status: string): string {
  switch (status) {
    case "SUCCESS":
      return "bg-green-100 text-green-800";
    case "FAILED":
      return "bg-red-100 text-red-800";
    case "PENDING":
    case "RATE_LIMITED":
      return "bg-yellow-100 text-yellow-800";
    default:
      return "bg-slate-100 text-slate-800";
  }
}

function getChannelColor(channel: string): string {
  switch (channel) {
    case "EMAIL":
      return "text-blue-600";
    case "SLACK":
      return "text-purple-600";
    case "WEBHOOK":
      return "text-green-600";
    default:
      return "text-slate-600";
  }
}

export function NotificationListView() {
  const [page, setPage] = useState(0);
  const limit = 50;
  const offset = page * limit;

  const query = useNotifications(limit, offset);

  const columns: Array<DataTableColumn<Notification>> = [
    {
      key: "notification_event_id",
      header: "事件 ID",
      sticky: true,
      render: (row) => (
        <Link
          href={`/notifications/${row.notification_event_id}`}
          className="font-mono text-xs text-blue-600 hover:underline"
        >
          {row.notification_event_id.substring(0, 8)}...
        </Link>
      ),
    },
    {
      key: "event_type",
      header: "事件类型",
      render: (row) => <span className="text-sm">{row.event_type}</span>,
    },
    {
      key: "channel",
      header: "投递渠道",
      render: (row) => (
        <span className={`font-mono text-sm font-semibold ${getChannelColor(row.channel)}`}>
          {row.channel}
        </span>
      ),
    },
    {
      key: "delivery_status",
      header: "状态",
      render: (row) => (
        <span
          className={`inline-block rounded px-2 py-1 text-xs font-semibold ${getStatusColor(row.delivery_status)}`}
        >
          {row.delivery_status}
        </span>
      ),
    },
    {
      key: "created_at",
      header: "创建时间",
      render: (row) => new Date(row.created_at).toLocaleString("zh-CN"),
    },
    {
      key: "latency_ms",
      header: "延迟",
      render: (row) => (row.latency_ms == null ? "—" : `${row.latency_ms} ms`),
    },
  ];

  const totalPages = query.data ? Math.ceil(query.data.total / limit) : 1;

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">通知投递</h1>
          <p className="mt-1 text-sm text-slate-500">异动事件、任务状态等的通知投递记录。</p>
        </section>

        <section className="rounded border border-slate-200 bg-white p-4">
          <ResourcePage
            query={query}
            emptyReason="暂无通知记录"
            isEmpty={(data) => data.items.length === 0}
            className="rounded border border-slate-200 bg-white p-4"
          >
            {() => (
              <div className="space-y-4">
                <DataTable<Notification>
                  columns={columns}
                  rows={query.data?.items ?? []}
                  getRowKey={(row) => row.notification_event_id}
                  caption="通知投递列表"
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
