import { IntentDetailView } from "@/components/intents/intent-detail-view";

export default async function IntentDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <IntentDetailView id={id} />;
}