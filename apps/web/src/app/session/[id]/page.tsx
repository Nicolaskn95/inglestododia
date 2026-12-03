import { SessionShell } from "@/features/daily-session/SessionShell";

export interface SessionPageProps {
  readonly params: Promise<{ readonly id: string }>;
}

export default async function SessionPage({ params }: SessionPageProps) {
  const { id } = await params;
  return <SessionShell sessionId={id} />;
}
