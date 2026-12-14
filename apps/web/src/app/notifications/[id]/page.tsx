"use client";

import { useParams } from "next/navigation";
import { NotificationDetailView } from "@/components/system/NotificationDetailView";

export default function NotificationDetailPage() {
  const params = useParams<{ id: string }>();
  return <NotificationDetailView notificationId={params.id} />;
}
