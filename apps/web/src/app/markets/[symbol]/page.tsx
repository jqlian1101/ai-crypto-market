"use client";

import { useParams } from "next/navigation";

import { MarketDetailView } from "@/components/market";

/** 单资产详情（多周期 + 结构 + 衍生品 + 流动性）。 */
export default function MarketDetailPage() {
  const params = useParams<{ symbol: string }>();

  return <MarketDetailView symbol={params.symbol} />;
}
