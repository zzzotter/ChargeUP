import { WardrobeDetailView } from "@/components/wardrobe/wardrobe-detail-view";

export default async function WardrobeDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <WardrobeDetailView id={id} />;
}