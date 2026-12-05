# CLAUDE.md — English Cognitive System

## 1. Visão Geral do Projeto
Sistema pessoal de aquisição de segunda língua (inglês — conversação e escrita) fundamentado em **Neurociência Cognitiva** e **Aquisição de Segunda Língua (SLA)**. O sistema combina prática ativa diária, análise multimodal via **Gemini API**, memória semântica de lacunas via **RAG** e agendamento de revisão por curva de esquecimento real via algoritmo **FSRS**.

## 2. Stack Tecnológica & Arquitetura
- **Gerenciamento de Monorepo:** `pnpm` workspaces + `Turborepo`
- **Frontend (`apps/web`):** Next.js (App Router), TypeScript (strict mode), Tailwind CSS, shadcn/ui.
- **Microsserviço de IA (`services/cognitive-engine`):** Python 3.12+, FastAPI, Pydantic v2, `pymongo` (`AsyncMongoClient` nativo), `google-genai >= 3.2.0` (Interactions API v1: `gemini-3.5-flash-lite` com `thinking_level: minimal`, `gemini-embedding-001` 768d e `gemini-3.8-flash-lite-tts`), `fsrs` (algoritmo Free Spaced Repetition Scheduler).
- **Banco de Dados & Vetores:** MongoDB Atlas Local (`mongodb/mongodb-atlas-local:latest`) com `$vectorSearch` nativo (768 dimensões, `cosine`) para busca semântica de unidades atômicas e persistência documental unificada de estado FSRS.
- **Infraestrutura Local:** Docker e Docker Compose.

## 3. Princípios Arquiteturais Obrigatórios
1. **Vertical Slice Architecture (Package by Component):** Organize tanto o `apps/web` quanto o `services/cognitive-engine` por domínio/caso de uso (ex.: `features/active_recall`, `features/production_session`, `features/corrective_feedback`, `features/memory_rag`), nunca por camadas técnicas horizontais (`controllers/`, `services/`, `repositories/`).
2. **Injeção de Dependência Explícita:** Utilize `Depends` no FastAPI e interfaces/factories no TypeScript para desacoplar o cliente da Gemini API, o repositório vetorial e o motor FSRS, facilitando testes unitários determinísticos.
3. **Contratos Tipados de Ponta a Ponta:** Toda comunicação com a Gemini API deve usar **Structured Outputs** (`response_format` com JSON Schema derivado de Pydantic) garantindo JSON válido e previsível.

## 4. Guardrails Pedagógicos (Regras Invioláveis de Negócio)
O código implementado deve respeitar rigorosamente estes mecanismos científicos. Eles derivam do **Modelo Conceitual de Domínio** aceito em 2026-12-05 (`.socrates/model/deliverable/`); os identificadores `(pN)` citam a proposição de origem. Se este arquivo, o PRD ou as specs divergirem do modelo, vale o modelo.

- **Pista antes da resposta, sempre (Lyster & Saito — Corrective Feedback) (p16):**
  - Quando o usuário comete um erro na fala ou na escrita, o sistema **NUNCA** entrega a forma corrigida de imediato.
  - Primeiro vêm pistas (metalinguística, pedido de esclarecimento ou elicitação), da mais implícita à mais explícita, em um número configurável de rodadas.
  - A forma corrigida (*Recast*) só aparece se a autocorreção falhar na última rodada, ou se o aprendiz **pedir explicitamente**. Nesse caso o pedido é respeitado, com aviso.
  - Isso vale **também** para o perfil TAB em dia de pouca energia: lá a pista é mais leve e com mais apoio, mas continua vindo primeiro.
- **Ciclo Obrigatório de *Noticing the Gap* (Swain & Schmidt) (p16, p17):**
  - Uma unidade marcada como `error` nunca é resolvida por visualização, clique em "entendi" ou cópia.
  - O ciclo da sessão só fecha com uma **frase nova e original** do usuário aplicando a estrutura. Isso leva o Erro apenas a **"em consolidação"**.
  - **`resolved` exige consolidação espaçada:** revisões em dias diferentes, com memória estável e pelo menos um uso espontâneo correto em produção livre.
  - Se o usuário não consegue criar a frase, o ciclo fica pendente, sem punição, e volta na próxima sessão.
