import { describe, expect, it } from "vitest";

import {
  MISSING_TEXT,
  formatInt,
  formatNumber,
  formatPercent,
  formatRatio,
  isFiniteNumber,
} from "@/lib/format";

/**
 * 2026-12-04 `/performance` 事故回归：
 * 后端 `brier_avg` 为 null（无有效样本）或字段缺失（契约漂移）时，
 * 旧代码 `data.brier_mean.toFixed(3)` 抛 `TypeError: Cannot read properties
 * of undefined (reading 'toFixed')`，导致整页崩溃。
 *
 * 这里锁定「任何非有限数值都不允许抛错，且必须渲染为 —」。
 */
describe("format 缺失值保护", () => {
  it("null / undefined / NaN / Infinity 一律渲染为 —", () => {
    expect(formatNumber(null)).toBe(MISSING_TEXT);
    expect(formatNumber(undefined)).toBe(MISSING_TEXT);
    expect(formatNumber(Number.NaN)).toBe(MISSING_TEXT);
    expect(formatNumber(Number.POSITIVE_INFINITY)).toBe(MISSING_TEXT);
    expect(formatNumber(Number.NEGATIVE_INFINITY)).toBe(MISSING_TEXT);
  });

  it("绝不把缺失渲染成 0", () => {
    expect(formatNumber(null, 3)).not.toBe("0.000");
    expect(formatPercent(null)).not.toContain("0");
    expect(formatRatio(undefined)).toBe(MISSING_TEXT);
  });

  it("正常数值按位数格式化", () => {
    expect(formatNumber(0.12345, 3)).toBe("0.123");
    expect(formatNumber(0, 3)).toBe("0.000");
    expect(formatPercent(65.4321, 1)).toBe("65.4%");
    expect(formatRatio(0.654, 1)).toBe("65.4%");
  });

  it("isFiniteNumber 只接受有限数字", () => {
    expect(isFiniteNumber(0)).toBe(true);
    expect(isFiniteNumber(null)).toBe(false);
    expect(isFiniteNumber("1")).toBe(false);
    expect(isFiniteNumber(Number.NaN)).toBe(false);
  });

  /**
   * 2026-12-04 `/agents/[name]` 事故回归：
   * 旧代码 `agent.total_runs.toLocaleString()` 在字段缺失时抛
   * `TypeError: Cannot read properties of undefined (reading 'toLocaleString')`。
   */
  it("formatInt 对缺失值不抛错、不渲染成 0", () => {
    expect(formatInt(undefined)).toBe(MISSING_TEXT);
    expect(formatInt(null)).toBe(MISSING_TEXT);
    expect(formatInt(Number.NaN)).toBe(MISSING_TEXT);
    expect(formatInt(null, { suffix: "ms" })).toBe(MISSING_TEXT);
  });

  it("formatInt 正常计数带千分位且保留 0", () => {
    expect(formatInt(12345)).toBe("12,345");
    expect(formatInt(0)).toBe("0");
    expect(formatInt(4200, { suffix: "ms" })).toBe("4,200ms");
  });
});
