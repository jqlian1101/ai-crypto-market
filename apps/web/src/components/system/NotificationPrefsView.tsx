/**
 * 推送偏好页（PRD 22.5.7）。
 *
 * - 读取：`GET /api/v1/notifications/preferences`
 * - 写入：`PUT /api/v1/notifications/preferences`（部分更新）
 * - 渠道自检：`POST /api/v1/notifications/test?channel=feishu`
 */

"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { apiPost, apiPut, ApiRequestError } from "@/api/client";
import { usePollingQuery } from "@/api/queries";
import { AppShell } from "@/components/common/AppShell";
import { ResourcePage } from "@/components/common/ResourcePage";

export type DeliveryMode = "broadcast" | "first_success" | "severity_routing";

export interface NotificationPreferences {
  daily_quota: number;
  quiet_hours: string;
  critical_bypass_quiet: boolean;
  channel_enabled: Record<string, boolean>;
  delivery_mode: DeliveryMode;
  rules: Record<string, unknown>;
  updated_at: string | null;
}

export interface NotificationPreferencesUpdate {
  daily_quota?: number;
  quiet_hours?: string;
  critical_bypass_quiet?: boolean;
  channel_enabled?: Record<string, boolean>;
  delivery_mode?: DeliveryMode;
}

interface TestOutcome {
  status: string;
  notification_event_id: string | null;
  error: string | null;
}

const DELIVERY_MODE_LABELS: Record<DeliveryMode, string> = {
  broadcast: "广播（所有渠道都发）",
  first_success: "首个成功即停",
  severity_routing: "按严重程度路由",
};

const QUIET_HOURS_RE = /^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$/;

export function NotificationPrefsView() {
  const query = usePollingQuery<NotificationPreferences>({
    queryKey: ["notification-preferences"],
    path: "/api/v1/notifications/preferences",
    intervalMs: 60_000,
  });

  return (
    <AppShell>
      <div className="space-y-6">
        <section>
          <h1 className="text-xl font-semibold tracking-tight">推送偏好</h1>
          <p className="mt-1 text-sm text-slate-500">
            渠道开关、限流与免打扰配置。修改后立即对后续推送生效。
          </p>
        </section>

        <ResourcePage
          query={query}
          emptyReason="尚未读取到推送偏好"
          className="rounded border border-slate-200 bg-white p-4"
        >
          {(prefs) => <PrefsForm key={prefs.updated_at ?? "default"} initial={prefs} />}
        </ResourcePage>
      </div>
    </AppShell>
  );
}

