"use client";

import { useParams } from "next/navigation";
import { AgentDetailView } from "@/components/agents";

/** Agent 详情。 */
export default function AgentDetailPage() {
  const params = useParams<{ name: string }>();

  return <AgentDetailView agentName={params.name} />;
}
