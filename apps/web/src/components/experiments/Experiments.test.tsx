import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

/**
 * 实验列表/详情组件测试（mock 数据层）。
 *
 * 口径要求：
 * - 方向一致率**不是准确率**；
 * - 样本不足显示 INSUFFICIENT_SAMPLE，不显示百分比；
 * - 缺失数值显示 `—`，绝不显示 `NaN` / `undefined`。
 */

const listSpy = vi.fn();
const detailSpy = vi.fn();

vi.mock("./useExperiments", async () => {
  const actual = await vi.importActual<typeof import("./useExperiments")>("./useExperiments");
  return {
    ...actual,
    useExperiments: () => listSpy(),
    useExperiment: () => detailSpy(),
  };
});

vi.mock("next/navigation", () => ({
  usePathname: () => "/experiments",
}));

const { ExperimentDetailView, ExperimentListView } = await import("./index");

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

const INSUFFICIENT = {
  comparable_pairs: 2,
  agreements: 1,
  agreement_rate: null,
  min_sample_size: 30,
  status: "INSUFFICIENT_SAMPLE" as const,
  can_rank: false,
};

const SUMMARY = {
  id: "20261128T144057Z",
  kind: "PAIRED_AGENT_COMPARISON",
  status: "AVAILABLE" as const,
  generated_at: "2026-11-28T14:40:57Z",
  pair_count: 5,
  origin: "OFFLINE_PAIRED_EXPERIMENT",
  agreement: INSUFFICIENT,
  error_code: null,
};

const PATH_STATS = {
  ok_count: 4,
  failed_count: 1,
  latency_p50_ms: 6274,
  latency_mean_ms: 6212,
  latency_sample_size: 4,
  input_tokens: 129404,
  output_tokens: 4507,
  total_tokens: 133911,
  cost_usd: "0.0442296",
};

const PATH = {
  ok: true,
  direction: "BEARISH" as const,
  latency_ms: 4866,
  input_tokens: 32391,
  output_tokens: 860,
  cost_usd: "0.0107493",
  error: null,
  evidence_count: 3,
  effective_tier: null,
  degraded_reason: null,
  missing_agents: [],
  conflicts: null,
};

const DETAIL = {
  ...SUMMARY,
  source_script: "scripts/compare_agents.py",
  read_only: true,
  note: "只读",
  paths: { single: PATH_STATS, multi: PATH_STATS },
  missing_agents: ["risk"],
  pairs: [
    {
      snapshot_id: "snap_1",
      as_of: "2026-11-28T09:20:36+00:00",
      agreement: "NOT_COMPARABLE" as const,
      single: PATH,
      multi: { ...PATH, direction: "UNKNOWN" as const, ok: true },
    },
    {
      snapshot_id: "snap_2",
      as_of: "2026-11-28T09:20:20+00:00",
      agreement: "AGREE" as const,
      single: PATH,
      multi: PATH,
    },
  ],
};

describe("ExperimentListView", () => {
  beforeEach(() => {
    listSpy.mockReset();
  });

  it("样本不足时显示 INSUFFICIENT_SAMPLE，而非百分比", () => {
    listSpy.mockReturnValue(ready({ items: [SUMMARY], total: 1, corrupt_count: 0 }));

    render(wrapper(<ExperimentListView />));

    const badge = screen.getByTestId("agreement-insufficient");
    expect(badge).toHaveTextContent("INSUFFICIENT_SAMPLE");
    expect(badge.textContent).not.toContain("%");
    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
  });

  it("标题明确标注方向一致率不是准确率", () => {
    listSpy.mockReturnValue(ready({ items: [SUMMARY], total: 1, corrupt_count: 0 }));

    render(wrapper(<ExperimentListView />));

    expect(screen.getByText("方向一致率（非准确率）")).toBeInTheDocument();
  });

  it("损坏产物显示为损坏并统计数量", () => {
    listSpy.mockReturnValue(
      ready({
        items: [
          { ...SUMMARY, status: "CORRUPT", agreement: null, error_code: "artifact_invalid_json" },
        ],
        total: 1,
        corrupt_count: 1,
      }),
    );

    render(wrapper(<ExperimentListView />));

    expect(screen.getByText("产物损坏")).toBeInTheDocument();
    expect(screen.getByText(/1 个产物损坏/)).toBeInTheDocument();
  });

  it("空列表显示 EMPTY 态与下一步", () => {
    listSpy.mockReturnValue(ready({ items: [], total: 0, corrupt_count: 0 }));

    render(wrapper(<ExperimentListView />));

    expect(screen.getByTestId("empty-state")).toBeInTheDocument();
    expect(screen.getByText(/生成 docs\/experiments\/\*\.json 后刷新/)).toBeInTheDocument();
  });
});

describe("ExperimentDetailView", () => {
  beforeEach(() => {
    detailSpy.mockReset();
  });

  it("渲染样本数、成功/失败、p50 延迟与总 token/成本", () => {
    detailSpy.mockReturnValue(ready(DETAIL));

    render(wrapper(<ExperimentDetailView experimentId="20261128T144057Z" />));

    expect(screen.getAllByText("4 / 1")).toHaveLength(2);
    expect(screen.getAllByText("6,274ms")).toHaveLength(2);
    expect(screen.getAllByText("133,911")).toHaveLength(2);
    expect(screen.getAllByText("0.044230")).toHaveLength(2);
    expect(screen.getByText(/INSUFFICIENT_SAMPLE/)).toBeInTheDocument();
    expect(screen.getByText(/risk/)).toBeInTheDocument();
  });

  it("UNKNOWN 方向显示为不可用，且标记为不可比较", () => {
    detailSpy.mockReturnValue(ready(DETAIL));

    render(wrapper(<ExperimentDetailView experimentId="20261128T144057Z" />));

    expect(screen.getByText("不可用/未知")).toBeInTheDocument();
    expect(screen.getByText("NOT_COMPARABLE")).toBeInTheDocument();
  });

  it("字段缺失（契约漂移）时不崩溃，显示 —", () => {
    detailSpy.mockReturnValue(
      ready({
        ...DETAIL,
        agreement: null,
        pair_count: null,
        paths: {
          single: { ...PATH_STATS, latency_p50_ms: null, cost_usd: null },
          multi: PATH_STATS,
        },
      }),
    );

    expect(() =>
      render(wrapper(<ExperimentDetailView experimentId="20261128T144057Z" />)),
    ).not.toThrow();
    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(1);
  });
});
