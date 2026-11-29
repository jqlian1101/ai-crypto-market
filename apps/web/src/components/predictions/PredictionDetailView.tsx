/**
 * 预测详情页面组件。
 *
 * 显示单条预测的完整信息及其评估结果。
 */

"use client";

import { usePredictionDetail } from "./usePredictions";
import { ResourcePage } from "@/components/common/ResourcePage";
import { AppShell } from "@/components/common/AppShell";
import Link from "next/link";

export interface PredictionDetailViewProps {
  predictionId: string;
}

function formatNumber(value: number | null, decimals = 2): string {
  if (value === null) return "—";
  return value.toFixed(decimals);
}

function formatPercentage(value: number | null, decimals = 2): string {
  if (value === null) return "—";
  return `${(value * 100).toFixed(decimals)}%`;
}

export function PredictionDetailView({ predictionId }: PredictionDetailViewProps) {
  const query = usePredictionDetail(predictionId);

  return (
    <AppShell>
      <div className="space-y-6">
        {/* 返回链接 */}
        <div>
          <Link href="/predictions" className="text-sm text-blue-600 hover:underline">
            ← 返回预测列表
          </Link>
        </div>

        {/* 页面标题 */}
        <section>
          <h1 className="text-xl font-semibold tracking-tight">预测详情</h1>
          <p className="mt-1 text-sm text-slate-500">
            预测 ID: <code className="font-mono text-xs text-slate-700">{predictionId}</code>
          </p>
        </section>

        {/* 内容 */}
        <ResourcePage
          query={query}
          emptyReason="找不到该预测"
          className="rounded border border-slate-200 bg-white p-6"
        >
          {() => {
            const data = query.data!;
            const pred = data.prediction;
            const eval_ = data.evaluation;

            return (
              <div className="space-y-8">
                {/* 预测基本信息 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">预测基本信息</h2>
                  <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
                    <div>
                      <p className="text-sm text-slate-600">资产</p>
                      <p className="mt-1 font-mono text-lg font-semibold">{pred.symbol}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">市场类型</p>
                      <p className="mt-1 text-lg font-semibold">{pred.market_type}</p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">预测方向</p>
                      <p className="mt-1">
                        <span
                          className={`inline-block rounded px-3 py-1 text-sm font-semibold ${
                            pred.direction === "LONG"
                              ? "bg-green-100 text-green-800"
                              : pred.direction === "SHORT"
                                ? "bg-red-100 text-red-800"
                                : "bg-slate-100 text-slate-800"
                          }`}
                        >
                          {pred.direction}
                        </span>
                      </p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">置信度</p>
                      <p className="mt-1 text-lg font-semibold">
                        {formatPercentage(pred.confidence, 1)}
                      </p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">发布时间</p>
                      <p className="mt-1 text-sm">
                        {new Date(pred.published_at).toLocaleString("zh-CN")}
                      </p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">到期时间</p>
                      <p className="mt-1 text-sm">
                        {new Date(pred.expiry_at).toLocaleString("zh-CN")}
                      </p>
                    </div>
                  </div>
                </section>

                {/* 预测概率分布 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">概率分布</h2>
                  <div className="grid gap-4 sm:grid-cols-3">
                    <div className="rounded border border-slate-200 p-4">
                      <p className="text-sm text-slate-600">看涨概率</p>
                      <p className="mt-2 text-2xl font-bold text-green-600">
                        {formatPercentage(pred.probability_up, 1)}
                      </p>
                    </div>
                    <div className="rounded border border-slate-200 p-4">
                      <p className="text-sm text-slate-600">中立概率</p>
                      <p className="mt-2 text-2xl font-bold text-slate-600">
                        {formatPercentage(pred.probability_flat, 1)}
                      </p>
                    </div>
                    <div className="rounded border border-slate-200 p-4">
                      <p className="text-sm text-slate-600">看跌概率</p>
                      <p className="mt-2 text-2xl font-bold text-red-600">
                        {formatPercentage(pred.probability_down, 1)}
                      </p>
                    </div>
                  </div>
                </section>

                {/* 价格目标 */}
                <section>
                  <h2 className="mb-4 text-lg font-semibold">价格目标</h2>
                  <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
                    <div>
                      <p className="text-sm text-slate-600">参考价格</p>
                      <p className="mt-1 font-mono text-lg font-semibold">
                        {formatNumber(pred.reference_price, 4)}
                      </p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">价格目标</p>
                      <p className="mt-1 font-mono text-lg font-semibold">
                        {formatNumber(pred.price_target, 4)}
                      </p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">区间下限</p>
                      <p className="mt-1 font-mono text-lg font-semibold">
                        {formatNumber(pred.price_interval_lower, 4)}
                      </p>
                    </div>
                    <div>
                      <p className="text-sm text-slate-600">区间上限</p>
                      <p className="mt-1 font-mono text-lg font-semibold">
                        {formatNumber(pred.price_interval_upper, 4)}
                      </p>
                    </div>
                  </div>
                </section>

                {/* 评估结果 */}
                {eval_ ? (
                  <section className="rounded-lg border-2 border-blue-200 bg-blue-50 p-6">
                    <h2 className="mb-4 text-lg font-semibold">评估结果</h2>
                    <div className="space-y-6">
                      {/* 方向评估 */}
                      <div>
                        <p className="text-sm font-semibold text-slate-700">方向评估</p>
                        <div className="mt-2 grid gap-4 sm:grid-cols-3">
                          <div className="rounded border border-slate-200 bg-white p-3">
                            <p className="text-xs text-slate-600">预测方向</p>
                            <p className="mt-1 font-mono text-sm font-semibold">
                              {eval_.direction_predicted}
                            </p>
                          </div>
                          <div className="rounded border border-slate-200 bg-white p-3">
                            <p className="text-xs text-slate-600">实际方向</p>
                            <p className="mt-1 font-mono text-sm font-semibold">
                              {eval_.direction_actual_label}
                            </p>
                          </div>
                          <div className="rounded border border-slate-200 bg-white p-3">
                            <p className="text-xs text-slate-600">是否正确</p>
                            <p
                              className={`mt-1 inline-block rounded px-2 py-1 text-xs font-semibold ${
                                eval_.direction_is_correct
                                  ? "bg-green-100 text-green-800"
                                  : "bg-red-100 text-red-800"
                              }`}
                            >
                              {eval_.direction_is_correct ? "✓ 正确" : "✗ 错误"}
                            </p>
                          </div>
                        </div>
                      </div>

                      {/* 收益指标 */}
                      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                        <div className="rounded border border-slate-200 bg-white p-4">
                          <p className="text-sm text-slate-600">收益率</p>
                          <p className="mt-2 text-xl font-bold">
                            {formatPercentage(eval_.return_pct, 2)}
                          </p>
                        </div>
                        <div className="rounded border border-slate-200 bg-white p-4">
                          <p className="text-sm text-slate-600">Brier 分数</p>
                          <p className="mt-2 text-xl font-bold">
                            {formatNumber(eval_.brier_score, 4)}
                          </p>
                        </div>
                        <div className="rounded border border-slate-200 bg-white p-4">
                          <p className="text-sm text-slate-600">区间命中</p>
                          <p
                            className={`mt-2 inline-block rounded px-2 py-1 text-sm font-semibold ${
                              eval_.interval_is_hit
                                ? "bg-green-100 text-green-800"
                                : "bg-red-100 text-red-800"
                            }`}
                          >
                            {eval_.interval_is_hit ? "✓ 命中" : "✗ 未命中"}
                          </p>
                        </div>
                        <div className="rounded border border-slate-200 bg-white p-4">
                          <p className="text-sm text-slate-600">区间宽度</p>
                          <p className="mt-2 text-xl font-bold">
                            {formatPercentage(eval_.interval_width_pct, 2)}
                          </p>
                        </div>
                      </div>

                      {/* 价格误差 */}
                      <div className="grid gap-4 sm:grid-cols-3">
                        <div className="rounded border border-slate-200 bg-white p-4">
                          <p className="text-sm text-slate-600">最大利润失利 (MFE)</p>
                          <p className="mt-2 text-lg font-bold">
                            {formatPercentage(eval_.mfe_pct, 2)}
                          </p>
                        </div>
                        <div className="rounded border border-slate-200 bg-white p-4">
                          <p className="text-sm text-slate-600">最大逆向亏损 (MAE)</p>
                          <p className="mt-2 text-lg font-bold">
                            {formatPercentage(eval_.mae_pct, 2)}
                          </p>
                        </div>
                        <div className="rounded border border-slate-200 bg-white p-4">
                          <p className="text-sm text-slate-600">平均绝对百分比误差 (MAPE)</p>
                          <p className="mt-2 text-lg font-bold">
                            {formatPercentage(eval_.price_error_mape, 2)}
                          </p>
                        </div>
                      </div>

                      {/* 评估元数据 */}
                      <div className="rounded border border-slate-200 bg-white p-4 text-sm">
                        <p className="text-slate-600">
                          评估时间: {new Date(eval_.evaluated_at).toLocaleString("zh-CN")}
                        </p>
                        {eval_.is_valid ? (
                          <p className="mt-1 text-green-700">✓ 评估有效</p>
                        ) : (
                          <p className="mt-1 text-red-700">✗ 评估无效 ({eval_.skip_reason})</p>
                        )}
                      </div>
                    </div>
                  </section>
                ) : (
                  <section className="rounded-lg border-2 border-yellow-200 bg-yellow-50 p-6">
                    <h2 className="mb-2 text-lg font-semibold">评估结果</h2>
                    <p className="text-sm text-yellow-800">
                      该预测尚未评估。评估将在预测到期后自动进行。
                    </p>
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
