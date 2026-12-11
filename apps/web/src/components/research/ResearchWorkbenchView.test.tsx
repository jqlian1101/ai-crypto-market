import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

/**
 * 研究工作台视图回归。
 *
 * 锁定：
 * 1. 后端真实响应形状能正常渲染（含 query 回显）；
 * 2. 非法表单输入**不发请求**并给出提示；
 * 3. 空结果/数据不足不显示 NaN/undefined。
 */

const pollingSpy = vi.fn();

vi.mock("@/api/queries", () => ({
  usePollingQuery: (options: { path: string }) => pollingSpy(options),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/research",
}));

const { ResearchWorkbenchView } = await import("./ResearchWorkbenchView");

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

const MATCH = {
  id: "rw_BTCUSDT_SPOT_1h_20260101T000000Z",
  symbol: "BTCUSDT",
  similarity: 0.833,
  occurred_at: "2026-01-01T00:00:00+00:00",
  regime: "TREND_UP",
  summary: "24 根 1h 窗口",
};

describe("ResearchWorkbenchView", () => {
  beforeEach(() => {
    pollingSpy.mockReset();
  });

  it("渲染后端真实形状的结果", () => {
    pollingSpy.mockReturnValue(
      ready({
        matches: [MATCH],
        query: { symbol: "BTCUSDT", lookback_days: 30, limit: 20 },
        status: "OK",
      }),
    );

    render(wrapper(<ResearchWorkbenchView />));

    expect(screen.getByText("83%")).toBeInTheDocument();
    expect(screen.getByText("TREND_UP")).toBeInTheDocument();
    expect(screen.getByText("共 1 条")).toBeInTheDocument();
    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
  });

  it("数据不足时显示可解释原因，而不是空表格", () => {
    pollingSpy.mockReturnValue(
      ready({
        matches: [],
        status: "INSUFFICIENT_DATA",
        reason: "已收盘 K 线不足：需要至少 48 根，当前 10 根。",
      }),
    );

    render(wrapper(<ResearchWorkbenchView />));

    expect(screen.getByText(/历史已收盘 K 线不足/)).toBeInTheDocument();
    expect(screen.queryByTestId("data-table")).not.toBeInTheDocument();
  });

  it("非法输入不发请求并给出提示", async () => {
    pollingSpy.mockReturnValue(ready({ matches: [], status: "NO_MATCHES" }));

    render(wrapper(<ResearchWorkbenchView />));

    const symbolInput = screen.getByLabelText("标的");
    await userEvent.clear(symbolInput);
    await userEvent.type(symbolInput, "!!");
    await userEvent.click(screen.getByRole("button", { name: "检索" }));

    expect(screen.getByRole("alert")).toHaveTextContent(/标的/);
    // 非法输入不得改变请求路径（不发起新的检索）
    const paths = pollingSpy.mock.calls.map((call) => (call[0] as { path: string }).path);
    expect(paths.at(-1)).toBe("/api/v1/research/similar?symbol=BTCUSDT&lookback_days=30&limit=20");
    expect(paths.some((path) => path.includes("%21%21"))).toBe(false);
  });

  it("契约漂移（字段整体缺失）时不崩溃", () => {
    pollingSpy.mockReturnValue(ready({}));

    expect(() => render(wrapper(<ResearchWorkbenchView />))).not.toThrow();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
  });
});
