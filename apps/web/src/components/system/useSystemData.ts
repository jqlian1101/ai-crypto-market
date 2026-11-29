/**
 * 任务运行和通知相关 Hook。
 */

import { usePollingQuery } from "@/api/queries";
import type { UseQueryResult } from "@tanstack/react-query";

// 任务运行
export interface JobRun {
  run_id: string;
  job_name: string;
  status: "PENDING" | "RUNNING" | "SUCCESS" | "FAILED";
  started_at: string;
  completed_at: string | null;
  duration_ms: number | null;
  error_message: string | null;
}

export interface JobRunListResponse {
  items: JobRun[];
  total: number;
  limit: number;
  offset: number;
}

export function useJobRuns(
  limit: number = 50,
  offset: number = 0,
): UseQueryResult<JobRunListResponse> {
  const params = new URLSearchParams();
  params.append("limit", String(limit));
  params.append("offset", String(offset));

  return usePollingQuery<JobRunListResponse>({
    queryKey: ["job-runs", { limit, offset }],
    path: `/api/v1/jobs/runs?${params.toString()}`,
    intervalMs: 30 * 1000,
  });
}

export function useJobRun(runId: string): UseQueryResult<JobRun> {
  return usePollingQuery<JobRun>({
    queryKey: ["job-run", runId],
    path: `/api/v1/jobs/runs/${runId}`,
    intervalMs: 30 * 1000,
  });
}

// 通知投递
export interface Notification {
  notification_event_id: string;
  event_type: string;
  channel: "EMAIL" | "SLACK" | "WEBHOOK";
  status: "PENDING" | "SENT" | "FAILED";
  sent_at: string | null;
  error_message: string | null;
  created_at: string;
}

export interface NotificationListResponse {
  items: Notification[];
  total: number;
  limit: number;
  offset: number;
}

export function useNotifications(
  limit: number = 50,
  offset: number = 0,
): UseQueryResult<NotificationListResponse> {
  const params = new URLSearchParams();
  params.append("limit", String(limit));
  params.append("offset", String(offset));

  return usePollingQuery<NotificationListResponse>({
    queryKey: ["notifications", { limit, offset }],
    path: `/api/v1/notifications/deliveries?${params.toString()}`,
    intervalMs: 30 * 1000,
  });
}

export function useNotification(notificationId: string): UseQueryResult<Notification> {
  return usePollingQuery<Notification>({
    queryKey: ["notification", notificationId],
    path: `/api/v1/notifications/deliveries/${notificationId}`,
    intervalMs: 30 * 1000,
  });
}
