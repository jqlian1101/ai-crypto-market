import { describe, expect, it } from "vitest";

import {
  buildResearchPath,
  emptyNextStepOf,
  emptyReasonOf,
  normalizeSymbol,
  parseResearchParams,
  parseResearchPayload,
} from "@/components/research/researchPayload";

/**
 * 研究工作台的契约与校验（PRD 6.1）。
 *
 * 重点：字段漂移/缺失时不崩溃、不显示 NaN；非法入参给出明确原因；
 * 空结果按 status 给出可解释的原因。
 */
describe("normalizeSymbol", () => {
  it("大写并去掉分隔符", () => {
    expect(normalizeSymbol(" btc/usdt ")).toBe("BTCUSDT");
    expect(normalizeSymbol("eth-usdt")).toBe("ETHUSDT");
  });
});

describe("parseResearchParams", () => {
  it("接受合法输入并规范化标的", () => {
    const parsed = parseResearchParams({ symbol: "btc/usdt", lookbackDays: "30", limit: "20" });
    expect(parsed).toEqual({
      ok: true,
      params: { symbol: "BTCUSDT", lookbackDays: 30, limit: 20 },
    });
  });

  it.each([
    [{ symbol: "", lookbackDays: "30", limit: "20" }, "标的"],
    [{ symbol: "BTCUSDT", lookbackDays: "0", limit: "20" }, "回看天数"],
    [{ symbol: "BTCUSDT", lookbackDays: "366", limit: "20" }, "回看天数"],
    [{ symbol: "BTCUSDT", lookbackDays: "30", limit: "0" }, "结果数量"],
    [{ symbol: "BTCUSDT", lookbackDays: "30", limit: "101" }, "结果数量"],
    [{ symbol: "BTCUSDT", lookbackDays: "abc", limit: "20" }, "回看天数"],
  ])("拒绝非法输入 %o", (input, keyword) => {
    const parsed = parseResearchParams(input);
    expect(parsed.ok).toBe(false);
    if (!parsed.ok) {
      expect(parsed.error).toContain(keyword);
    }
  });
});

describe("buildResearchPath", () => {
  it("使用后端契约的参数名", () => {
    const path = buildResearchPath({ symbol: "BTCUSDT", lookbackDays: 7, limit: 5 });
    expect(path).toBe("/api/v1/research/similar?symbol=BTCUSDT&lookback_days=7&limit=5");
  });
});

describe("parseResearchPayload", () => {
  it("解析后端真实形状", () => {
    const payload = parseResearchPayload({
      matches: [
        {
          id: "rw_BTCUSDT_SPOT_1h_20260101T000000Z",
          symbol: "BTCUSDT",
          similarity: 0.83,
          occurred_at: "2026-01-01T00:00:00+00:00",
          regime: "TREND_UP",
          summary: "摘要",
        },
      ],
      query: { symbol: "BTCUSDT", lookback_days: 30, limit: 20 },
      status: "OK",
    });
    expect(payload.matches).toHaveLength(1);
    expect(payload.matches[0]?.similarity).toBe(0.83);
    expect(payload.status).toBe("OK");
    expect(payload.query?.lookback_days).toBe(30);
  });

  it("丢弃相似度缺失或越界的行，而不是显示 0% 或 NaN", () => {
    const payload = parseResearchPayload({
      matches: [
        { id: "a", symbol: "BTCUSDT", occurred_at: "2026-01-01T00:00:00Z" },
        { id: "b", symbol: "BTCUSDT", similarity: 7, occurred_at: "2026-01-01T00:00:00Z" },
        { id: "c", symbol: "BTCUSDT", similarity: 0.5, occurred_at: "2026-01-01T00:00:00Z" },
      ],
    });
    expect(payload.matches.map((m) => m.id)).toEqual(["c"]);
  });

  it("整体缺失（契约漂移）时不崩溃", () => {
    const payload = parseResearchPayload(undefined);
    expect(payload.matches).toEqual([]);
    expect(payload.query).toBeUndefined();
    expect(payload.status).toBe("NO_MATCHES");
  });

  it("未知 status 时按是否有结果推断", () => {
    const payload = parseResearchPayload({
      matches: [
        { id: "a", symbol: "BTCUSDT", similarity: 0.2, occurred_at: "2026-01-01T00:00:00Z" },
      ],
      status: "WHATEVER",
    });
    expect(payload.status).toBe("OK");
  });
});

describe("empty reasons", () => {
  it("数据不足时优先说明数据不足", () => {
    const payload = parseResearchPayload({
      matches: [],
      status: "INSUFFICIENT_DATA",
      reason: "已收盘 K 线不足",
    });
    expect(emptyReasonOf(payload)).toContain("不足");
    expect(emptyNextStepOf(payload)).toContain("已收盘 K 线不足");
  });

  it("无匹配时回落到通用提示", () => {
    const payload = parseResearchPayload({ matches: [], status: "NO_MATCHES" });
    expect(emptyReasonOf(payload)).toContain("没有相似行情");
    expect(emptyNextStepOf(payload)).toContain("扩大回看范围");
  });
});
