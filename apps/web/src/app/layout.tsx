import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AuthProvider } from "@/features/auth/AuthContext";
import { RouteGuard } from "@/features/auth/RouteGuard";
import "./globals.css";

export const metadata: Metadata = {
  title: "English Cognitive System · Treino Ativo FSRS + i+1",
  description:
    "Sistema pessoal de aquisição procedimental de inglês (conversação e escrita) fundamentado em Neurociência Cognitiva, RAG i+1, Feedback em 2 Etapas e FSRS.",
};

export interface RootLayoutProps {
  readonly children: ReactNode;
}

export default function RootLayout({ children }: RootLayoutProps) {
  return (
    <html lang="pt-BR">
      <body className="min-h-screen bg-surface-canvas font-sans text-ink-primary antialiased">
        <AuthProvider>
          <RouteGuard>{children}</RouteGuard>
        </AuthProvider>
      </body>
    </html>
  );
}
