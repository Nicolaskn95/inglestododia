"use client";

import { useCallback, useMemo, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { AlertCircle, ArrowRight, Brain, Lock, User } from "lucide-react";
import { clearAllSessionBootstrapCache } from "@/features/daily-session/session-storage";
import {
  ApiClientError,
  createApiClient,
  type ApiClientPort,
} from "@/shared/api/client";
import { cn } from "@/shared/lib/cn";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  TactileButton,
} from "@/shared/ui";
import { useOptionalAuth } from "./AuthContext";
import { saveStoredAuthToken } from "./token-storage";

export interface LoginViewProps {
  readonly apiClient?: ApiClientPort;
}

export function LoginView({ apiClient }: LoginViewProps) {
  const router = useRouter();
  const auth = useOptionalAuth();
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);

  const [username, setUsername] = useState<string>("");
  const [password, setPassword] = useState<string>("");
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSubmit = useCallback(
    async (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      if (isSubmitting) {
        return;
      }

      const trimmedUsername = username.trim();
      if (trimmedUsername.length === 0 || password.length === 0) {
        setErrorMessage("Informe seu usuário e senha para entrar.");
        return;
      }

      setIsSubmitting(true);
      setErrorMessage(null);

      try {
        const loggedUser = auth
          ? await auth.login(trimmedUsername, password)
          : await (async () => {
              const tokenResponse = await client.login({
                username: trimmedUsername,
                password,
              });
              clearAllSessionBootstrapCache();
              saveStoredAuthToken(tokenResponse.access_token);
              return tokenResponse.user;
            })();

        router.replace(loggedUser.onboarding_completed ? "/" : "/onboarding");
      } catch (error: unknown) {
        if (error instanceof ApiClientError) {
          if (error.kind === "unauthorized") {
            setErrorMessage(
              "Usuário ou senha inválidos. Confira suas credenciais e tente novamente.",
            );
          } else {
            setErrorMessage(error.message);
          }
        } else if (error instanceof Error) {
          setErrorMessage(error.message);
        } else {
          setErrorMessage("Não foi possível autenticar no momento. Tente novamente.");
        }
      } finally {
        setIsSubmitting(false);
      }
    },
    [auth, client, isSubmitting, password, router, username],
  );

  return (
    <div
      data-testid="login-view"
      className="flex min-h-screen flex-col items-center justify-center bg-surface-canvas px-4 py-10"
    >
      <div className="w-full max-w-md space-y-6">
        <div className="flex flex-col items-center text-center">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl border-b-4 border-brand-emerald-dark bg-brand-emerald text-white shadow-sm">
            <Brain className="h-8 w-8" aria-hidden="true" />
          </div>
          <Badge variant="cobalt" className="mt-4">
            Acesso Privado · FSRS + RAG i+1
          </Badge>
          <h1 className="mt-2 font-display text-2xl font-extrabold tracking-tight text-ink-primary">
            English Cognitive System
          </h1>
          <p className="mt-1 text-sm font-medium text-ink-secondary">
            Entre para retomar seu treino diário de aquisição procedimental.
          </p>
        </div>

        <Card>
          <CardHeader className="border-b border-slate-100 pb-4">
            <CardTitle className="text-lg">Entrar na conta</CardTitle>
            <CardDescription>
              Use as credenciais fornecidas para acessar seu perfil cognitivo.
            </CardDescription>
          </CardHeader>

          <CardContent className="pt-5">
            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              <div className="space-y-1.5">
                <label
                  htmlFor="login-username"
                  className="block text-xs font-extrabold uppercase tracking-wide text-ink-secondary"
                >
                  Usuário
                </label>
                <div className="relative">
                  <User
                    className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
                    aria-hidden="true"
                  />
                  <input
                    id="login-username"
                    data-testid="login-username-input"
                    type="text"
                    autoComplete="username"
                    autoCapitalize="none"
                    autoCorrect="off"
                    spellCheck={false}
                    disabled={isSubmitting}
                    value={username}
                    onChange={(event) => {
                      setUsername(event.target.value);
                      setErrorMessage(null);
                    }}
                    placeholder="seu.usuario"
                    className={cn(
                      "w-full rounded-xl border-2 border-slate-200 bg-white py-2.5 pl-10 pr-3.5 text-sm font-medium text-ink-primary placeholder:text-slate-400",
                      "focus:border-brand-cobalt focus:outline-none focus:ring-4 focus:ring-brand-cobalt/15",
                      "disabled:cursor-not-allowed disabled:bg-slate-50",
                    )}
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="login-password"
                  className="block text-xs font-extrabold uppercase tracking-wide text-ink-secondary"
                >
                  Senha
                </label>
                <div className="relative">
                  <Lock
                    className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted"
                    aria-hidden="true"
                  />
                  <input
                    id="login-password"
                    data-testid="login-password-input"
                    type="password"
                    autoComplete="current-password"
                    disabled={isSubmitting}
                    value={password}
                    onChange={(event) => {
                      setPassword(event.target.value);
                      setErrorMessage(null);
                    }}
                    placeholder="••••••••"
                    className={cn(
                      "w-full rounded-xl border-2 border-slate-200 bg-white py-2.5 pl-10 pr-3.5 text-sm font-medium text-ink-primary placeholder:text-slate-400",
                      "focus:border-brand-cobalt focus:outline-none focus:ring-4 focus:ring-brand-cobalt/15",
                      "disabled:cursor-not-allowed disabled:bg-slate-50",
                    )}
                  />
                </div>
              </div>

              {errorMessage && (
                <div
                  role="alert"
                  data-testid="login-error-banner"
                  className="flex items-start gap-2.5 rounded-xl border-2 border-brand-coral/50 bg-brand-coral-soft px-3.5 py-2.5 text-xs font-bold text-[#B91C1C] animate-pop-in"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{errorMessage}</span>
                </div>
              )}

              <TactileButton
                type="submit"
                variant="primary"
                size="lg"
                fullWidth
                data-testid="login-submit-button"
                isLoading={isSubmitting}
                rightIcon={<ArrowRight className="h-4 w-4" aria-hidden="true" />}
              >
                {isSubmitting ? "Entrando..." : "Entrar"}
              </TactileButton>
            </form>
          </CardContent>
        </Card>

        <p className="text-center text-xs font-semibold text-ink-muted">
          Ambiente fechado para alunos autorizados. Sem cadastro público aberto.
        </p>
      </div>
    </div>
  );
}
