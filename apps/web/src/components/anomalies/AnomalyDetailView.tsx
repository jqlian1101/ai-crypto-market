/**
 * 异动事件详情组件。
 */

"use client";

import { useAnomaly } from "./useAnomalies";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import Link from "next/link";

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

export interface AnomalyDetailViewProps {
  anomalyId: string;
}

export function AnomalyDetailView({ anomalyId }: AnomalyDetailViewProps) {
  const query = useAnomaly(anomalyId);

  return (
    <AppShell>
      <div className="space-y-6">
        <div>
          <Link href="/anomalies" className="text-sm text-blue-600 hover:underline">
            ← 返回异动事件列表
          </Link>
        </div>

        <section>
          <h1 className="text-xl font-semibold tracking-tight">异动事件详情</h1>
          <p className="mt-1 text-sm text-slate-500">
            异动 ID: <code className="font-mono text-xs text-slate-700">{anomalyId}</code>
          </p>
        </section>

        <ResourcePage
          query={query}
          emptyReason="找不到该异动事件"
          className="rounded border border-slate-200 bg-white p-6"
        >
          {() => {
            const anomaly = query.data!;

            return (
              <div className="space-y-6">
                <section>
                  <h2 className="mb-4 text-lg font-semibold">基本信息</h2>
                  <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
                    <div>
                      <p className="text-sm text-slate-600">资产</p>
                      <p className="mt-1 font-mono text-lg font-semibold">{anomaly.symbol}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">规则</p>
                      <p className="mt-1 text-lg font-semibold">{anomaly.rule_name}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">严重程度</p>
                      <p className="mt-1">
                        <span
                          className={`inline-block rounded px-3 py-1 text-sm font-semibold ${getSeverityColor(
                            anomaly.severity,
                          )}`}
                        >
                          {anomaly.severity}
                        </span>
                      </p>
                    </div>
                  </div>
                </section>

                <section>
                  <h2 className="mb-4 text-lg font-semibold">事件信息</h2>
                  <div className="space-y-3 rounded border border-slate-200 bg-slate-50 p-4">
                    <div>
                      <p className="text-sm text-slate-600">触发时间</p>
                      <p className="mt-1 text-sm">
                        {new Date(anomaly.triggered_at).toLocaleString("zh-CN")}
                      </p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">状态</p>
                      <p className="mt-1 text-sm font-semibold">{anomaly.status}</p>
                    </div>
                    {anomaly.rule_description && (
                      <div>
                        <p className="text-sm text-slate-600">规则描述</p>
                        <p className="mt-1 text-sm">{anomaly.rule_description}</p>
                      </div>
                    )}
                  </div>
                </section>
              </div>
            );
          }}
        </ResourcePage>
      </div>
    </AppShell>
  );
}
