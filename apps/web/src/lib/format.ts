/**
 * 数值格式化（PRD 第 35.4 / 35.5 / 35.7 节）。
 *
 * 硬约束：缺失值、`undefined`、`null`、`NaN`、`Infinity` 一律渲染为 `—`，
 * **禁止**渲染成 0 或 `NaN`（PRD 35.5：不得把缺失渲染成 0）。
 *
 * 之所以集中在此：`EvaluationSummary` 等接口字段可能因为后端未落地而为
 * `null`，甚至因为契约漂移而为 `undefined`；直接调用 `.toFixed()` 会在
 * 渲染期抛 `TypeError` 并整页崩溃（2026-12-04 `/performance` 事故）。
 * 同理 `.toLocaleString()` 在 `/agents/[name]` 也会整页崩溃（同日事故：
 * 详情接口把统计放在 `statistics` 下，前端却按平铺字段读取）。
 */

/** 缺失值占位符。 */
export const MISSING_TEXT = "—";

/** 是否为可用于格式化的有限数值。 */
export function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/**
 * 定点小数。接受 `null` / `undefined`。
 *
 * @example formatNumber(0.12345, 3) === "0.123"
 * @example formatNumber(undefined) === "—"
 */
export function formatNumber(value: number | null | undefined, decimals = 2): string {
  return isFiniteNumber(value) ? value.toFixed(decimals) : MISSING_TEXT;
}

/**
 * 整数计数（带千分位）。接受 `null` / `undefined`。
 *
 * 用于「总运行数」这类计数字段，旧代码直接调用 `value.toLocaleString()`
 * 会在字段缺失时抛 `TypeError`。
 *
 * @example formatInt(12345) === "12,345"
 * @example formatInt(null) === "—"
 */
export function formatInt(value: number | null | undefined, options?: { suffix?: string }): string {
  if (!isFiniteNumber(value)) {
    return MISSING_TEXT;
  }
  return `${Math.round(value).toLocaleString("zh-CN")}${options?.suffix ?? ""}`;
}

/**
 * 比率（0–1）→ 百分比字符串。
 *
 * 用于后端返回**比率**口径的字段（如 `0.65` 表示 65%）。
 */
export function formatRatio(value: number | null | undefined, decimals = 1): string {
  return isFiniteNumber(value) ? `${(value * 100).toFixed(decimals)}%` : MISSING_TEXT;
}

/**
 * 已是百分数（0–100）→ 百分比字符串。
 *
 * 用于后端已换算为百分数的字段（如 `accuracy_avg = 65.0`）。
 * **不要**再乘 100，否则会出现 6500% 这类错误。
 */
export function formatPercent(value: number | null | undefined, decimals = 1): string {
  return isFiniteNumber(value) ? `${value.toFixed(decimals)}%` : MISSING_TEXT;
}
