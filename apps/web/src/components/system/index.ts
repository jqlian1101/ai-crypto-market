/**
 * 系统域组件（PRD 第 35.6 节）。
 */

export { SystemHealthPanel } from "./SystemHealthPanel";
export { useJobRuns, useJobRun, useNotifications, useNotification } from "./useSystemData";
export type {
  JobRun,
  JobRunListResponse,
  Notification,
  NotificationDetail,
  NotificationListResponse,
  NotificationDeliveryStatus,
  NotificationSeverity,
} from "./useSystemData";
export { JobRunListView } from "./JobRunListView";
export { NotificationListView } from "./NotificationListView";
export { NotificationDetailView } from "./NotificationDetailView";
export { SystemOverviewView } from "./SystemOverviewView";
export { NotificationPrefsView } from "./NotificationPrefsView";
