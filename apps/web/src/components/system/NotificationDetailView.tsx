"use client";

import { AppShell } from "@/components/common/AppShell";
import { ResourcePage } from "@/components/common/ResourcePage";
import { useNotification } from "./useSystemData";

export function NotificationDetailView({ notificationId }: { notificationId: string }) {
  const query = useNotification(notificationId);

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">通知详情</h1>
          <p className="mt-1 text-sm text-slate-500">查看单条通知的渲染和投递结果。</p>
        </section>
        <ResourcePage query={query} emptyReason="找不到通知记录">
          {(data) => (
            <section className="rounded border border-slate-200 bg-white p-4">
              <dl className="grid gap-3 text-sm sm:grid-cols-2">
                <Field label="事件 ID" value={data.notification_event_id} mono />
                <Field label="事件类型" value={data.event_type} />
                <Field label="严重程度" value={data.severity} />
                <Field label="投递渠道" value={data.channel} />
                <Field label="投递状态" value={data.delivery_status} />
                <Field label="渲染类型" value={data.rendered_type} />
                <Field label="响应码" value={data.response_code ?? "—"} />
                <Field label="延迟（毫秒）" value={data.latency_ms == null ? "—" : String(data.latency_ms)} />
                <Field label="重试次数" value={String(data.retry_count)} />
                <Field label="测试消息" value={data.is_test ? "是" : "否"} />
                <Field label="补发消息" value={data.is_backfill ? "是" : "否"} />
              </dl>
              <div className="mt-4 border-t border-slate-100 pt-4">
                <h2 className="text-sm font-semibold">响应内容</h2>
                <pre className="mt-2 overflow-x-auto rounded bg-slate-50 p-3 text-xs">
                  {data.response_body == null ? "—" : JSON.stringify(data.response_body, null, 2)}
                </pre>
              </div>
            </section>
          )}
        </ResourcePage>
      </div>
    </AppShell>
  );
}

function Field({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className={mono ? "mt-1 break-all font-mono text-xs" : "mt-1"}>{value}</dd>
    </div>
  );
}
