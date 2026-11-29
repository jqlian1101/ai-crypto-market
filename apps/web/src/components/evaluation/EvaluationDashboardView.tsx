/**
 * 评估仪表板组件。
 *
 * 显示系统总体统计和关键指标。
 */

"use client";

import { useEvaluationSummary } from "./useEvaluation";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import Link from "next/link";

function formatPercentage(value: number | null, decimals = 2): string {
  if (value === null || isNaN(value)) return "—";
  return `${(value * 100).toFixed(decimals)}%`;
}

function formatNumber(value: number | null, decimals = 2): string {
  if (value === null) return "—";
  return value.toFixed(decimals);
}

export function EvaluationDashboardView() {
  const query = useEvaluationSummary();

  return (
    <AppShell>
      <div className="space-y-6">
        {/* 标题 */}
        <section>
          <h1 className="text-xl font-semibold tracking-tight">评估仪表板</h1>
          <p className="mt-1 text-sm text-slate-500">预测评估系统总体统计和性能指标。</p>
        </section>

        {/* 内容 */}
        <ResourcePage
          query={query}
          emptyReason="暂无评估数据"
          className="rounded border border-slate-200 bg-white p-4"
        >
          {() => {
            const data = query.data!;
            const evaluatedRate =
              data.total_predictions > 0 ? data.evaluated_predictions / data.total_predictions : 0;

            return (
              <div className="space-y-8">
                {/* 关键指标卡片 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">关键指标</h2>
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {/* 总预测数 */}
                    <div className="rounded-lg border border-slate-200 bg-gradient-to-br from-blue-50 to-blue-100 p-6">
                      <p className="text-sm font-medium text-slate-600">总预测数</p>
                      <p className="mt-2 text-3xl font-bold text-blue-900">
                        {data.total_predictions.toLocaleString()}
                      </p>
                      <p className="mt-2 text-xs text-blue-700">所有历史预测的总数</p>
                    </div>

                    {/* 已评估数 */}
                    <div className="rounded-lg border border-slate-200 bg-gradient-to-br from-green-50 to-green-100 p-6">
                      <p className="text-sm font-medium text-slate-600">已评估数</p>
                      <p className="mt-2 text-3xl font-bold text-green-900">
                        {data.evaluated_predictions.toLocaleString()}
                      </p>
                      <p className="mt-2 text-xs text-green-700">
                        {formatPercentage(evaluatedRate, 1)} 已评估
                      </p>
                    </div>

                    {/* 待评估数 */}
                    <div className="rounded-lg border border-slate-200 bg-gradient-to-br from-yellow-50 to-yellow-100 p-6">
                      <p className="text-sm font-medium text-slate-600">待评估数</p>
                      <p className="mt-2 text-3xl font-bold text-yellow-900">
                        {data.pending_predictions.toLocaleString()}
                      </p>
                      <p className="mt-2 text-xs text-yellow-700">等待评估的预测</p>
                    </div>
                  </div>
                </section>

                {/* 性能指标 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">性能指标</h2>
                  <div className="grid gap-4 sm:grid-cols-2">
                    {/* 平均准确率 */}
                    <div className="rounded-lg border-2 border-slate-200 bg-white p-6">
                      <div className="flex items-start justify-between">
                        <div>
                          <p className="text-sm font-medium text-slate-600">平均准确率</p>
                          <p className="mt-2 text-4xl font-bold text-slate-900">
                            {formatPercentage(data.accuracy_mean, 1)}
                          </p>
                          <p className="mt-2 text-sm text-slate-500">所有已评估预测的平均准确率</p>
                        </div>
                        <div className="rounded-full bg-blue-100 p-3">
                          <svg
                            className="h-6 w-6 text-blue-600"
                            fill="currentColor"
                            viewBox="0 0 20 20"
                          >
                            <path d="M9 2a1 1 0 000 2h2a1 1 0 100-2H9z" />
                            <path
                              fillRule="evenodd"
                              d="M4 5a2 2 0 012-2 1 1 0 000 2v3h3V5a1 1 0 000-2 2 2 0 00-2 2v3H4V5zm0 6a1 1 0 100 2h10a1 1 0 100-2H4z"
                              clipRule="evenodd"
                            />
                          </svg>
                        </div>
                      </div>
                    </div>

                    {/* 平均 Brier 分数 */}
                    <div className="rounded-lg border-2 border-slate-200 bg-white p-6">
                      <div className="flex items-start justify-between">
                        <div>
                          <p className="text-sm font-medium text-slate-600">平均 Brier 分数</p>
                          <p className="mt-2 text-4xl font-bold text-slate-900">
                            {formatNumber(data.brier_mean, 3)}
                          </p>
                          <p className="mt-2 text-sm text-slate-500">越低越好（范围 0-1）</p>
                        </div>
                        <div className="rounded-full bg-purple-100 p-3">
                          <svg
                            className="h-6 w-6 text-purple-600"
                            fill="currentColor"
                            viewBox="0 0 20 20"
                          >
                            <path d="M2 11a1 1 0 011-1h2a1 1 0 011 1v5a1 1 0 01-1 1H3a1 1 0 01-1-1v-5zM8 7a1 1 0 011-1h2a1 1 0 011 1v9a1 1 0 01-1 1H9a1 1 0 01-1-1V7zM14 4a1 1 0 011-1h2a1 1 0 011 1v12a1 1 0 01-1 1h-2a1 1 0 01-1-1V4z" />
                          </svg>
                        </div>
                      </div>
                    </div>
                  </div>
                </section>

                {/* 评估进度 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">评估进度</h2>
                  <div className="rounded-lg border border-slate-200 bg-white p-6">
                    <div className="flex items-center justify-between">
                      <div className="flex-1">
                        <div className="mb-2 flex items-center justify-between">
                          <span className="text-sm font-medium text-slate-600">完成度</span>
                          <span className="text-sm font-semibold text-slate-900">
                            {formatPercentage(evaluatedRate, 0)}
                          </span>
                        </div>
                        <div className="h-3 w-full overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full bg-gradient-to-r from-blue-500 to-blue-600 transition-all duration-300"
                            style={{
                              width: `${Math.min(100, Math.round(evaluatedRate * 100))}%`,
                            }}
                          />
                        </div>
                      </div>
                    </div>
                    <div className="mt-4 grid gap-4 sm:grid-cols-3">
                      <div className="text-center">
                        <p className="text-sm text-slate-600">已完成</p>
                        <p className="mt-1 text-lg font-semibold text-green-600">
                          {data.evaluated_predictions}
                        </p>
                      </div>
                      <div className="text-center">
                        <p className="text-sm text-slate-600">待完成</p>
                        <p className="mt-1 text-lg font-semibold text-yellow-600">
                          {data.pending_predictions}
                        </p>
                      </div>
                      <div className="text-center">
                        <p className="text-sm text-slate-600">合计</p>
                        <p className="mt-1 text-lg font-semibold text-slate-900">
                          {data.total_predictions}
                        </p>
                      </div>
                    </div>
                  </div>
                </section>

                {/* 最后更新时间 */}
                {data.last_evaluation_at && (
                  <section className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-600">
                    <p>最后评估时间：{new Date(data.last_evaluation_at).toLocaleString("zh-CN")}</p>
                  </section>
                )}

                {/* 详细报表链接 */}
                <section className="rounded-lg border border-slate-200 bg-blue-50 p-6">
                  <h3 className="mb-3 text-sm font-semibold text-slate-900">查看详细分析</h3>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <Link
                      href="/evaluation/accuracy"
                      className="rounded border border-blue-300 bg-white px-4 py-2 text-sm text-blue-600 hover:bg-blue-50"
                    >
                      → 准确率排行
                    </Link>
                    <Link
                      href="/evaluation/rules"
                      className="rounded border border-blue-300 bg-white px-4 py-2 text-sm text-blue-600 hover:bg-blue-50"
                    >
                      → 规则有效性
                    </Link>
                    <Link
                      href="/evaluation/brier"
                      className="rounded border border-blue-300 bg-white px-4 py-2 text-sm text-blue-600 hover:bg-blue-50"
                    >
                      → Brier 时间序列
                    </Link>
                    <Link
                      href="/evaluation/heatmap"
                      className="rounded border border-blue-300 bg-white px-4 py-2 text-sm text-blue-600 hover:bg-blue-50"
                    >
                      → 资产热力图
                    </Link>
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
