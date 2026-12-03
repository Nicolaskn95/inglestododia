# PRD — English Cognitive System (Conversação & Escrita)

## 1. Visão do Produto & Fundamentação Científica
O **English Cognitive System** é uma aplicação web pessoal projetada para migrar o domínio do inglês do **conhecimento declarativo** (regras conscientes e tradução mental) para a **memória procedimental** (produção espontânea, fluida e precisa na fala e na escrita).

Diferente de chatbots genéricos que entregam respostas prontas e incentivam o consumo passivo, cada etapa do produto implementa mecanismos validados por pesquisas empíricas em Aquisição de Segunda Língua (SLA) e Neurociência Cognitiva:

| Pilar Científico | Base Empírica | Implementação no Produto |
| :--- | :--- | :--- |
| **Input Compreensível (`i+1`)** | Stephen Krashen | Geração de contextos e prompts com 85%–90% de vocabulário dominado e 10%–15% de estruturas-alvo recuperadas do RAG. |
| **Atenção Consciente (*Noticing*)** | Richard Schmidt | Destaque estrutural de lacunas gramaticais e colocacionais durante a revisão sem tradução automática imediata. |
| **Produção Ativa (*Output Hypothesis*)** | Merrill Swain | Sessões centradas em falar (áudio) e escrever sob restrições reais, exigindo reformulação ativa após feedback. |
| **Feedback Corretivo em 2 Etapas** | Lyster & Saito / Li | Sistema de pistas (*Prompts*) na primeira ocorrência do erro para induzir autocorreção antes de revelar a forma ideal. |
| **Recuperação Ativa & Espaçamento** | Psicologia Cognitiva / FSRS | Agendamento dinâmico de revisões baseado na probabilidade real de retenção (90%) de cada erro ou *chunk* aprendido. |

---

## 2. Fluxo Diário do Usuário (Core Loop Dinâmico: 10, 15, 20 ou 30 Minutos)

A experiência é desenhada para máxima consistência diária e baixa fricção cognitiva (identidade visual motivacional inspirada no Duolingo: foco único por micro-tarefa, barra de progresso contínua, *streak*, XP de consistência e micro-celebrações — **sem** flashcards passivos de tradução ou múltipla escolha).

Ao iniciar, o usuário escolhe a **duração da sessão** (`10`, `15`, `20` ou `30` min — fatiada automaticamente em **20% Aquecimento FSRS / 60% Produção Ativa / 20% Feedback Corretivo**) e o **modo** (ambos sobre o mesmo núcleo unificado de RAG/FSRS):
- **Preparo para Entrevista (`interview_prep`):** `hr_interview` (recruiter screening, elevator pitch, método STAR, conflitos e alinhamento cultural) ou `tech_interview` (thinking aloud, arquitetura, trade-offs e defesa de projetos).
- **Treino Diário Variado (`daily_learning`):** `curated_topics` (rotação calibrada em `i+1`) ou `free_topic` (assunto livre digitado pelo usuário).

### Bloco 1: Aquecimento de Recuperação Ativa (20% do tempo)
- O sistema consulta o **FSRS Scheduler** e busca de 2 a 5 unidades atômicas vencidas (`ErrorNode` ou `ActiveChunk`, conforme a duração escolhida).
- Em vez de flashcards passivos de tradução, o usuário recebe um microdesafio de produção (ex.: *"Complete ou reformule esta frase em voz alta usando a estrutura que você errou há 4 dias"*).
- O desempenho atualiza imediatamente a estabilidade (`stability`) e dificuldade (`difficulty`) do item no FSRS.

### Bloco 2: Produção Contextualizada — Fala ou Escrita (60% do tempo)
- O usuário pratica no modo e trilha selecionados (**Speaking Studio** ou **Writing Editor**).
- **Modo Speaking:** O entrevistador/interlocutor apresenta perguntas em texto + voz sintetizada leve (TTS), e o usuário grava respostas em áudio (turnos de 30 a 90 segundos). O áudio é enviado diretamente à Gemini API (capacidade multimodal nativa) para avaliar transcrição, precisão gramatical, fluidez, pausas de hesitação e naturalidade.
- **Modo Writing:** O usuário escreve um relato, e-mail técnico ou argumento curto (100 a 250 palavras) em um editor limpo, sem correção ortográfica automática do navegador, para expor lacunas reais de memória.

### Bloco 3: Ciclo de Feedback Corretivo & *Noticing the Gap* (20% do tempo)
1. **Detecção:** A Gemini API analisa a produção e classifica os desvios por categoria (tempo verbal, preposição, colocação lexical, ordem sintática).
2. **Etapa 1 — Prompt de Autocorreção:** O sistema aponta o trecho e fornece uma pista (ex.: *"Verifique o tempo verbal usado para uma ação concluída no passado"*), solicitando que o usuário regrave ou reescreva o trecho.
3. **Etapa 2 — Consolidação:** Se o usuário acertar, o item ganha bônus de retenção no FSRS. Se errar novamente, o sistema exibe a forma natural, explica a diferença em 1 frase objetiva e exige que o usuário crie uma **nova frase original** aplicando a estrutura para encerrar o ciclo.
4. **Fechamento & Diagnóstico do Dia:** Tela resumo com (a) estruturas migradas para memória estável hoje, (b) 1 a 3 pontos exatos de melhoria (gramática, colocação ou fluidez/hesitação) e (c) plano FSRS de revisão para amanhã.

