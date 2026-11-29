"use client";

import { useParams } from "next/navigation";
import { AnomalyDetailView } from "@/components/anomalies";

/** 异动详情（含各 revision 的投递记录）。 */
export default function AnomalyDetailPage() {
  const params = useParams<{ id: string }>();

  return <AnomalyDetailView anomalyId={params.id} />;
}
