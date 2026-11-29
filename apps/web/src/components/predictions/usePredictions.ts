/**
 * 预测数据 Hook。
 *
 * 提供预测列表的查询和过滤功能。
 */

import { useCallback, useState } from "react";
import { usePollingQuery } from "@/api/queries";
import type { UseQueryResult } from "@tanstack/react-query";

export interface Prediction {
  prediction_id: string;
  symbol: string;
  market_type: string;
  direction: "LONG" | "SHORT" | "NEUTRAL";
  confidence: number | null;
  published_at: string;
  expiry_at: string;
  is_expired: boolean;
  evaluation_status: string;
  price_target: number | null;
  price_interval_lower: number | null;
  price_interval_upper: number | null;
  reference_price: number | null;
}

export interface PredictionListResponse {
  items: Prediction[];
  total: number;
  limit: number;
  offset: number;
}

export interface UsePredictionsOptions {
  symbol?: string;
  marketType?: string;
  limit?: number;
  offset?: number;
  pollSeconds?: number;
}

export function usePredictions(
  options: UsePredictionsOptions = {},
): UseQueryResult<PredictionListResponse> {
  const { symbol, marketType, limit = 50, offset = 0, pollSeconds = 60 } = options;

  // 构建查询参数
  const params = new URLSearchParams();
  if (symbol) {
    params.append("symbol", symbol);
  }
  if (marketType) {
    params.append("market_type", marketType);
  }
  params.append("limit", String(limit));
  params.append("offset", String(offset));

  const path = `/api/v1/predictions?${params.toString()}`;

  return usePollingQuery<PredictionListResponse>({
    queryKey: ["predictions", { symbol, marketType, limit, offset }],
    path,
    intervalMs: pollSeconds * 1000,
  });
}

export interface PredictionDetail {
  prediction: Prediction & {
    analysis_run_id: string;
    probability_up: number | null;
    probability_down: number | null;
    probability_flat: number | null;
    evaluation_skip_reason: string | null;
  };
  evaluation: {
    evaluation_id: string;
    evaluated_at: string;
    direction_actual_label: string;
    direction_predicted: string;
    direction_is_correct: boolean;
    return_pct: number | null;
    brier_score: number | null;
    brier_is_valid: boolean;
    interval_is_hit: boolean;
    interval_width_pct: number | null;
    mfe_pct: number | null;
    mae_pct: number | null;
    price_error_mae: number | null;
    price_error_mape: number | null;
    is_valid: boolean;
    skip_reason: string | null;
  } | null;
}

export interface UsePredictionDetailOptions {
  pollSeconds?: number;
}

export function usePredictionDetail(
  predictionId: string,
  options: UsePredictionDetailOptions = {},
): UseQueryResult<PredictionDetail> {
  const { pollSeconds = 60 } = options;

  return usePollingQuery<PredictionDetail>({
    queryKey: ["prediction-detail", predictionId],
    path: `/api/v1/predictions/${predictionId}`,
    intervalMs: pollSeconds * 1000,
  });
}