---

## 3. Requisitos Funcionais

### RF-01: Motor de Análise Multimodal (Gemini API)
- Aceitar entradas de áudio (`.webm`/`.wav`) e texto.
- Retornar exclusivamente JSON estruturado contendo:
  - Transcrição fiel (incluindo hesitações relevantes no áudio).
  - Lista de erros detectados com `original_span`, `error_category`, `hint_prompt` (sem resposta pronta) e `target_correction` (oculto no frontend até a Etapa 2).
  - Lista de novos *chunks* ou vocabulário avançado utilizado corretamente pelo usuário.
  - Métrica estimada de fluidez/latência na fala.

### RF-02: Memória Semântica Atômica (RAG com MongoDB Atlas Local `$vectorSearch`)
- Persistir três tipos de documentos vetoriais no MongoDB Atlas Local (`mongodb/mongodb-atlas-local`, 768 dimensões `cosine`):
  1. **`ErrorNode`:** Erro recorrente, categoria gramatical, frase original, frase corrigida e status (`active`, `consolidating`, `resolved`).
  2. **`ActiveChunk`:** Expressão idiomática ou estrutura sintática + frase âncora criada pelo próprio usuário.
  3. **`EpisodicSummary`:** Resumo diário dos temas praticados, principais travamentos e evolução da sessão.
- Antes de iniciar qualquer sessão de produção, executar busca vetorial filtrada por metadados (`$vectorSearch` + filtros FSRS) sobre a base unificada (compartilhada entre `interview_prep` e `daily_learning`) para calibrar o contexto `i+1` e injetar na watchlist do avaliador os 5 erros ativos mais críticos do usuário.

### RF-03: Agendador FSRS (Repetição Espaçada)
- Cada `ErrorNode` e `ActiveChunk` possui estado FSRS completo (`due`, `stability`, `difficulty`, `elapsed_days`, `scheduled_days`, `reps`, `lapses`, `state`).
- O rating da revisão (1: *Again*, 2: *Hard*, 3: *Good*, 4: *Easy*) é inferido automaticamente pelo motor de feedback:
  - Acertou de primeira na produção espontânea -> `Good` (3) ou `Easy` (4).
  - Errou na produção, mas corrigiu na Etapa 1 (*Prompt*) -> `Hard` (2).
  - Precisou ver a resposta na Etapa 2 (*Recast*) -> `Again` (1).

### RF-04: Gerador de Cenários `i+1`
- Gerar prompts de conversação e escrita adaptados ao nível atual do usuário (B1/B2 rumo a C1), incorporando obrigatoriamente de 2 a 3 estruturas-alvo vencidas no FSRS para forçar o uso prático em contexto inédito.

### RF-05: Painel de Telemetria Cognitiva
- Exibir métricas orientadas à neuroplasticidade e automação:
  - **Taxa de Migração de Memória:** Proporção de itens em estado declarativo (`lapses` altos / baixa estabilidade) versus procedimental (`stability` maior que 21 dias).
  - **Mapa de Lacunas Recorrentes:** Categorias gramaticais/lexicais com maior incidência de erros nos últimos 30 dias.
  - **Consistência Diária (Streak & Volume Ativo):** Minutos reais de produção ativa (fala + escrita) por dia.

---

## 4. Requisitos Não Funcionais
- **Latência de Feedback:** O processamento de análise multimodal (transcrição + JSON estruturado) deve responder em menos de 4 segundos para áudios de até 60 segundos.
- **Confiabilidade de Schema:** 100% das respostas da Gemini API devem passar por validação Pydantic antes de atingir o banco de dados ou o frontend.
- **Privacidade & Portabilidade:** Todos os dados de aprendizado, embeddings e áudios temporários devem rodar em containers isolados via Docker Compose, sem dependência de serviços proprietários de terceiros além da Gemini API.

---

## 5. Roadmap de Implementação (Fatias Verticais)
- **Milestone 1 (Core Memory & Quick Setup):** Setup do monorepo, MongoDB Atlas Local (`$vectorSearch`), modelos Pydantic v2 / PyMongo Async, algoritmos FSRS, alocador 20/60/20, endpoints de sessão/RAG no FastAPI e Tela Inicial motivacional de configuração da sessão.
- **Milestone 2 (Cognitive Pipeline & Production):** Integração com Gemini API (`gemini-3.5-flash-lite` áudio/texto com baixa latência `< 4s` + `gemini-3.8-flash-lite-tts`), *Structured Outputs*, Aquecimento FSRS, Speaking Studio (Web Audio API) e Writing Editor sem spellcheck.
- **Milestone 3 (2-Step Feedback & Daily Summary):** Máquina de estados do feedback corretivo em 2 etapas, ingestão atômica anti-poluição, micro-celebrações e Tela de Diagnóstico Diário (estruturas migradas, 1–3 pontos de melhoria e plano FSRS de amanhã).
- **Milestone 4 (Telemetry):** Dashboard de evolução de estabilidade FSRS, redução de erros recorrentes e histórico de sessões/streak.