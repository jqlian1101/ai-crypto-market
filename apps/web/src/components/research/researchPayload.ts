/**
 * 研究工作台的前端契约与校验（PRD 6.1 / 31）。
 *
 * 后端 `GET /api/v1/research/similar` 的 `data` 字段：
 * `matches[]`（id / symbol / similarity / occurred_at / regime / summary）
 * 与 `query`（symbol / lookback_days / limit）。这里做三件事：
 *
 * 1. 入参规范化与范围校验（与后端 `lookback_days` 1–365、`limit` 1–100 对齐）；
 * 2. 对响应做**防御式解析**：字段缺失/漂移时不崩溃，也不伪造数值；
 * 3. 结果为空时给出可解释的原因。
 */

export type ResearchEmptyState = "EMPTY";

export interface ResearchMatch {
  id: string;
  symbol: string;
  similarity: number;
  occurred_at: string;
  regime: string;
  summary: string;
}

export interface ResearchQueryEcho {
  symbol: string;
  lookback_days: number;
  limit: number;
}

export type ResearchStatus = "OK" | "NO_MATCHES" | "INSUFFICIENT_DATA";

export interface ResearchPayload {
  matches: ResearchMatch[];
  query?: ResearchQueryEcho;
  status?: ResearchStatus;
  reason?: string | null;
  query_regime?: string | null;
  candles_considered?: number;
  windows_evaluated?: number;
}

export interface ResearchParams {
  symbol: string;
  lookbackDays: number;
  limit: number;
}

export const LOOKBACK_MIN = 1;
export const LOOKBACK_MAX = 365;
export const LIMIT_MIN = 1;
export const LIMIT_MAX = 100;

/** 币种规范化：去空白、大写、去分隔符（与后端 `normalize_symbol` 同口径）。 */
export function normalizeSymbol(value: string): string {
  return value
    .trim()
    .toUpperCase()
    .replace(/[/\-\s]/g, "");
}

/** 解析并校验表单；非法时返回原因，合法时返回规范化后的参数。 */
export function parseResearchParams(input: {
  symbol: string;
  lookbackDays: string;
  limit: string;
}): { ok: true; params: ResearchParams } | { ok: false; error: string } {
  const symbol = normalizeSymbol(input.symbol);
  if (!/^[A-Z0-9]{5,32}$/.test(symbol)) {
    return { ok: false, error: "标的需为 5–32 位字母数字交易对，如 BTCUSDT。" };
  }
  const lookbackDays = Number(input.lookbackDays);
  if (
    !Number.isInteger(lookbackDays) ||
    lookbackDays < LOOKBACK_MIN ||
    lookbackDays > LOOKBACK_MAX
  ) {
    return { ok: false, error: `回看天数需为 ${LOOKBACK_MIN}–${LOOKBACK_MAX} 的整数。` };
  }
  const limit = Number(input.limit);
  if (!Number.isInteger(limit) || limit < LIMIT_MIN || limit > LIMIT_MAX) {
    return { ok: false, error: `结果数量需为 ${LIMIT_MIN}–${LIMIT_MAX} 的整数。` };
  }
  return { ok: true, params: { symbol, lookbackDays, limit } };
}

export function buildResearchPath(params: ResearchParams): string {
  const search = new URLSearchParams({
    symbol: params.symbol,
    lookback_days: String(params.lookbackDays),
    limit: String(params.limit),
  });
  return `/api/v1/research/similar?${search.toString()}`;
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

/**
 * 防御式解析响应。
 *
 * - 相似度缺失或越界时**丢弃该行**，而不是显示 0% 或 NaN；
 * - `matches` 缺失时视为空列表；
 * - 未知 `status` 时按是否有结果推断。
 */
export function parseResearchPayload(raw: unknown): ResearchPayload {
  const record = (raw ?? {}) as Record<string, unknown>;
  const rawMatches = Array.isArray(record.matches) ? record.matches : [];
  const matches: ResearchMatch[] = [];
  for (const item of rawMatches) {
    const row = (item ?? {}) as Record<string, unknown>;
    const id = asString(row.id);
    const symbol = asString(row.symbol);
    const similarity = asNumber(row.similarity);
    const occurredAt = asString(row.occurred_at);
    if (
      id === null ||
      symbol === null ||
      occurredAt === null ||
      similarity === null ||
      similarity < 0 ||
      similarity > 1
    ) {
      continue;
    }
    matches.push({
      id,
      symbol,
      similarity,
      occurred_at: occurredAt,
      regime: asString(row.regime) ?? "UNKNOWN",
      summary: asString(row.summary) ?? "—",
    });
  }

  const rawQuery = (record.query ?? {}) as Record<string, unknown>;
  const querySymbol = asString(rawQuery.symbol);
  const lookback = asNumber(rawQuery.lookback_days);
  const limit = asNumber(rawQuery.limit);

  const status = record.status;
  const parsedStatus: ResearchStatus | undefined =
    status === "OK" || status === "NO_MATCHES" || status === "INSUFFICIENT_DATA"
      ? status
      : matches.length > 0
        ? "OK"
        : "NO_MATCHES";

  return {
    matches,
    query:
      querySymbol !== null && lookback !== null && limit !== null
        ? { symbol: querySymbol, lookback_days: lookback, limit }
        : undefined,
    status: parsedStatus,
    reason: asString(record.reason),
    query_regime: asString(record.query_regime),
    candles_considered: asNumber(record.candles_considered) ?? undefined,
    windows_evaluated: asNumber(record.windows_evaluated) ?? undefined,
  };
}

/** 空结果的统一状态（六态中的 EMPTY）。 */
export function emptyStateOf(): ResearchEmptyState {
  return "EMPTY";
}

export function emptyReasonOf(payload: ResearchPayload): string {
  if (payload.status === "INSUFFICIENT_DATA") {
    return "历史已收盘 K 线不足，无法构造可比窗口。";
  }
  return "当前条件没有相似行情";
}

export function emptyNextStepOf(payload: ResearchPayload): string {
  if (payload.status === "INSUFFICIENT_DATA") {
    return payload.reason ?? "扩大回看范围或更换周期后重试。";
  }
  return payload.reason ?? "扩大回看范围或更换标的后重新检索。";
}