- **RAG Atômico (Anti-Poluição Vetorial) (p20, p28):**
  - Nunca indexe transcrições brutas de conversas inteiras no índice `$vectorSearch` do MongoDB.
  - Indexe apenas **Unidades de Aprendizado Atômicas** (`ErrorNode`, `ActiveChunk`) e o **resumo diário** (`EpisodicSummary`, um por dia, consolidando todas as sessões do dia).
  - Só ver ou ouvir não cria nem fortalece unidade. `ActiveChunk` exige uma frase própria do usuário.
- **Calibragem `i+1` (Krashen) (p21):**
  - Toda geração de tópico de conversação ou de texto de apoio consulta o RAG.
  - A ampla maioria do conteúdo deve ser vocabulário já consolidado (*padrão sugerido:* 85%–90%), mais uma pequena fatia configurável de estruturas-alvo vencidas no FSRS (*padrão sugerido:* 10%–15%), ajustada ao nível do usuário, do iniciante absoluto ao fluente.
- **Escolha explícita prevalece, com aviso (p12):**
  - Os padrões baseados em evidência (inclusive as adaptações TAB) são **padrões, não bloqueios**.
  - Quando o usuário escolhe explicitamente algo que a evidência desaconselha para ele, o sistema respeita a escolha e mostra um aviso curto. Exemplos: ver a resposta direto, mais novidade, Ensaio sob Pressão num dia agitado.
- **Constância sem punição (p6, p11):**
  - Sair antes do tempo estimado não é abandono, e o que foi praticado conta.
  - A sequência de dias tolera uma margem configurável de ausência. Passada a margem, o destaque é o total de dias praticados, que nunca diminui.
  - A Sessão Livre não tem relógio.

## 5. Estrutura de Diretórios
```text
inglestododia/
├── CLAUDE.md
├── docker-compose.yml
├── package.json
├── pnpm-workspace.yaml
├── turbo.json
├── docs/
│   ├── PRD.md
│   ├── pedagogy-engine.md
│   ├── prompts-spec.md
│   ├── research/
│   └── adr/
├── apps/
│   └── web/
│       └── src/
│           ├── app/
│           ├── features/
│           │   ├── daily-session/
│           │   ├── speaking-studio/
│           │   ├── writing-editor/
│           │   └── telemetry/
│           └── shared/
└── services/
    └── cognitive-engine/
        ├── pyproject.toml
        ├── Dockerfile
        ├── tests/
        └── src/
            ├── core/               # Config, MongoDB Async + indexes, Clock, Gemini client, Embeddings
            └── features/
                ├── fsrs_scheduler/ # Cálculo de estabilidade, dificuldade e next_review
                ├── memory_rag/     # Ingestão atômica e busca híbrida ($vectorSearch + filtros FSRS)
                ├── feedback_loop/  # Máquina de estados de correção em 2 etapas
                └── session_orch/   # Orquestração do treino diário (20/60/20, modos, i+1 + áudio/texto)
```

## 6. Convenções de Código e Comandos
- **Python (`services/cognitive-engine`):**
  - Gerenciador de pacotes: `uv`
  - Linter/Formatter: `ruff check .` e `ruff format .`
  - Testes: `pytest` (toda regra de transição de estado do FSRS e do `feedback_loop` exige testes unitários).
  - Tipagem estrita em todas as assinaturas de função; proibido usar `Any` sem justificativa.
- **TypeScript (`apps/web`):**
  - Gerenciador de pacotes: `pnpm`
  - Linter/Typecheck: `pnpm lint` e `pnpm typecheck`
  - Componentes de UI com baixa carga cognitiva: sem excesso de menus, foco total na tarefa ativa da sessão.

## 7. Fluxo de Trabalho para o Agente (Claude)
1. Antes de escrever código para uma nova funcionalidade, leia `docs/PRD.md`, o Modelo Conceitual de Domínio em `.socrates/model/deliverable/` e as ADRs relevantes em `docs/adr/`. Trechos marcados **[v2 — modelo]** em `docs/pedagogy-engine.md` e `docs/prompts-spec.md` seguem o modelo; o status do que já está implementado e do que falta fica no topo de `docs/pedagogy-engine.md`.
2. Implemente uma fatia vertical completa por vez (Schema/Migration -> Lógica de Domínio -> Endpoint FastAPI -> Testes -> UI Next.js).
3. Nunca altere parâmetros do algoritmo FSRS ou prompts pedagógicos sem atualizar `docs/prompts-spec.md`.
