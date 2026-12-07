import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

/**
 * 2026-12-04 `/agents/[name]` 崩溃回归。
 *
 * 事故现象：`TypeError: Cannot read properties of undefined (reading 'toLocaleString')`
 * 根因：`GET /api/v1/agents/{agent_name}` 把统计字段放在 `statistics` 节点下
 * （见 `routers/v1/agents.py::get_agent_detail`），而前端 `useAgent()` 复用了
 * 列表项的**平铺**类型 `Agent`，渲染期 `agent.total_runs` 为 `undefined`。
 *
 * 本测试用**后端真实响应形状**喂给视图，锁定字段契约。
 */

const agentSpy = vi.fn();

vi.mock("./useAgents", async () => {
  const actual = await vi.importActual<typeof import("./useAgents")>("./useAgents");
  return {
    ...actual,
    useAgent: () => agentSpy(),
  };
});

vi.mock("next/navigation", () => ({
  usePathname: () => "/agents/master",
}));

const { AgentDetailView } = await import("./AgentDetailView");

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

describe("AgentDetailView", () => {
  beforeEach(() => {
    agentSpy.mockReset();
  });

  it("按详情接口的真实嵌套形状（statistics / recent_runs）渲染", () => {
    agentSpy.mockReturnValue(
      ready({
        agent_name: "master",
        version: "1.0.0",
        model_id: "gpt-4",
        prompt_version: "v1",
        time_horizon: "1h",
        statistics: {
          total_runs: 120,
          successful_runs: 100,
          failed_runs: 20,
          success_rate: 83.333333,
          avg_duration_ms: 4200,
        },
        recent_runs: [
          {
            run_id: "run_1",
            status: "SUCCESS",
            tier: "TIER_STANDARD",
            started_at: "2026-12-04T08:00:00+00:00",
            finished_at: "2026-12-04T08:00:04+00:00",
            duration_ms: 4200,
            degraded: false,
            degraded_reason: null,
          },
        ],
      }),
    );

    render(wrapper(<AgentDetailView agentName="master" />));

    // 事故点：这里以前抛 TypeError
    expect(screen.getByText("120")).toBeInTheDocument();
    expect(screen.getByText("100")).toBeInTheDocument();
    expect(screen.getByText("20")).toBeInTheDocument();
    // 平均耗时卡片与运行记录行都显示 4,200ms
    expect(screen.getAllByText("4,200ms")).toHaveLength(2);
    expect(screen.getByText("83.3%")).toBeInTheDocument();
    expect(screen.getByText("SUCCESS")).toBeInTheDocument();
    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
  });

  it("statistics 整体缺失（契约漂移）时不崩溃，显示 —", () => {
    agentSpy.mockReturnValue(
      ready({
        agent_name: "master",
        version: "1.0.0",
        model_id: "gpt-4",
        prompt_version: "v1",
        time_horizon: "1h",
        recent_runs: [],
      }),
    );

    expect(() => render(wrapper(<AgentDetailView agentName="master" />))).not.toThrow();

    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("暂无运行记录")).toBeInTheDocument();
    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
  });

  it("零值仍然渲染为 0，不被误判为缺失", () => {
    agentSpy.mockReturnValue(
      ready({
        agent_name: "master",
        version: "1.0.0",
        model_id: "gpt-4",
        prompt_version: "v1",
        time_horizon: "1h",
        statistics: {
          total_runs: 0,
          successful_runs: 0,
          failed_runs: 0,
          success_rate: 0,
          avg_duration_ms: 0,
        },
        recent_runs: [],
      }),
    );

    render(wrapper(<AgentDetailView agentName="master" />));

    expect(screen.getAllByText("0").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("0.0%")).toBeInTheDocument();
    expect(screen.getByText("0ms")).toBeInTheDocument();
  });
});
