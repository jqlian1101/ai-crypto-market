/**
 * 系统域组件（PRD 第 35.6 节）。
 */

export { SystemHealthPanel } from "./SystemHealthPanel";
export { JobRunList } from "./JobRunList";
export { useJobRuns, useJobRun, useNotifications, useNotification } from "./useSystemData";
export type {
  JobRun,
  JobRunListResponse,
  Notification,
  NotificationListResponse,
} from "./useSystemData";
export { JobRunListView } from "./JobRunListView";
export { NotificationListView } from "./NotificationListView";
export { SystemOverviewView } from "./SystemOverviewView";
export { NotificationPrefsView } from "./NotificationPrefsView";
