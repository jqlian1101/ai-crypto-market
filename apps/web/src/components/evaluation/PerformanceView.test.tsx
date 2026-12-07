import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

/**
 * 2026-12-04 `/performance` 崩溃回归。
 *
 * 事故现象：`TypeError: Cannot read properties of undefined (reading 'toFixed')`
 * 根因：`useEvaluation.ts` 声明的字段名（`brier_mean` / `evaluated_predictions`）
 * 与后端 `evaluation_api.get_evaluation_summary()` 实际返回的
 * （`brier_avg` / `evaluated`）不一致，渲染期读到 `undefined`。
 *
 * 本测试用**后端真实响应形状**喂给视图，锁定字段契约。
 */

const summarySpy = vi.fn();
const accuracySpy = vi.fn();
const rulesSpy = vi.fn();

vi.mock("./useEvaluation", async () => {
  const actual = await vi.importActual<typeof import("./useEvaluation")>("./useEvaluation");
  return {
    ...actual,
    useEvaluationSummary: () => summarySpy(),
    useAccuracyRanking: () => accuracySpy(),
    useRuleEffectiveness: () => rulesSpy(),
  };
});

vi.mock("next/navigation", () => ({
  usePathname: () => "/performance",
}));

const { PerformanceView } = await import("./PerformanceView");

function ready<T>(data: T) {
  return {
    data,
    error: null,
    isPending: false,
    isError: false,
    refetch: vi.fn(),
  };
}

function wrapper(children: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("PerformanceView", () => {
  beforeEach(() => {
    accuracySpy.mockReturnValue(ready([]));
    rulesSpy.mockReturnValue(ready([]));
  });

  it("后端无有效样本（accuracy_avg / brier_avg 均为 null）时不崩溃，显示 —", () => {
    // 后端真实返回形状：avg() 无样本时为 NULL
    summarySpy.mockReturnValue(
      ready({
        total_predictions: 10,
        evaluated: 0,
        pending: 10,
        accuracy_avg: null,
        brier_avg: null,
        last_evaluation_at: null,
        next_evaluation_at: "2026-12-04T08:35:00+00:00",
      }),
    );

    render(wrapper(<PerformanceView />));

    // 事故点：这里以前抛 TypeError
    expect(screen.getByText("平均 Brier（越低越好）")).toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("0 / 10")).toBeInTheDocument();
    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
  });

  it("有值时按正确单位渲染（accuracy_avg 已是百分数，不再乘 100）", () => {
    summarySpy.mockReturnValue(
      ready({
        total_predictions: 20,
        evaluated: 12,
        pending: 8,
        accuracy_avg: 62.5,
        brier_avg: 0.1875,
        last_evaluation_at: "2026-12-04T08:00:00+00:00",
        next_evaluation_at: "2026-12-04T08:35:00+00:00",
      }),
    );

    render(wrapper(<PerformanceView />));

    expect(screen.getByText("62.5%")).toBeInTheDocument();
    expect(screen.getByText("0.188")).toBeInTheDocument();
    expect(screen.getByText("12 / 20")).toBeInTheDocument();
  });

  it("字段整体缺失（契约漂移）时仍不崩溃", () => {
    summarySpy.mockReturnValue(ready({}));

    expect(() => render(wrapper(<PerformanceView />))).not.toThrow();
    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
  });
});
