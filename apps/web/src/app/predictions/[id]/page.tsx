"use client";

import { useParams } from "next/navigation";
import { PredictionDetailView } from "@/components/predictions";

/** 预测详情 + 后续行情对照。 */
export default function PredictionDetailPage() {
  const params = useParams<{ id: string }>();

  return <PredictionDetailView predictionId={params.id} />;
}
