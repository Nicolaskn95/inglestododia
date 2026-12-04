"use client";

import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Brain } from "lucide-react";
import { Card } from "@/shared/ui";
import { useAuth } from "./AuthContext";

export interface RouteGuardProps {
  readonly children: ReactNode;
}

function normalizePathname(pathname: string | null): string {
  if (!pathname || pathname === "/") {
    return "/";
  }
  return pathname.endsWith("/") ? pathname.slice(0, -1) : pathname;
}

function AuthStatusFallback({
  testId,
  message,
}: {
  readonly testId: string;
  readonly message: string;
}) {
  return (
    <div
      data-testid={testId}
      className="flex min-h-screen items-center justify-center bg-surface-canvas px-4"
    >
      <Card className="w-full max-w-sm p-6 text-center">
        <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl border-b-4 border-brand-emerald-dark bg-brand-emerald text-white">
          <Brain className="h-6 w-6" aria-hidden="true" />
        </div>
        <div className="mx-auto mb-3 h-7 w-7 animate-spin rounded-full border-4 border-brand-cobalt/25 border-t-brand-cobalt" />
        <p className="font-display text-sm font-extrabold text-ink-primary">
          {message}
        </p>
      </Card>
    </div>
  );
}

export function RouteGuard({ children }: RouteGuardProps) {
  const { status, user } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  const currentPath = normalizePathname(pathname);

  let redirectTarget: string | null = null;
  if (status === "unauthenticated") {
    if (currentPath !== "/login") {
      redirectTarget = "/login";
    }
  } else if (status === "authenticated") {
    if (!user) {
      if (currentPath !== "/login") {
        redirectTarget = "/login";
      }
    } else if (!user.onboarding_completed) {
      if (currentPath !== "/onboarding") {
        redirectTarget = "/onboarding";
      }
    } else if (currentPath === "/login" || currentPath === "/onboarding") {
      redirectTarget = "/";
    }
  }

  useEffect(() => {
    if (status === "loading" || !redirectTarget) {
      return;
    }
    router.replace(redirectTarget);
  }, [redirectTarget, router, status]);

  if (status === "loading") {
    return (
      <AuthStatusFallback
        testId="auth-loading-screen"
        message="Verificando sua sessão cognitiva..."
      />
    );
  }

  if (redirectTarget !== null) {
    return (
      <AuthStatusFallback
        testId="auth-redirect-screen"
        message="Direcionando para sua etapa atual..."
      />
    );
  }

  return <>{children}</>;
}
