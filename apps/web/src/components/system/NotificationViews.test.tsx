import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

/**
 * 通知投递列表/详情组件测试（mock 数据层）。
 *
 * 契约以后端 `routers/v1/deliveries.py` 为准：
 * - 列表项：notification_event_id / event_type / severity / channel /
 *   delivery_status / created_at / latency_ms / retry_count
 * - 详情额外：rendered_type / response_code / response_body / is_test / is_backfill
 *
 * 列表里的「事件 ID」链接指向 `/notifications/[id]`，必须存在对应详情页，
 * 否则是死链。
 */

const listSpy = vi.fn();
const detailSpy = vi.fn();

vi.mock("./useSystemData", async () => {
  const actual = await vi.importActual<typeof import("./useSystemData")>("./useSystemData");
  return {
    ...actual,
    useNotifications: () => listSpy(),
    useNotification: () => detailSpy(),
  };
});

vi.mock("next/navigation", () => ({
  usePathname: () => "/notifications",
}));

const { NotificationDetailView, NotificationListView } = await import("./index");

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

const ROW = {
  notification_event_id: "notif_abc123def456",
  event_type: "ANOMALY",
  severity: "CRITICAL" as const,
  channel: "feishu",
  delivery_status: "SUCCESS" as const,
  created_at: "2026-12-14T10:00:00+00:00",
  latency_ms: 120,
  retry_count: 0,
};

describe("NotificationListView", () => {
  beforeEach(() => {
    listSpy.mockReset();
  });

  it("按后端真实字段渲染，且事件 ID 链接指向存在的详情路由", () => {
    listSpy.mockReturnValue(ready({ items: [ROW], total: 1, limit: 50, offset: 0 }));

    render(wrapper(<NotificationListView />));

    expect(screen.getByRole("heading", { name: "通知投递" })).toBeInTheDocument();
    expect(screen.getByText("ANOMALY")).toBeInTheDocument();
    expect(screen.getByText("SUCCESS")).toBeInTheDocument();
    expect(screen.getByText("feishu")).toBeInTheDocument();

    const link = screen.getByRole("link", { name: /notif_ab/ });
    expect(link).toHaveAttribute("href", "/notifications/notif_abc123def456");

    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
  });

  it("空列表显示 EMPTY 态", () => {
    listSpy.mockReturnValue(ready({ items: [], total: 0, limit: 50, offset: 0 }));

    render(wrapper(<NotificationListView />));

    expect(screen.getByTestId("empty-state")).toBeInTheDocument();
    expect(screen.getByText("暂无通知记录")).toBeInTheDocument();
  });
});

describe("NotificationDetailView", () => {
  beforeEach(() => {
    detailSpy.mockReset();
  });

  it("渲染详情接口的真实形状", () => {
    detailSpy.mockReturnValue(
      ready({
        ...ROW,
        rendered_type: "interactive",
        response_code: "200",
        response_body: { code: 0, msg: "ok" },
        is_test: false,
        is_backfill: true,
      }),
    );

    render(wrapper(<NotificationDetailView notificationId={ROW.notification_event_id} />));

    expect(screen.getByRole("heading", { name: "通知详情" })).toBeInTheDocument();
    expect(screen.getByText("notif_abc123def456")).toBeInTheDocument();
    expect(screen.getByText("interactive")).toBeInTheDocument();
    expect(screen.getByText("200")).toBeInTheDocument();
    expect(screen.getByText(/\"msg\": \"ok\"/)).toBeInTheDocument();
    expect(screen.getByText("是")).toBeInTheDocument();

    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
  });

  it("可空字段缺失时不崩溃，显示 —", () => {
    detailSpy.mockReturnValue(
      ready({
        ...ROW,
        latency_ms: null,
        response_code: null,
        response_body: null,
        rendered_type: "text",
        is_test: true,
        is_backfill: false,
      }),
    );

    expect(() =>
      render(wrapper(<NotificationDetailView notificationId={ROW.notification_event_id} />)),
    ).not.toThrow();
    expect(screen.getAllByText("—").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("NaN")).not.toBeInTheDocument();
    expect(screen.queryByText("undefined")).not.toBeInTheDocument();
  });
});