function PrefsForm({ initial }: { initial: NotificationPreferences }) {
  const queryClient = useQueryClient();
  const [dailyQuota, setDailyQuota] = useState(String(initial.daily_quota));
  const [quietHours, setQuietHours] = useState(initial.quiet_hours);
  const [bypass, setBypass] = useState(initial.critical_bypass_quiet);
  const [feishu, setFeishu] = useState(Boolean(initial.channel_enabled.feishu));
  const [mode, setMode] = useState<DeliveryMode>(initial.delivery_mode);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    setDailyQuota(String(initial.daily_quota));
  }, [initial.daily_quota]);

  const save = useMutation({
    mutationFn: async (body: NotificationPreferencesUpdate) => {
      const result = await apiPut<NotificationPreferences>("/api/v1/notifications/preferences", body);
      return result.data;
    },
    onSuccess: (data) => {
      queryClient.setQueryData(["notification-preferences"], data);
    },
  });

  const test = useMutation({
    mutationFn: async () => {
      const result = await apiPost<TestOutcome>("/api/v1/notifications/test?channel=feishu");
      return result.data;
    },
  });

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const quota = Number(dailyQuota);
    if (!Number.isInteger(quota) || quota < 0 || quota > 10_000) {
      setFormError("每日配额须为 0–10000 的整数。");
      return;
    }
    if (!QUIET_HOURS_RE.test(quietHours)) {
      setFormError("免打扰时段格式应为 HH:MM-HH:MM，例如 00:00-07:00。");
      return;
    }

    save.mutate({
      daily_quota: quota,
      quiet_hours: quietHours,
      critical_bypass_quiet: bypass,
      channel_enabled: { ...initial.channel_enabled, feishu },
      delivery_mode: mode,
    });
  }

  const saveError = save.error instanceof ApiRequestError ? save.error : null;

  return (
    <div className="space-y-6">
      <form
        onSubmit={onSubmit}
        className="space-y-5 rounded border border-slate-200 bg-white p-4"
        aria-label="推送偏好表单"
      >
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">渠道</legend>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={feishu}
              onChange={(e) => setFeishu(e.target.checked)}
            />
            飞书（feishu）
          </label>
        </fieldset>

        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">投递模式</legend>
          <select
            aria-label="投递模式"
            className="rounded border border-slate-300 px-2 py-1 text-sm"
            value={mode}
            onChange={(e) => setMode(e.target.value as DeliveryMode)}
          >
            {(Object.keys(DELIVERY_MODE_LABELS) as DeliveryMode[]).map((key) => (
              <option key={key} value={key}>
                {DELIVERY_MODE_LABELS[key]}
              </option>
            ))}
          </select>
        </fieldset>

        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">限流与免打扰</legend>
          <label className="block text-sm">
            每日推送配额
            <input
              type="number"
              min={0}
              max={10000}
              className="ml-2 w-28 rounded border border-slate-300 px-2 py-1 font-mono text-sm"
              value={dailyQuota}
              onChange={(e) => setDailyQuota(e.target.value)}
            />
          </label>
          <label className="block text-sm">
            免打扰时段
            <input
              type="text"
              placeholder="00:00-07:00"
              className="ml-2 w-40 rounded border border-slate-300 px-2 py-1 font-mono text-sm"
              value={quietHours}
              onChange={(e) => setQuietHours(e.target.value)}
            />
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={bypass}
              onChange={(e) => setBypass(e.target.checked)}
            />
            CRITICAL 事件无视免打扰
          </label>
        </fieldset>

        {formError ? (
          <p role="alert" className="text-sm text-red-700">
            {formError}
          </p>
        ) : null}
        {saveError ? (
          <p role="alert" className="text-sm text-red-700">
            保存失败：{saveError.message}（{saveError.code} · {saveError.requestId || "request_id: —"}）
          </p>
        ) : null}
        {save.isSuccess ? <p className="text-sm text-emerald-700">已保存。</p> : null}

        <div className="flex items-center gap-3">
          <button
            type="submit"
            disabled={save.isPending}
            className="rounded bg-slate-800 px-3 py-1.5 text-sm text-white hover:bg-slate-700 disabled:opacity-50"
          >
            {save.isPending ? "保存中…" : "保存"}
          </button>
          {initial.updated_at ? (
            <span className="text-xs text-slate-500">
              上次更新：{new Date(initial.updated_at).toLocaleString("zh-CN")}
            </span>
          ) : null}
        </div>
      </form>

      <section className="rounded border border-slate-200 bg-white p-4 space-y-3">
        <h2 className="text-sm font-semibold">渠道自检</h2>
        <p className="text-xs text-slate-500">
          向飞书发送一条测试消息，验证 Webhook 与签名配置是否可用。
        </p>
        <button
          type="button"
          onClick={() => test.mutate()}
          disabled={test.isPending}
          className="rounded border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-50"
        >
          {test.isPending ? "发送中…" : "发送测试消息"}
        </button>
        {test.data ? (
          <p className="text-sm" data-testid="test-outcome">
            结果：<span className="font-mono">{test.data.status}</span>
            {test.data.error ? `（${test.data.error}）` : null}
          </p>
        ) : null}
        {test.error instanceof ApiRequestError ? (
          <p role="alert" className="text-sm text-red-700">
            自检失败：{test.error.message}（{test.error.code}）
          </p>
        ) : null}
      </section>
    </div>
  );
}
