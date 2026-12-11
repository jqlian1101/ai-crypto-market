"use client";

import { useParams } from "next/navigation";

import { ExperimentDetailView } from "@/components/experiments";

/** 实验详情：样本、延迟、token/成本与逐快照配对明细（只读）。 */
export default function ExperimentDetailPage() {
  const params = useParams<{ id: string }>();

  return <ExperimentDetailView experimentId={params.id} />;
}
