# Especificação Técnica Determinística — Motor Pedagógico (`services/cognitive-engine`)

Este documento define os contratos de engenharia, máquinas de estados, fórmulas determinísticas, pipelines híbridos (**MongoDB Atlas Local** + `$vectorSearch`), regras de ingestão e critérios de aceitação (`pytest`) para o microsserviço `services/cognitive-engine`.

**Escopo de Slices Verticais (`services/cognitive-engine/src/features/`):**
- `feedback_loop/` — Seção 1 (FSM do `ErrorNode`, trava de backend e taxonomia de prompts)
- `fsrs_scheduler/` — Seção 2 (Mapeamento automático `py-fsrs` e migração `declarative` → `procedural`)
- `memory_rag/` — Seções 3 e 4 (Busca híbrida `i+1`, anotação de *Noticing* e ingestão atômica)
- `session_orch/` — Orquestração dos Blocos 1–3 e aplicação de contratos entre slices

> **Alinhamento com o Modelo Conceitual de Domínio (2026-12-05).** As regras de negócio vêm de `.socrates/model/deliverable/` e de `docs/PRD.md`. Os identificadores `(pN)` citam a proposição do modelo correspondente. Trechos marcados **[v2 — modelo]** mudam o contrato para seguir o modelo e foram, em grande parte, implementados (veja o status abaixo). Quando v1 e v2 divergirem, vale a v2. Os valores numéricos são *padrões sugeridos* configuráveis; o modelo só exige que o parâmetro exista e seja ajustável.
>
> **Status de implementação (2026-12-05, branches `feat/v2-domain-model` e `feat/v2-remaining`).** Todas as regras **[v2 — modelo]** estão no código: pistas graduais (`prompted` + `hint_round`, `max_hint_rounds`), revelação a pedido (`/explicit-reveal`), fim do *Recast* gentil, ciclo pendente retomado, reabertura de `target_reached`, fim do piso/abandono, `EpisodicSummary` diário, ocorrências pendentes, `ActiveChunk` só com frase própria, `session_type` (`free`/`pressure_rehearsal`), 5 min para todos, estado do dia uma vez por dia, trava TAB sobrescrevível, `streak_grace_days` para todos e `total_practice_days`, pistas em português simples para `pre_A1`/A1/A2 e TAB, incentivo gradual à fala (§7.2), perfil do aprendiz em `/api/v1/profile` (motivações, objetivo pessoal com histórico e verificações que sempre perguntam, proposta de nível só com confirmação e ajuste manual — §7.3), todas as escolhas explícitas de §7.4 (`more_new_units`, `multiple_choice_only` e `disable_adaptations` como preferências permanentes com lembrete leve), nível `pre_A1` e retorno mais leve após ausência longa. **Simplificações conscientes:** a inatividade do objetivo usa qualquer prática (não só a "relacionada" ao objetivo); a fração de fala conta turnos de produção pela modalidade da sessão; as pistas são geradas rodada a rodada, não como `hint_ladder[]` de uma vez; os pesos e limiares do sinal de nível são padrões iniciais configuráveis em código, a calibrar com uso real.
>
> **Vocabulário (modelo → contrato):**
>
> | Modelo | Contrato técnico |
> | :--- | :--- |
> | Erro | `ErrorNode` |
> | Ocorrência | `occurrence_count` / `context_examples` |
> | Categoria | `error_category` |
> | Expressão | `ActiveChunk` |
> | Resumo do Dia | `EpisodicSummary` |
> | Fase "Em consolidação" | `reformulation_verified` |
> | Fase "Superado" | `resolved` |
> | Fase "Fora da revisão" | `target_reached == True` |
> | Sessão Livre | `session_type = "free"` |
> | Ensaio sob Pressão | `session_type = "pressure_rehearsal"` |
> | Aviso de escolha explícita | `explicit_choice_warning` |

---

## 1. Máquina de Estados do Feedback Corretivo (Lyster & Saito + Swain)

### 1.1 Estados Canônicos de um `ErrorNode`

Enumeração fechada `FeedbackState(StrEnum)` persistida em `learning_units.feedback_state` (apenas para `unit_type = 'error_node'`):

| Estado | `attempt_count` | `target_correction` no Payload API | Macro-Status (`lifecycle_status`) | Significado Operacional |
| :--- | :---: | :---: | :---: | :--- |
| `detected` | `0` | **Bloqueado** | `active` | Desvio detectado e validado na produção (Bloco 2) ou falha no aquecimento (Bloco 1); aguardando despacho do prompt. |
| `prompted_attempt_1` | `1` | **Bloqueado** | `active` | Pista (*Prompt*) enviada ao frontend; aguardando 1ª tentativa de autocorreção do usuário. |
| `recast_shown` | `>= 2` | **Liberado** | `active` | 1ª tentativa falhou; `target_correction` + explicação contrastiva de 1 frase exibidas; aguardando frase original inédita. |
| `reformulation_verified` | `>= 1` | **Liberado** (se `recast_shown`) ou **N/A** (se autocorrigido na etapa 1) | `consolidating` | Produção corrigida e validada no ciclo da sessão; rating FSRS registrado; aguardando consolidação espaçada. |
| `resolved` | `>= 1` | Histórico | `resolved` | Unidade migrada para memória `procedural` (Seção 2.3) após verificação espaçada sem lapsos. |

```mermaid
stateDiagram-v2
    [*] --> detected : Erro validado (attempt_count = 0)
    detected --> prompted_attempt_1 : emit_stage1_prompt() (attempt_count = 1)
    prompted_attempt_1 --> prompted_attempt_1 : Tentativa vazia ou igual a original_span (HTTP 422)
    prompted_attempt_1 --> reformulation_verified : attempt_1 valida (self_repaired=True, FSRS Hard)
    prompted_attempt_1 --> recast_shown : attempt_1 falha (attempt_count = 2, revela target_correction)
    recast_shown --> recast_shown : Copia literal ou falha estrutural (attempt_count += 1)
    recast_shown --> reformulation_verified : Nova frase original valida (novelty >= 0.40, FSRS Again)
    reformulation_verified --> resolved : FSRS procedural_gate == True (stability >= 21d, lapses == 0)
    reformulation_verified --> detected : Recidiva em sessao futura (attempt_count = 0)
    resolved --> detected : Lapso em producao futura (demotion para declarative)
```

**[v2 — modelo] Ajustes ao ciclo (p16, p17, p18):**
- **Pistas graduais.** O estado `prompted_attempt_1` passa a `prompted` e ganha o campo `hint_round` (`1..max_hint_rounds`).
  - `max_hint_rounds` é configurável (*padrão sugerido:* `2`).
  - Cada rodada usa um `hint_type` mais explícito que a anterior: `clarification_request` → `elicitation` → `metalinguistic_clue`.
  - A transição para `recast_shown` só acontece quando a tentativa da última rodada falha.
- **Ciclo pendente sem punição.** Se a sessão termina com o Erro em `prompted` ou `recast_shown` (sem frase original), o estado é **preservado**: não reinicia, não aplica rating e não registra atrito. O ciclo é retomado na próxima sessão, antes de qualquer novidade.
- **Resposta por escolha explícita.** Novo evento `explicit_reveal_request`, que leva de `prompted` para `recast_shown` em qualquer perfil. A resposta é `Stage2RecastResponse` + `explicit_choice_warning`. O rating segue `Again`, como em qualquer `recast_shown`. É a **única** via de `target_correction` antes da última rodada de pista.
- **Saída da revisão também reabre.** Uma recidiva em unidade com `target_reached == True` também volta a `detected` e reentra na fila.

### 1.2 Tabela de Transições Permitidas e Invariantes de Guarda

Qualquer transição ausente da tabela abaixo **DEVE** lançar `InvalidStateTransitionError` (`HTTP 422 Unprocessable Entity`):

| Origem | Destino | Evento / Endpoint | Pré-Condições (Guards) | Efeitos Colaterais Obrigatórios |
| :--- | :--- | :--- | :--- | :--- |
| `detected` | `prompted_attempt_1` | `dispatch_prompt()` (automático ao encerrar análise) | `attempt_count == 0`, `hint_type in AllowedHintType`, `not leaks_target(hint_prompt, target_correction)` | `attempt_count = 1`; `noticed = True` (destaque estrutural ativo no Bloco 3); persiste `last_hint_type`, `last_hint_prompt`; emite `Stage1PromptResponse`. |
| `prompted_attempt_1` | `reformulation_verified` | `POST /api/v1/feedback/{id}/attempt` | `attempt_count == 1`; `edit_distance(submission, original_span) > 0`; avaliador retorna `target_structure_fixed == True` e `meaning_coherent == True`. | `self_repaired = True`; dispara avaliação FSRS (`Rating.Hard = 2`, Seção 2); encerra ciclo da sessão. |
| `prompted_attempt_1` | `recast_shown` | `POST /api/v1/feedback/{id}/attempt` | `attempt_count == 1`; `edit_distance(submission, original_span) > 0`; `len(tokens) >= 2`; avaliador retorna `target_structure_fixed == False`. | `attempt_count = 2`; `recast_shown = True`; libera `target_correction` e `contrastive_explanation` (1 frase, `<= 25` palavras); emite `Stage2RecastResponse`. |
| `recast_shown` | `reformulation_verified` | `POST /api/v1/feedback/{id}/attempt` | `attempt_count >= 2`; avaliador retorna `target_structure_applied == True` AND `meaning_coherent == True`; **Anti-Cópia:** `lexical_novelty_ratio(submission, target_correction) >= 0.40` AND `jaccard_token_overlap(submission, target_correction) < 0.70`. | Persiste `submission` como `user_anchor_sentence` (se ausente); dispara avaliação FSRS (`Rating.Again = 1` — **nunca** promovido para `Hard`); encerra ciclo da sessão. |
| `reformulation_verified` | `resolved` | `on_fsrs_review_recorded()` (evento pós-sessão futura) | `evaluate_memory_stage(unit) == "procedural"` (Seção 2.3) em sessão posterior (`delta_t_days >= 1.0`). | `memory_stage = "procedural"`; `feedback_state = "resolved"`. |
| `reformulation_verified` / `resolved` | `detected` | `reopen_on_recurrence()` | Mesmo `ErrorNode` detectado novamente via deduplicação vetorial (`cosine_sim >= 0.92`, mesma `error_category`) em nova sessão. | `attempt_count = 0`; `recast_shown = False`; `occurrence_count += 1`; se estava `resolved`, rebaixa `memory_stage = "declarative"`. |

**Transições Explicitamente Proibidas (Hard Blocks):**
- `recast_shown` → `resolved` (proibido encerrar por visualização passiva ou clique "Entendi"; requer `reformulation_verified` via frase original inédita).
- `detected` → `recast_shown` ou `detected` → `resolved` (proibido pular `prompted_attempt_1`).
- `prompted_attempt_1` → `resolved` na mesma sessão (exige consolidação espaçada no FSRS).
- Submissão vazia, somente pontuação ou idêntica a `original_span` (`normalized_edit_distance == 0`) em `prompted_attempt_1`: retorna `HTTP 422` (`code="UNCHANGED_OR_EMPTY_ATTEMPT"`), **sem** incrementar `attempt_count` e **sem** transitar para `recast_shown`.

**Fórmula Determinística do Anti-Cópia (`recast_shown` → `reformulation_verified`):**
Seja $T_{\text{sub}}$ o conjunto de tokens normalizados (lowercase, sem pontuação, removendo stopwords funcionais exceto o núcleo da estrutura-alvo) da frase submetida pelo usuário e $T_{\text{rec}}$ o conjunto de tokens normalizados de `target_correction`:
- `lexical_novelty_ratio` $= \frac{|T_{\text{sub}} \setminus T_{\text{rec}}|}{\max(|T_{\text{sub}}|, 1)} \ge 0.40$
- `jaccard_token_overlap` $= \frac{|T_{\text{sub}} \cap T_{\text{rec}}|}{\max(|T_{\text{sub}} \cup T_{\text{rec}}|, 1)} < 0.70$
- `token_count(submission) >= 5` (evita fragmentos isolados sem contexto sintático).

### 1.3 Trava de Backend (`target_correction` Proibido Enquanto `attempt_count == 1`)

A retenção de `target_correction` é imposta em **4 camadas independentes** dentro de `services/cognitive-engine/src/features/feedback_loop/`:

1. **Separação Estrutural de Contratos Pydantic v2 (DTOs Discriminados):**
   O modelo de domínio/ORM (`ErrorNodeEntity`) armazena `target_correction: str` (retornado em chamada única da Gemini API para cumprir latência `< 4s`), mas **nunca** é serializado diretamente por rotas FastAPI. O roteador devolve uma união discriminada (`FeedbackTurnResponse`):

```python
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class FeedbackState(StrEnum):
    DETECTED = "detected"
    PROMPTED_ATTEMPT_1 = "prompted_attempt_1"
    RECAST_SHOWN = "recast_shown"
    REFORMULATION_VERIFIED = "reformulation_verified"
    RESOLVED = "resolved"


class AllowedHintType(StrEnum):
    METALINGUISTIC_CLUE = "metalinguistic_clue"
    CLARIFICATION_REQUEST = "clarification_request"
    ELICITATION = "elicitation"


class Stage1PromptResponse(BaseModel):
    """Unico DTO permitido quando attempt_count == 1 (ou state == prompted_attempt_1)."""
    model_config = ConfigDict(extra="forbid")

    stage: Literal["stage_1_prompt"] = "stage_1_prompt"
    error_node_id: UUID
    feedback_state: Literal[FeedbackState.PROMPTED_ATTEMPT_1] = FeedbackState.PROMPTED_ATTEMPT_1
    attempt_count: Literal[1] = 1
    original_span: str
    error_category: str
    hint_type: AllowedHintType
    hint_prompt: str
    # target_correction e contrastive_explanation NAO existem neste schema.


class Stage2RecastResponse(BaseModel):
    """DTO permitido exclusivamente quando attempt_count >= 2 e state == recast_shown."""
    model_config = ConfigDict(extra="forbid")

    stage: Literal["stage_2_recast"] = "stage_2_recast"
    error_node_id: UUID
    feedback_state: Literal[FeedbackState.RECAST_SHOWN] = FeedbackState.RECAST_SHOWN
    attempt_count: int = Field(ge=2)
    original_span: str
    error_category: str
    target_correction: str
    contrastive_explanation: str = Field(max_length=220)
    requires_original_sentence: Literal[True] = True


class ReformulationVerifiedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: Literal["verified"] = "verified"
    error_node_id: UUID
    feedback_state: Literal[FeedbackState.REFORMULATION_VERIFIED] = FeedbackState.REFORMULATION_VERIFIED
    attempt_count: int = Field(ge=1)
    self_repaired: bool
    fsrs_rating_applied: Literal[1, 2]


FeedbackTurnResponse = Annotated[
    Stage1PromptResponse | Stage2RecastResponse | ReformulationVerifiedResponse,
    Field(discriminator="stage"),
]
```

2. **Autoridade de Estado no Banco com Operação Atômica (`find_one_and_update`):**
   `attempt_count` é lido e atualizado exclusivamente no servidor na coleção `learning_units` usando `find_one_and_update` atômico com filtro de pré-condição (`{"_id": error_node_id, "user_id": user_id, "feedback_state": expected_state, "attempt_count": expected_attempt_count}`), bloqueando condições de corrida (*double-submit*) sem expor `target_correction`. Qualquer campo `attempt_count` ou `reveal=true` enviado pelo cliente é ignorado/rejeitado (`extra="forbid"`).

   **[v2 — modelo] Revelação a pedido (p12, p16).**
   - **Endpoint:** existe um único endpoint de revelação, `POST /api/v1/feedback/{id}/explicit-reveal`.
   - **Corpo da requisição:** `{"acknowledged_warning": true}`.
   - **Quem chama:** só é chamado por ação explícita do aprendiz, depois de ele ver o aviso.
   - **Rastro:** a chamada fica registrada em `explicit_choices` (`kind="reveal_answer"`).
   - **Proteção das outras camadas:** a regra continua valendo — `target_correction` não aparece em nenhuma outra resposta enquanto o ciclo estiver em `prompted`.
3. **Filtro Determinístico Anti-Vazamento no `hint_prompt` (`HintLeakGuard`):**
   Antes de retornar `Stage1PromptResponse`, o backend executa `assert_hint_does_not_leak(hint_prompt, original_span, target_correction)`:
   - Extrai o *diff* corretivo $\Delta_{\text{target}} = \text{tokens}(\text{target\_correction}) \setminus \text{tokens}(\text{original\_span})$ (normalizado em lowercase, lematizado/sem pontuação) e a substring completa `target_correction`.
   - Rejeita `hint_prompt` se:
     - `normalize(target_correction)` ocorre como substring de `normalize(hint_prompt)`, **OU**
     - Todos os tokens de $\Delta_{\text{target}}$ (quando $|\Delta_{\text{target}}| \ge 1$) aparecem em sequência contígua em `normalize(hint_prompt)` (exceto se o token for exclusivamente um termo metalinguístico presente em `METALINGUISTIC_ALLOWLIST`, ex.: `"past"`, `"tense"`, `"preposition"`, `"article"`, `"plural"`).
   - Em caso de vazamento detectado pela saída da Gemini API: o backend **descarta** o `hint_prompt` do modelo e substitui deterministicamente pelo template estático indexado por `(error_category, AllowedHintType.METALINGUISTIC_CLUE)` (zero latência adicional e 0% de risco de vazamento), registrando métrica `hint_leak_intercepted_total`.
4. **Asserção Final no Serializer (`FeedbackResponseGuard`):**
   Middleware/factory `build_feedback_response(entity)` verifica invariante:
   `assert not (entity.attempt_count <= 1 and "target_correction" in payload)` — violações levantam `SecurityInvariantError` (`HTTP 500`, resposta abortada).

### 1.4 Taxonomia Permitida de `hint_prompt`

Na Etapa 1 (`attempt_count == 1`), `hint_type` é restrito exclusivamente aos 3 valores de `AllowedHintType`. Movimentos `recast`, `explicit_correction` e `direct_translation` são **proibidos** na Etapa 1.

| `hint_type` | Critério Determinístico de Seleção | Regra Estrutural do Prompt | Exemplos Reais (Input do Usuário → `hint_prompt` Permitido \| `target_correction` Oculto) |
| :--- | :--- | :--- | :--- |
| **`metalinguistic_clue`** | Erros morfossintáticos locais e recorrentes (`verb_tense`, `subject_verb_agreement`, `article_determiner`, `conditional_modality`, `syntax_order`, `morphological_inflection`) ou `occurrence_count >= 2`. | Nomeia a categoria gramatical ou restrição funcional violada; proibido conter a forma flexionada correta. | **Erro:** *"I work with Kubernetes since 2023."*<br>**`hint_prompt`:** *"Check the verb tense: this action started in 2023 and still continues now. Which tense connects a past starting point to the present?"*<br>**Oculto:** `"have worked with Kubernetes since 2023"`<br><br>**Erro:** *"If I would know the root cause, I would fix it."*<br>**`hint_prompt`:** *"Look at the verb inside the 'if'-clause of a hypothetical present conditional—English avoids placing a modal auxiliary in that clause."*<br>**Oculto:** `"If I knew the root cause"` |
| **`clarification_request`** | Modo `speaking` (1ª ocorrência) ou erros que geram ambiguidade temporal/semântica mascarada por advérbio/contexto (`verb_tense` com marcador temporal, `preposition` ambígua, `pronunciation_intelligibility`). | Sinaliza incompreensão comunicativa ou pede desambiguação de sentido sem rotular a regra formal, forçando recodificação sintática. | **Erro:** *"Yesterday I deploy the microservice to production."*<br>**`hint_prompt`:** *"Wait—did that deployment happen yesterday as a finished event, or is it a routine you do every day? Could you rephrase that part so the timeline is clear?"*<br>**Oculto:** `"Yesterday I deployed the microservice"`<br><br>**Erro:** *"I am responsible of the database migration."*<br>**`hint_prompt`:** *"I'm not quite following how you're connecting 'responsible' to 'the database migration'—could you say that phrase again more naturally?"*<br>**Oculto:** `"responsible for the database migration"` |
| **`elicitation`** | Lacunas lexicais, colocações e verbos irregulares/frasais (`lexical_collocation`, `preposition` fixa em chunk, `morphological_inflection` irregular). | Repete a moldura da frase do usuário com lacuna (`___`) exatamente no trecho errado ou pergunta aberta pedindo reformulação do trecho. | **Erro:** *"We decided to make a meeting with the infra team."*<br>**`hint_prompt`:** *"In a work context, we don't usually pair that verb with 'meeting'. How would you complete: 'We decided to ___ a meeting with the infra team'?"*<br>**Oculto:** `"schedule a meeting"` / `"hold a meeting"`<br><br>**Erro:** *"Last week the API breaked during peak traffic."*<br>**`hint_prompt`:** *"Try completing this sentence again for a finished past event: 'Last week the API ___ during peak traffic.'"*<br>**Oculto:** `"broke"` |

**Templates Determinísticos de Fallback (quando `HintLeakGuard` intercepta vazamento da Gemini API):**
- `verb_tense`: `"Check the verb tense in the highlighted span—does it match the exact time frame of the event?"`
- `preposition`: `"Check the preposition linking these two words; try a more natural pairing in English."`
- `lexical_collocation`: `"One word in the highlighted expression does not pair naturally in English—try rephrasing that combination."`
- `syntax_order`: `"Check the word order in the highlighted clause and rearrange it into standard English structure."`
- `subject_verb_agreement`: `"Check whether the verb form agrees in number and person with its subject."`
- `article_determiner`: `"Check the article or determiner before the noun in the highlighted span."`
- `conditional_modality`: `"Check the auxiliary or verb form required by this conditional/modal structure."`
- `morphological_inflection`: `"Check the word ending or irregular form used in the highlighted span."`
- `pronunciation_intelligibility`: `"One key word in that phrase wasn't clear enough to distinguish the meaning—could you say that sentence again?"`

---

## 2. Matriz de Mapeamento FSRS (Rating Automático)

### 2.1 Configuração Canônica do `py-fsrs` (`features/fsrs_scheduler/`)

- **Biblioteca:** `fsrs` (`py-fsrs`), encapsulada atrás da interface injetável `FSRSSchedulerPort`.
- **Parâmetros base:**
  - `desired_retention = 0.90`
  - `maximum_interval = 365` (dias)
  - `target_reached_stability_days = 360.0` (quando `stability >= 360.0`, seta `target_reached = True` e remove a unidade da fila diária de revisões).
  - `daily_cost_budget_sec = 600` (custo esperado por item: `3s` se `retrievability >= 0.90`, `9s` se `retrievability < 0.90`; revisões vencidas têm prioridade absoluta sobre novos cards; Bloco 1 exibe no máximo `5` unidades por sessão).
- **Campos FSRS persistidos por `ErrorNode` e `ActiveChunk` (`learning_units`):**
  `due_at`, `stability`, `difficulty`, `elapsed_days`, `scheduled_days`, `reps`, `lapses`, `fsrs_state` (`0=New`, `1=Learning`, `2=Review`, `3=Relearning`), `last_review_at`, `target_reached`.
- **Inicialização de Dificuldade ($D_0$ — Cold Start & Saliência):**
  - Se houver $\ge 3$ vizinhos em `learning_units` do usuário com `cosine_similarity >= 0.75` e `reps >= 2`: `D_0 = clamp(avg_neighbor_difficulty, 1.0, 10.0)`.
  - Penalidade determinística por baixa saliência perceptual: se `salience_level in {'bound', 'contracted', 'homophonous'}`, `D_0 = min(10.0, D_0 + 1.0)`.
- **Regra de Idempotência Intradia (Evento Canônico Único por Dia):**
  - Antes de chamar `scheduler.review_card()`, consultar `review_logs` para `(user_id, unit_id)` na mesma data civil local do usuário (`DATE(reviewed_at AT TIME ZONE user_tz) == today_local`).
  - Se já existir registro no mesmo dia: gravar em `review_logs` com `is_canonical_daily_review = False` e **NÃO** mutar `stability`, `difficulty`, `due_at`, `reps` ou `lapses`.
  - Somente a 1ª interação produtiva do dia (`is_canonical_daily_review = True`) atualiza o estado FSRS.
- **Portão de Entrada no FSRS:**
  - Exposições passivas (`exposure_count`) **NUNCA** criam card nem alteram `stability`. Apenas unidades com `noticed == True` ou submetidas a produção ativa (`task_measure_type in {"FR", "CR"}`) entram no agendador FSRS.

### 2.2 Regra Determinística de Conversão para `Rating` (`Again=1`, `Hard=2`, `Good=3`, `Easy=4`)

**Contrato de Entrada (`PerformanceSignals`):**
```python
class TaskMeasureType(StrEnum):
    FR = "FR"  # Free Constructed-Response (Bloco 2: Speaking/Writing espontaneo)
    CR = "CR"  # Constrained Constructed-Response (Bloco 1: Active Recall guiado)

class PerformanceSignals(BaseModel):
    model_config = ConfigDict(frozen=True)

    task_measure_type: TaskMeasureType
    modality: Literal["speaking", "writing"]
    produced_correctly_first_try: bool
    attempt_count: int = Field(ge=1)
    recast_shown: bool
    self_repaired_on_prompt: bool
    hint_used: bool
    used_in_novel_context: bool      # cosine_sim(context_emb, prev_anchors) < 0.80
    response_latency_ms: int = Field(ge=0)
    hesitation_ratio: float = Field(ge=0.0, le=1.0)  # speaking: pausas >= 800ms / duracao do trecho
    edit_backtrack_count: int = Field(ge=0)          # writing: ciclos de apagar/reescrever no span
```

**Tabela de Decisão (avaliada estritamente de cima para baixo — primeira regra verdadeira vence):**

| Prioridade | `py-fsrs` `Rating` | Valor Int | Condição Booleana Determinística | Interpretação Operacional |
| :---: | :--- | :---: | :--- | :--- |
| **1** | **`Rating.Again`** | `1` | `recast_shown == True` **OR** (`produced_correctly_first_try == False` **AND** `self_repaired_on_prompt == False`) | Falhou na 1ª tentativa e precisou ver o *Recast* na Etapa 2 (mesmo após concluir `reformulation_verified`), ou não produziu reparo válido. |
| **2** | **`Rating.Hard`** | `2` | (`produced_correctly_first_try == False` **AND** `self_repaired_on_prompt == True` **AND** `attempt_count == 1` **AND** `recast_shown == False`) **OR** (`produced_correctly_first_try == True` **AND** `hint_used == True`) **OR** (`produced_correctly_first_try == True` **AND** `high_friction(signals)`) | Errou na produção inicial, mas autocorrigiu na Etapa 1 (*Prompt*); **OU** acertou de 1ª com pista ativa; **OU** acertou de 1ª sob alta fricção cognitiva (hesitação/edição excessiva). |
| **3** | **`Rating.Easy`** | `4` | `produced_correctly_first_try == True` **AND** `recast_shown == False` **AND** `hint_used == False` **AND** `task_measure_type == "FR"` **AND** `used_in_novel_context == True` **AND** `automatic_fluency(signals)` | Produção espontânea (`FR`) correta de 1ª, em contexto inédito (`cosine_sim < 0.80`), sem pista e com fluidez automática. **Bloqueio:** tarefas `CR` (Bloco 1) nunca emitem `Easy`. |
| **4** | **`Rating.Good`** | `3` | `produced_correctly_first_try == True` **AND** `recast_shown == False` **AND** `hint_used == False` (todos os demais casos de acerto limpo) | Acerto limpo de 1ª no aquecimento (`CR`) ou produção espontânea (`FR`) sem fricção alta, em contexto familiar ou fluidez intermediária. |

**Predicados Numéricos Auxiliares:**
- `high_friction(s)`:
  - Se `s.modality == "speaking"`: `s.response_latency_ms > 3500` **OR** `s.hesitation_ratio >= 0.30`
  - Se `s.modality == "writing"`: `s.edit_backtrack_count >= 3` **OR** `s.response_latency_ms > 8000`
- `automatic_fluency(s)`:
  - Se `s.modality == "speaking"`: `s.response_latency_ms <= 1200` **AND** `s.hesitation_ratio < 0.10`
  - Se `s.modality == "writing"`: `s.edit_backtrack_count == 0` **AND** `s.response_latency_ms <= 2500`

### 2.3 Critério Numérico de Migração `declarative` → `procedural`

Enumeração fechada `MemoryStage(StrEnum)`: `DECLARATIVE = "declarative"`, `PROCEDURAL = "procedural"`.

**Regra Canônica de Promoção (`evaluate_memory_stage(unit) -> MemoryStage`):**

1. **Via Padrão (Domínio Sem Lapsos):**
   Uma unidade migra de `declarative` para `procedural` se, e somente se, **TODAS** as 5 condições forem satisfeitas simultaneamente:
   - `unit.fsrs_state == 2` (`State.Review`)
   - `unit.stability >= 21.0` (dias)
   - `unit.lapses == 0`
   - `unit.reps >= 3`
   - `unit.spontaneous_fr_successes >= 1` (ao menos 1 acerto `Good` ou `Easy` em tarefa `FR` de produção espontânea — impede promoção exclusiva por drills `CR`).

2. **Via de Recuperação Pós-Lapso (Evita Deadlock Permanente após Lapso em `Review`):**
   Se `unit.lapses > 0`, a unidade permanece `declarative` em `stability == 21.0`, podendo migrar para `procedural` apenas quando **TODAS** as 5 condições mais rígidas forem satisfeitas:
   - `unit.fsrs_state == 2` (`State.Review`)
   - `unit.stability >= 30.0` (dias)
   - `unit.lapses_last_30d == 0` (calculado sobre `review_logs` canônicos nos últimos 30 dias)
   - `unit.consecutive_clean_reviews >= 4` (4 revisões canônicas consecutivas com `rating in {3, 4}`)
   - `unit.spontaneous_fr_successes >= 2`

3. **Regra de Rebaixamento Imediato (Demotion):**
   Qualquer evento canônico `Rating.Again (1)` em uma unidade `procedural`:
   - Rebaixa imediatamente `memory_stage = "declarative"`;
   - Zera `consecutive_clean_reviews = 0`;
   - Incrementa `lapses += 1` (via `py-fsrs` em `State.Review`);
   - Se `unit_type == "error_node"`, reabre `feedback_state = "detected"` e `attempt_count = 0`.

> **Nota sobre `lapses` na 1ª sessão de um `ErrorNode`:** No `py-fsrs`, um `Rating.Again` aplicado a um card em `State.New` ou `State.Learning` mantém `lapses == 0` (o contador `lapses` só incrementa em falhas ocorridas após atingir `State.Review`). Portanto, um `ErrorNode` criado via `recast_shown` na Sessão 1 pode se qualificar normalmente pela Via Padrão (`stability >= 21.0` e `lapses == 0`) nas revisões espaçadas subsequentes.

---

## 3. Algoritmo de Calibragem `i+1` no RAG (Krashen + Schmidt)

### 3.1 Orçamento de Slots da Sessão (`i+1` vs. Watchlist Diagnóstica)

O contexto de cada sessão de produção (Bloco 2) é montado com **20 unidades atômicas** (`TOTAL_CONTEXT_SLOTS = 20`) recuperadas de `learning_units`, obedecendo a proporção estrita `85%–90%` consolidado (`i`) vs. `10%–15%` alvo (`+1`):

| Modo Operacional | Condição de Disparo (`affective_friction`) | Slots Consolidados (`i`) | Slots Alvo `ErrorNode` (`+1`, `R < 0.90`) | Proporção Exata |
| :--- | :--- | :---: | :---: | :---: |
| **Padrão (`normal`)** | `friction_events_7d == 0` AND `last_session_error_rate <= 0.20` | **17** | **3** | **85% / 15%** |
| **Filtro Afetivo Elevado (`downshift`)** | `friction_events_7d >= 1` (rejeição explícita de convite ou de tarefa) OR `last_session_error_rate > 0.20` (> 1 erro a cada 5 palavras) | **18** | **2** | **90% / 10%** |

**[v2 — modelo] Sair cedo não conta (p11, p21).** Encerrar uma sessão antes do tempo estimado **não** é evento de atrito e **não** dispara `downshift`. Só rejeições explícitas contam.

**[v2 — modelo] Alvos ligados ao objetivo (p21).** O ranqueamento dos alvos `+1` considera também a relevância para o `personal_goal` ativo do aprendiz, quando existir. Sem objetivo, vale só o nível e o tema.

**Separação de Contextos na Gemini API:**
- **Prompt de Geração de Cenário (Bloco 2):** Recebe estritamente o conjunto `i+1` (17+3 ou 18+2) + até `2` `EpisodicSummary` recentes (`is_archived = FALSE`) apenas para continuidade temática e não-repetição de cenário.
- **Prompt do Avaliador Multimodal (Bloco 3):** Recebe separadamente a **Watchlist Diagnóstica** com até `5` `ErrorNode`s ativos de menor `retrievability < 0.90` (`PRD.md` RF-02), sem injetá-los no texto gerado para o usuário (evita ultrapassar o teto de `15%` no input).
- **Fallback de Cold Start (`consolidated_count < 17`):** Completa os slots restantes do pool `i` usando o perfil lexical base `user.cefr_band`, mantendo o limite superior absoluto de `target_slots <= 3` (`<= 15%`). **[v2 — modelo]** Isso vale para qualquer nível, do iniciante absoluto (`pre_A1`) ao fluente (`C2`) (p7). Para iniciantes, o perfil base é o vocabulário de sobrevivência do nível.

### 3.2 Pipeline Híbrido Determinístico (MongoDB Atlas Local + `$vectorSearch`)

**Índices Obrigatórios (`services/cognitive-engine/src/core/indexes.py`):**
```python
# Indice Atlas Vector Search (dimensao 768 — embeddings gemini-embedding-001)
LEARNING_UNITS_VECTOR_INDEX = {
    "name": "learning_units_vector_idx",
    "type": "vectorSearch",
    "definition": {
        "fields": [
            {"type": "vector", "path": "embedding", "numDimensions": 768, "similarity": "cosine"},
            {"type": "filter", "path": "user_id"},
            {"type": "filter", "path": "unit_type"},
            {"type": "filter", "path": "noticed"},
            {"type": "filter", "path": "feedback_state"},
            {"type": "filter", "path": "memory_stage"},
            {"type": "filter", "path": "target_reached"},
            {"type": "filter", "path": "error_category"},
        ]
    },
}

# Indice composto B-Tree para pre-filtragem FSRS e estado de feedback
LEARNING_UNITS_BTREE_INDEX = [
    ("user_id", 1),
    ("unit_type", 1),
    ("feedback_state", 1),
    ("fsrs.target_reached", 1),
    ("fsrs.due_at", 1),
]
```

> **Invariante Matemática do Score Cosseno no `$vectorSearch`:** O `$vectorSearch` com `similarity: "cosine"` retorna `vectorSearchScore` normalizado em `[0, 1]` conforme $\text{score} = \frac{1 + \cos(u, v)}{2}$. Os pipelines abaixo convertem explicitamente `topic_similarity = 2.0 * vectorSearchScore - 1.0` para preservar paridade exata com $\cos(u, v) \in [-1, 1]$.

**Pipelines Paralelos de Montagem do Contexto `i+1` (executados via `asyncio.gather`):**
Os parâmetros `fsrs_factor` (padrão `19.0 / 81.0`) e `fsrs_decay` (padrão `-0.5`) são injetados diretamente pelo `FSRSSchedulerPort` ativo para garantir paridade numérica exata com `py-fsrs`.

```python
# Pipeline A — Pool Alvo (+1): target_limit = 3 (normal: 15%) ou 2 (downshift: 10%)
target_pipeline = [
    {
        "$vectorSearch": {
            "index": "learning_units_vector_idx",
            "path": "embedding",
            "queryVector": topic_embedding,
            "numCandidates": 150,
            "limit": 60,
            "filter": {
                "user_id": str(user_id),
                "unit_type": "error_node",
                "noticed": True,
                "target_reached": False,
                "feedback_state": {"$ne": "resolved"},
            },
        }
    },
    {
        "$addFields": {
            "topic_similarity": {"$subtract": [{"$multiply": [{"$meta": "vectorSearchScore"}, 2.0]}, 1.0]},
            "retrievability": {
                "$cond": [
                    {"$eq": ["$fsrs.last_review_at", None]},
                    0.0,
                    {
                        "$pow": [
                            {
                                "$add": [
                                    1.0,
                                    {
                                        "$multiply": [
                                            fsrs_factor,
                                            {
                                                "$divide": [
                                                    {
                                                        "$max": [
                                                            0.0,
                                                            {
                                                                "$divide": [
                                                                    {"$subtract": [now_utc, "$fsrs.last_review_at"]},
                                                                    86400000.0,
                                                                ]
                                                            },
                                                        ]
                                                    },
                                                    {"$max": ["$fsrs.stability", 0.01]},
                                                ]
                                            },
                                        ]
                                    },
                                ]
                            },
                            fsrs_decay,
                        ]
                    },
                ]
            },
        }
    },
    {"$match": {"retrievability": {"$lt": 0.90}}},
    {
        "$addFields": {
            "hybrid_score": {
                "$add": [
                    {"$multiply": [0.60, {"$subtract": [1.0, "$retrievability"]}]},
                    {"$multiply": [0.30, {"$max": ["$topic_similarity", 0.0]}]},
                    {"$multiply": [0.10, {"$divide": ["$fsrs.difficulty", 10.0]}]},
                ]
            }
        }
    },
    {"$sort": {"hybrid_score": -1, "_id": 1}},
    {"$group": {"_id": "$error_category", "docs": {"$push": "$$ROOT"}}},
    {"$unwind": {"path": "$docs", "includeArrayIndex": "category_rank_zero"}},
    {
        "$replaceRoot": {
            "newRoot": {
                "$mergeObjects": [
                    "$docs",
                    {"category_rank": {"$add": ["$category_rank_zero", 1]}},
                ]
            }
        }
    },
    {"$sort": {"category_rank": 1, "hybrid_score": -1, "_id": 1}},
    {"$limit": target_limit},
    {"$addFields": {"pool_role": "target_i_plus_1", "rank_score": "$hybrid_score"}},
]

# Pipeline B — Pool Consolidado (i): consolidated_limit = 17 (normal: 85%) ou 18 (downshift: 90%)
consolidated_pipeline = [
    {
        "$vectorSearch": {
            "index": "learning_units_vector_idx",
            "path": "embedding",
            "queryVector": topic_embedding,
            "numCandidates": 150,
            "limit": 80,
            "filter": {"user_id": str(user_id), "noticed": True},
        }
    },
    {
        "$addFields": {
            "topic_similarity": {"$subtract": [{"$multiply": [{"$meta": "vectorSearchScore"}, 2.0]}, 1.0]},
            "retrievability": {  # mesma expressao power-law de Pipeline A
                "$cond": [
                    {"$eq": ["$fsrs.last_review_at", None]},
                    0.0,
                    {
                        "$pow": [
                            {
                                "$add": [
                                    1.0,
                                    {
                                        "$multiply": [
                                            fsrs_factor,
                                            {
                                                "$divide": [
                                                    {
                                                        "$max": [
                                                            0.0,
                                                            {
                                                                "$divide": [
                                                                    {"$subtract": [now_utc, "$fsrs.last_review_at"]},
                                                                    86400000.0,
                                                                ]
                                                            },
                                                        ]
                                                    },
                                                    {"$max": ["$fsrs.stability", 0.01]},
                                                ]
                                            },
                                        ]
                                    },
                                ]
                            },
                            fsrs_decay,
                        ]
                    },
                ]
            },
        }
    },
    {
        "$match": {
            "retrievability": {"$gte": 0.90},
            "_id": {"$nin": target_ids},
            "$or": [
                {"unit_type": "active_chunk"},
                {"unit_type": "error_node", "memory_stage": "procedural"},
            ],
        }
    },
    {"$sort": {"topic_similarity": -1, "fsrs.stability": -1, "_id": 1}},
    {"$limit": consolidated_limit},
    {"$addFields": {"pool_role": "consolidated_i", "rank_score": "$topic_similarity"}},
]
```

**Regras de Determinismo do Pipeline:**
- Desempate final sempre por `_id ASC`.
- `category_rank ASC` garante diversidade máxima de categorias gramaticais no pool `+1` (seleciona 3 categorias distintas sempre que disponíveis; preenche com `category_rank = 2` apenas se o usuário tiver menos de 3 categorias ativas).
- Unidades com `noticed = False` são pré-filtradas dentro do `$vectorSearch` em ambos os pools.
- Ambos os modos (`interview_prep` e `daily_learning`) consultam a **mesma coleção `learning_units`** sem particionamento por `origin_mode`.

### 3.3 Regra de *Noticing* (Destaque Estrutural Sem Tradução Direta)

O backend retorna anotações estruturais sobre textos de apoio (Bloco 2) e transcrições/redações revisadas (Bloco 3) através do contrato `NoticingAnnotationBatch`:

```python
class SalienceLevel(StrEnum):
    BOUND = "bound"              # morfemas presos/atonos: -ed, -s, -ing
    CONTRACTED = "contracted"    # contracoes: who'd, hasn't, I've
    HOMOPHONOUS = "homophonous"  # homofonos funcionais: their/there, to/too
    SALIENT = "salient"          # chunks lexicais ou estruturas sintaticas

class HighlightStyle(StrEnum):
    UNDERLINE_DOTTED_BOLD = "underline_dotted_bold"  # bound / contracted / homophonous
    PILL_OUTLINE_STRUCTURAL = "pill_outline_structural"  # active_chunk / frame
    HIGHLIGHT_AMBER_GAP = "highlight_amber_gap"      # original_span de erro no Bloco 3

class NoticingSpan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    span_id: UUID
    unit_id: UUID | None = None
    start_char: int = Field(ge=0)
    end_char: int = Field(gt=0)  # Invariante via model_validator: end_char > start_char
    surface_text: str
    salience_level: SalienceLevel
    highlight_style: HighlightStyle
    structural_tag: str = Field(max_length=64)  # Ex.: "[have + past participle]", "[verb + for]"
    contrastive_l2_pair: str | None = Field(default=None, max_length=120)  # Ex.: "who'd -> who had vs. who would"
    requires_noticing_check: bool = True
    # Proibido declarar translation, l1_gloss ou portuguese_meaning (extra="forbid").

class NoticingAnnotationBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allow_direct_translation: Literal[False] = False
    max_highlighted_token_pct: Literal[15] = 15  # Teto imutavel de 15% dos tokens do bloco
    spans: list[NoticingSpan] = Field(max_length=5)
```

**Regras Invioláveis de Validação no Backend (`NoticingEngine`):**
1. **Bloqueio de Tradução Direta (Zero-L1 Gloss):**
   - O schema impõe `allow_direct_translation: Literal[False] = False` e `extra="forbid"`.
   - `structural_tag` e `contrastive_l2_pair` são validados por regex/detector determinístico contra tradução direta em português (rejeita padrões `"(em português|significa|tradução|equivale a|=)"` ou presença de diacríticos/stopwords PT-BR em campos L2-only). Em caso de violação, o span é sanitizado para manter apenas `structural_tag` gramatical neutro (ex.: `[past_simple]`).
2. **Mapeamento Determinístico de Estilo Visual:**
   - `error_gap` (Bloco 3) → `highlight_amber_gap` (sem exibir `target_correction` se `attempt_count == 1`).
   - `salience_level in {bound, contracted, homophonous}` → `underline_dotted_bold` (obrigatório quando a forma-alvo é reduzida fonologicamente).
   - `salience_level == salient` (chunk/estrutura) → `pill_outline_structural`.
3. **Orçamento de Atenção (Anti-Saturação Visual):**
   - `sum(token_count(s.surface_text) for s in spans) / max(token_count(full_text), 1) <= 0.15`
   - Máximo de **5 spans** por bloco de 150 palavras; excedentes são cortados mantendo prioridade: `error_gap` > `bound/contracted/homophonous` > `salient`.
4. **Janela Obrigatória de Confirmação de *Noticing*:**
   - Uma nova estrutura só transita `noticed: False → True` (habilitando entrada no FSRS) mediante confirmação imediata (`POST /api/v1/noticing/{span_id}/confirm`) em até `120` segundos após a apresentação do estímulo, exigindo resposta de tarefa acoplada à forma (ex.: distinguir expansão de contração `who had` vs. `who would` ou aplicar o frame na produção da sessão).
5. **[v2 — modelo] Português em pistas e instruções (p28).** A proibição de tradução vale para os **spans** (`structural_tag`, `contrastive_l2_pair`) e para a forma-alvo. Para `cefr_band in {"pre_A1", "A1", "A2"}` ou `tab_support`, as **pistas e instruções** (`hint_prompt`, `supportive_note_pt`, mensagens de interface) podem ser escritas em português simples. Elas continuam sem traduzir nem revelar a forma-alvo.

---

## 4. Regras de Ingestão Atômica (Anti-Poluição Vetorial)

Todo encerramento de sessão (áudio ou escrita) passa pelo pipeline `AtomicIngestionPipeline` (`features/memory_rag/ingestion.py`). O repositório vetorial MongoDB (`$vectorSearch`) aceita **exclusivamente** os 3 tipos atômicos: `ErrorNode`, `ActiveChunk` e `EpisodicSummary`.

### 4.1 Critérios Objetivos de Descarte (Hard Reject — Nunca Vetorizar)

| Categoria de Entrada | Regra Objetiva de Descarte | Ação do Backend |
| :--- | :--- | :--- |
| **Transcrição bruta ou redação completa** | Qualquer tentativa de chamar `vector_repo.upsert()` com payload fora de `{ErrorNode, ActiveChunk, EpisodicSummary}` ou texto `> 150` tokens. | Lança `VectorPollutionError` (bloqueio duro). Texto bruto fica apenas na coleção `session_transcripts` (sem campo `embedding` e sem índice vetorial). |
| **Erro mecânico de digitação (Writing)** | `damerau_levenshtein_distance(original_span, target_correction) == 1` com troca de tecla adjacente QWERTY ou transposição simples de 2 caracteres adjacentes (ex.: `"teh"` → `"the"`, `"becuase"` → `"because"`) sem impacto morfossintático. | Descarta da extração de `ErrorNode`; não cria card FSRS. |
| **Ruído de ASR / Baixa confiança (Speaking)** | `asr_confidence < 0.70`, segmento apenas de preenchimento vocal (`"uh"`, `"um"`, `"erm"`, `"like"`) ou ruído de fundo. | Descarta da extração de `ErrorNode`. |
| **Autocorreção imediata na fala (*Online Slip*)** | Usuário reparou a própria estrutura na mesma cláusula falada (`online_self_corrected == True`, ex.: *"Yesterday I go— I went home"*). | Descarta como `ErrorNode` (competência presente); incrementa apenas métrica `online_self_repairs` em telemetria. |
| **Preferência estilística sem erro gramatical** | Frase gramaticalmente válida e natural no nível `user.cefr_band`, onde a sugestão seria apenas reescrita estilística opcional. | Descarta como `ErrorNode`. |
| **Vocabulário básico já trivial (Chunk)** | Expressão com `token_count < 2` ou `token_count > 12`, ou `cefr_band < user.cefr_band - 1` (ex.: `"good morning"`, `"thank you"` para usuário B1/B2). | Descarta da extração de `ActiveChunk`. |
| **Input passivo não notado** | Estrutura presente no texto/áudio consumido com `noticed == False` ou sem `user_anchor_sentence` autoral. | Bloqueia persistência em `learning_units`. |
| ~~**Sessão abandonada / volume insuficiente**~~ **[v2 — modelo: removido]** | O piso mínimo de sessão deixa de existir (p11, p15). Qualquer prática conta: o que foi produzido entra no `EpisodicSummary` do dia e nas Unidades. Sair cedo não gera `affective_friction_events`. | Nenhum descarte por volume. |

### 4.2 Critérios Objetivos de Extração, Deduplicação e Orçamento

| Tipo Atômico | Condições Obrigatórias de Extração | Teto por Sessão | Regra de Deduplicação Vetorial (`$vectorSearch`, `cos = 2*score - 1`) | Template Canônico para Embedding (`768d`) |
| :--- | :--- | :---: | :--- | :--- |
| **`ErrorNode`** | 1. `error_category` pertence ao enum fechado de 9 categorias (`verb_tense`, `preposition`, `lexical_collocation`, `syntax_order`, `subject_verb_agreement`, `article_determiner`, `conditional_modality`, `morphological_inflection`, `pronunciation_intelligibility`).<br>2. Passou todos os filtros da Seção 4.1 (`asr_confidence >= 0.70`, não é typo/slip).<br>3. Priorização determinística: `severity == "global"` > `is_recurring == True` > `severity == "morphosyntactic"`. | **Máx. 3 novos** por sessão (excedentes vão apenas para contagem agregada em telemetria). | Busca em `learning_units` com filtro `user_id`, `unit_type = 'error_node'`, `error_category = :cat`.<br>Se `cosine_similarity >= 0.92` (`vectorSearchScore >= 0.96`): **MERGE** no documento existente (`occurrence_count += 1`, anexa exemplo em `context_examples` mantendo FIFO de 5 itens, reabre `feedback_state = 'detected'`). **NÃO insere novo documento vetorial.** | `[{error_category}] gap: {normalized_pattern} \| target: {abstract_rule} \| anchor: {target_correction}` (`<= 120` tokens) |
| **`ActiveChunk`** | 1. `2 <= token_count(canonical_text) <= 12`.<br>2. `cefr_band >= user.cefr_band` OR `noticed == True`.<br>3. Possui `user_anchor_sentence` autoral com `>= 6` palavras produzida corretamente sem *Recast*. | **Máx. 3 novos** por sessão. | Busca em `learning_units` com filtro `user_id`, `unit_type = 'active_chunk'`.<br>Se `cosine_similarity >= 0.90` (`vectorSearchScore >= 0.95`): **MERGE** (não duplica vetor; atualiza `last_used_at` e dispara revisão FSRS se canônica no dia). | `[chunk:{cefr_band}] {canonical_text} \| frame: {syntactic_frame} \| anchor: {user_anchor_sentence}` (`<= 100` tokens) |
| **`EpisodicSummary`** | 1. Sessão válida: (`modality == "speaking"` **AND** `audio_duration_sec >= 60`) **OR** (`modality == "writing"` **AND** `word_count >= 50`).<br>2. Payload estruturado sem trechos literais da transcrição (`topic_tags`, `modality`, `genre_pair`, `top_error_categories`, `fluency_metrics`, `friction_flag`). | **Exatamente 1** por sessão (`UNIQUE(user_id, session_id)`). | Upsert determinístico por `(user_id, session_id)`. Compactação automática: documentos com `created_at < NOW() - 90 days` recebem `is_archived = True` (pré-filtrados no `$vectorSearch`). | `[session:{modality}:{genre_pair}] topics: {topic_tags} \| gaps: {top_error_categories} \| friction: {friction_flag}` (`<= 150` tokens) |

**Teto Diário Global de Novos Cards FSRS (Proteção de Orçamento de 600s/dia):**
- Máximo de **6 novas unidades** (`ErrorNode` + `ActiveChunk`) inseridas no FSRS por dia civil local do usuário (`max_new_units_per_day = 6`), **reduzido para 0** caso a fila de revisões vencidas já consuma `>= 80%` (`>= 480s`) do `daily_cost_budget_sec`.

**[v2 — modelo] Ajustes de ingestão (p15, p20, p23, p27):**
- **Excedentes.** Erros acima do teto, por sessão ou por dia, **não são descartados**.
  - São persistidos como Ocorrências pendentes (`pending_ingestion = True`, sem card FSRS).
  - Entram nos dias seguintes por ordem de prioridade: `global` > `recurring` > `morphosyntactic`.
- **Escolha explícita no teto.** O aprendiz pode pedir mais novidade: `explicit_choices.kind = "more_new_units"`. O teto é ampliado para aquele dia e o pedido devolve `explicit_choice_warning`.
- **`ActiveChunk` só com frase própria.**
  - A condição 2 passa a ser: `cefr_band > user.cefr_band` **OR** a expressão ainda não está registrada para o usuário.
  - A condição 3 (`user_anchor_sentence` autoral) é **sempre obrigatória**.
  - `noticed == True` sozinho **não** cria `ActiveChunk`. Isso inclui expressões vindas do Treino com Música sem frase própria.
- **`EpisodicSummary` diário.**
  - Há **exatamente 1** por usuário por dia civil local: `UNIQUE(user_id, local_date)`, com *upsert* que funde todas as sessões do dia.
  - Sem prática no dia, não existe resumo.
  - Não há piso mínimo de volume.
  - O payload inclui `stable_today` (unidades que viraram memória estável), `improvement_points` (de 1 a 3) e `tomorrow_review_plan`.
  - O resumo nunca revela `target_correction` de Erros em `prompted`.
- **Arquivamento.** `is_archived = True` só tira o resumo da **consulta do sistema** (`$vectorSearch`). O histórico do aprendiz continua exibindo todos os resumos.

---

## 5. Critérios de Aceitação (Testes Unitários Obrigatórios em `pytest`)

O motor pedagógico só é considerado pronto para merge quando os **6 testes determinísticos** abaixo (executados offline via injeção de dependência de `clock`, `embedding_provider`, `gemini_client` e repositório em memória/Postgres de teste) passarem com `pytest -q` e 0 falhas:

### Caso 1 — `test_feedback_stage1_withholds_target_correction_and_blocks_leak`
- **Módulo:** `tests/feedback_loop/test_state_machine.py`
- **Setup:** Cria `ErrorNode` (`detected`, `attempt_count=0`, `original_span="Yesterday I go"`, `target_correction="Yesterday I went"`). Injeta stub da Gemini API que tenta vazar `"Yesterday I went"` dentro de `hint_prompt`.
- **Ações & Asserções:**
  1. Chama `dispatch_stage1_prompt(error_node_id)` → estado vira `prompted_attempt_1`, `attempt_count == 1`.
  2. Serializa resposta com `.model_dump()` → `"target_correction" not in payload` e `"contrastive_explanation" not in payload`.
  3. `payload["hint_type"] in {"metalinguistic_clue", "clarification_request", "elicitation"}`.
  4. `"went" not in payload["hint_prompt"].lower()` (confirma interceptação pelo `HintLeakGuard` e uso de template fallback).
  5. Envia tentativa idêntica a `original_span` (`"Yesterday I go"`) e tentativa vazia (`"   "`) → ambos lançam erro mapeado para `HTTP 422`, mantendo `attempt_count == 1` e `feedback_state == "prompted_attempt_1"`.

### Caso 2 — `test_error_node_cannot_resolve_from_recast_without_original_reformulation`
- **Módulo:** `tests/feedback_loop/test_state_machine.py`
- **Setup:** `ErrorNode` em `prompted_attempt_1` (`attempt_count=1`, `target_correction="I have worked here since 2023."`).
- **Ações & Asserções:**
  1. Submete tentativa 1 falha (`"I am working here since 2023."`) → transita para `recast_shown`, `attempt_count == 2`, `payload["target_correction"] == "I have worked here since 2023."`.
  2. Tenta forçar transição direta `recast_shown` → `resolved` → lança `InvalidStateTransitionError`.
  3. Submete cópia quase literal (`"I have worked here since 2023"`) → `lexical_novelty_ratio < 0.40` e `jaccard_token_overlap >= 0.70` → rejeita verificação, permanece em `recast_shown` com `attempt_count == 3`.
  4. Submete frase original válida aplicando a estrutura (`"My teammate has maintained this cluster since March."`) → transita para `reformulation_verified`, `self_repaired == False`, e registra `fsrs_rating_applied == Rating.Again (1)`.

### Caso 3 — `test_fsrs_automatic_rating_matrix_and_same_day_idempotency`
- **Módulo:** `tests/fsrs_scheduler/test_rating_mapper.py`
- **Setup:** Clock fixo (`2026-12-02T12:00:00Z`), `py-fsrs` `Scheduler(desired_retention=0.90)` real injetado.
- **Ações & Asserções (parametrizado):**
  1. `recast_shown=True` → `compute_fsrs_rating(...) == Rating.Again (1)`.
  2. `produced_correctly_first_try=False, self_repaired_on_prompt=True, attempt_count=1, recast_shown=False` → `Rating.Hard (2)`.
  3. `produced_correctly_first_try=True, modality="speaking", response_latency_ms=4200, hesitation_ratio=0.35` → `Rating.Hard (2)`.
  4. `produced_correctly_first_try=True, task_measure_type="CR", used_in_novel_context=True, response_latency_ms=800, hesitation_ratio=0.0` → `Rating.Good (3)` (confirma bloqueio de `Easy` em `CR`).
  5. `produced_correctly_first_try=True, task_measure_type="FR", modality="speaking", used_in_novel_context=True, response_latency_ms=900, hesitation_ratio=0.05` → `Rating.Easy (4)`.
  6. Aplica 2 revisões no mesmo dia civil local (`12:00Z` e `18:00Z`) para o mesmo `(user_id, unit_id)` → a 1ª grava `is_canonical_daily_review=True` e atualiza `stability`; a 2ª grava `is_canonical_daily_review=False` e mantém `stability`, `difficulty` e `reps` bit-a-bit inalterados.

### Caso 4 — `test_procedural_memory_migration_boundaries_and_lapse_demotion`
- **Módulo:** `tests/fsrs_scheduler/test_procedural_migration.py`
- **Setup:** Factory determinística de `MemoryUnitState` (`unit_type="error_node"`, `feedback_state="reformulation_verified"`).
- **Ações & Asserções:**
  1. `stability=20.99, lapses=0, reps=3, fsrs_state=2, spontaneous_fr_successes=1` → `evaluate_memory_stage == "declarative"`.
  2. `stability=21.0, lapses=1, reps=3, fsrs_state=2, spontaneous_fr_successes=1, consecutive_clean_reviews=2` → `"declarative"` (bloqueado por `lapses > 0`).
  3. `stability=21.0, lapses=0, reps=2, fsrs_state=2, spontaneous_fr_successes=1` → `"declarative"` (bloqueado por `reps < 3`).
  4. `stability=21.0, lapses=0, reps=3, fsrs_state=2, spontaneous_fr_successes=0` → `"declarative"` (bloqueado sem `FR`).
  5. `stability=21.0, lapses=0, reps=3, fsrs_state=2, spontaneous_fr_successes=1` → `"procedural"` E transita `feedback_state` de `reformulation_verified` → `resolved`.
  6. Aplica novo evento `Rating.Again (1)` após migração → rebaixa `memory_stage == "declarative"`, `consecutive_clean_reviews == 0` e reabre `feedback_state == "detected"`.

### Caso 5 — `test_rag_i_plus_1_hybrid_ratio_and_noticing_without_translation`
- **Módulo:** `tests/memory_rag/test_i_plus_1_context.py`
- **Setup:** Repositório populado com 25 unidades consolidadas (`retrievability >= 0.90`, `noticed=True`), 6 `ErrorNode`s ativos com `retrievability < 0.90` em 4 categorias distintas (`noticed=True`), 2 `ErrorNode`s com `noticed=False`, e vetores unitários determinísticos.
- **Ações & Asserções:**
  1. Em modo `normal`: `build_session_context()` retorna exatamente `20` unidades — `17` com `pool_role == "consolidated_i"` (`85%`, todas `retrievability >= 0.90`) e `3` com `pool_role == "target_i_plus_1"` (`15%`, todas `unit_type == "error_node"`, `retrievability < 0.90`, `noticed == True`, 3 `error_category` distintas).
  2. Em modo `downshift` (`friction_events_7d=1`): retorna exatamente `18` consolidados (`90%`) e `2` alvos (`10%`).
  3. Constrói `NoticingAnnotationBatch`: valida `allow_direct_translation is False`; passar campo extra `translation_pt` lança `pydantic.ValidationError`; texto com 100 tokens bloqueia spans cuja soma exceda 15 tokens (`> 15%`); `salience_level == "contracted"` recebe obrigatoriamente `highlight_style == "underline_dotted_bold"`.

### Caso 6 — `test_atomic_ingestion_anti_pollution_and_vector_deduplication`
- **Módulo:** `tests/memory_rag/test_atomic_ingestion.py`
- **Setup:** Stub de embeddings determinístico (retorna vetores ortogonais para erros distintos e vetor com `cosine_similarity == 0.95` para erro semanticamente equivalente).
- **Ações & Asserções:**
  1. Tentar indexar transcrição bruta (`unit_type="raw_transcript"` ou payload de 400 tokens) no repositório vetorial → lança `VectorPollutionError`.
  2. Submeter candidatos contendo: 1 typo mecânico (`"teh"` → `"the"`), 1 autocorreção imediata (`online_self_corrected=True`), 1 segmento com `asr_confidence=0.55` e 5 erros morfossintáticos reais → os 3 ruídos são descartados e apenas os **3** erros de maior severidade são persistidos (respeitando teto de 3/sessão).
  3. Reingerir um erro semanticamente equivalente (`cosine_similarity == 0.95`, mesma `error_category`) → contagem de linhas em `learning_units` permanece constante, `occurrence_count` incrementa de `1` para `2` e `feedback_state` volta para `detected`.
  4. ~~Encerrar sessão abandonada → `0` `EpisodicSummary` e `1` `affective_friction_events`.~~ **[v2 — modelo]** Encerrar uma sessão curta (`audio_duration_sec=35`) → o `EpisodicSummary` do dia é criado ou atualizado com essa prática, e `0` registros entram em `affective_friction_events`. Duas sessões no mesmo dia → `1` único `EpisodicSummary` para `(user_id, local_date)`.

---

## 6. Regra Adicional — Camada Adaptativa TAB (`cognitive_profile == "tab_support"`)

Esta seção estende as Seções 1–5 com um modo adaptativo **opt-in** fundamentado em neuropsicologia do Transtorno Afetivo Bipolar (TAB) e na Teoria da Carga Cognitiva (`docs/research/sweller-cognitive-load.md`, `docs/research/tab-bipolar-pedagogy.md`, `docs/research/tab-extracoes.json`). Quando `cognitive_profile == "standard"` (padrão global), **nenhuma** regra desta seção altera os contratos originais das Seções 1–5.

### 6.1 Ativação Opt-In Pós-CEFR e Contrato `PATCH /api/v1/auth/preferences`

- **Momento no Onboarding:** A escolha de perfil ocorre **exclusivamente após** a conclusão do nivelamento inicial CEFR (`CefrAssessmentService` em `docs/prompts-spec.md` §5), evitando viés de calibração linguística ou efeito teto em usuários sem comprometimento cognitivo persistente (`40–50%` segundo Veeh et al., 2017; *expertise-reversal effect*, Sweller, 2017).
  - **[v2 — modelo] (p4):** Pode ser ligada e desligada **a qualquer momento**. O primeiro acesso oferece a opção, mas não a exige. A única exigência é não interferir no nivelamento: o nivelamento é avaliado sem adaptações. A autodeclaração é aceita sem verificação.
- **Linguagem Não Estigmatizante (Chau et al., 2026):** A interface apresenta o modo `tab_support` como suporte adaptativo de ritmo e baixa carga cognitiva (reversível a qualquer momento, sem exigir declaração diagnóstica clínica).

```python
CognitiveProfile = Literal["standard", "tab_support"]
EnergyMoodState = Literal["low_energy", "stable", "accelerated"]

TAB_COMPASSIONATE_GRACE_DAYS: int = 3
TAB_MAX_NEW_UNITS_PER_DAY: int = 4
TAB_PACING_GUARD_SESSIONS_THRESHOLD: int = 2
TAB_MAX_BLOCKED_TARGET_ITEMS: int = 2
TAB_MAX_CLUSTER_ITEMS: int = 4


class UpdatePreferencesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cognitive_profile: CognitiveProfile
```

- **Endpoint Canônico:** `PATCH /api/v1/auth/preferences`
  - Recebe `UpdatePreferencesRequest` (`extra="forbid"`), atualiza `cognitive_profile` no documento do usuário (`users`) via `AuthService.update_preferences` e retorna `UserSessionDTO` (`HTTP 200`) contendo `cognitive_profile`.

### 6.2 Check-In Pré-Sessão (`low_energy | stable | accelerated`) e Trava Anti-Hipomania

Ao iniciar uma sessão (`CreateSessionRequest.energy_mood_state: EnergyMoodState | None = None`, assumindo `"stable"` como fallback quando `tab_support`), o `session_orch` calcula `TabSessionAdaptationDTO` (`build_tab_session_adaptation` em `features/session_orch/tab_adaptation.py`), respondendo às oscilações subclínicas interepisódicas (Rotenberg et al., 2025 `YMRS p = 0.010`; Chau et al., 2026; Ha et al., 2012 `CGI Mania r = -0.441`):

| Estado (`energy_mood_state`) | Condições Diárias | Trava Anti-Hipomania (`pacing_guard_active`) | `max_new_units_today` | Política de Sessão (`TabSessionAdaptationDTO`) |
| :--- | :--- | :---: | :---: | :--- |
| **`low_energy`** | `sessions_today < 2` | `False` | **`4`** (ou `0` se fila vencida `>= 480s`) | `allow_gentle_recast = True`, `single_channel_recommended = True`, metas reduzidas (~`70%` em `>= 10 min`) e Etapa 1 condicional com *Recast* gentil (§6.5). |
| **`stable`** | `sessions_today < 2` | `False` | **`4`** (ou `0` se fila vencida `>= 480s`) | `allow_gentle_recast = False`; mantém Etapa 1 (*Prompt*) com nota normalizadora segura (`supportive_note_pt` + `word_bank_cues`), *Single-Category Blocking* e agrupamento semântico. |
| **`accelerated`** | Qualquer contagem diária | **`True`** | **`0`** | Ativa trava anti-hipomania: `apply_single_category_blocking()` retorna `[]` (`0` alvos `+1` inéditos), `max_new_units_today = 0` no `AtomicIngestionPipeline` e `guidance_message_pt` de ritmo protegido focado só em consolidação leve. |
| Qualquer estado | **`sessions_today >= 2`** (`TAB_PACING_GUARD_SESSIONS_THRESHOLD`) | **`True`** | **`0`** | Bloqueia introdução de novos cartões FSRS (`max_new_units_today = 0` e `0` alvos `+1`) na 3ª+ sessão do mesmo dia civil local, preservando autonomia de saída sem punição de *streak*. |

- **Controles de Calma e Pausas:** Em `tab_support`, `hide_countdown_timer = True`, `enable_mindfulness_anchor = True` e `break_checkpoint_after_sec = (duration_minutes * 60) // 2` quando `duration_minutes >= 20` (alinhado às pausas estruturadas de Veeh et al., 2017).

**[v2 — modelo] Ajustes ao check-in e à trava (p12, p13, p21, p25):**
- **Uma vez por dia.** O `energy_mood_state` é informado **uma vez por dia civil local**, persistido em `daily_states(user_id, local_date)` e reutilizado por todas as sessões do dia. Sem resposta, o padrão é `stable`.
- **Trava sobrescrevível.** A trava anti-hipomania (`pacing_guard_active`) é o **padrão**, não um bloqueio absoluto. Com `explicit_intensity_choice = True`, como ao ativar o Ensaio sob Pressão ou pedir mais novidade, a trava é suspensa para aquela sessão e a resposta inclui `explicit_choice_warning`.
- **Pedido num dia agitado.** Sem escolha explícita, a sessão pedida pela própria pessoa num dia `accelerated` é aceita e começa mais leve (só consolidação).
- **Sem relógio para ninguém.** O cronômetro oculto deixa de ser exclusivo de TAB: **nenhuma** Sessão Livre exibe contagem regressiva (§7.1).

### 6.3 Micro-Sessão de `5 min`, *Single-Category Blocking* e Agrupamento Semântico

1. **Micro-Sessão de `5 min` (`duration_minutes = 5`, `300s`):**
   - `TAB_ALLOWED_DURATIONS = {5, 10, 15, 20, 30}` (`allocate_session_time(..., allow_micro_duration=True)`). Solicitar `duration_minutes == 5` com `cognitive_profile == "standard"` lança `CognitiveEngineError(code="MICRO_DURATION_REQUIRES_TAB_SUPPORT")`.
   - Fatiamento `20% / 60% / 20%`: **`60s` Aquecimento FSRS** (`warmup_item_cap = 2`) / **`180s` Produção Ativa** (`_TURN_DURATION_TARGETS[5] = (20, 45)s`, `_WORD_COUNT_TARGETS[5] = (45, 70)` palavras; janela coerente com `60s` de Sakın et al., 2026 e prevenção de queda de `RVPA` em Rotenberg et al., 2025) / **`60s` Feedback Corretivo**.
   - **Limiar Suave de Prontidão & Ingestão Atômica (`is_gentle_tab`):** Quando `cognitive_profile == "tab_support"` e (`duration_minutes == 5` **OR** `energy_mood_state == "low_energy"`), o Bloco 2 e o `AtomicIngestionPipeline` reduzem o piso mínimo de sessão válida de `60.0s` / `50` palavras para **`min_speaking_duration_sec = 20.0`** e **`min_writing_word_count = 35`**, evitando falsos registros de abandono em micro-sessões concluídas.
   - **[v2 — modelo] (p11):**
     - A duração passa a ser uma **estimativa** do aprendiz, e a opção de `5 min` fica disponível para todos os perfis. Deixa de existir `MICRO_DURATION_REQUIRES_TAB_SUPPORT`.
     - As proporções `20/60/20` orientam a ordem dos blocos, mas não cortam a sessão por tempo.
     - O piso mínimo de sessão válida deixa de existir para todos (§4.1), então o limiar suave fica sem efeito.

2. ***Single-Category Blocking* (`apply_single_category_blocking`):**
   - Em `standard`, `Pipeline A` usa `category_rank ASC` para misturar até `3` categorias gramaticais distintas (Seção 3.2).
   - Em `tab_support`, devido ao custo severo de alternância semântica (`Animals and Fruits ε² = 0.79`, Sakın et al., 2026) e interferência (`Trial B d = 1.00`, Ha et al., 2012):
     - Se `pacing_guard_active == True`: retorna `[]` (`0` itens `+1`).
     - Caso contrário: agrupa `target_items` por categoria (`error_category.value` ou `"active_chunk"`), seleciona a categoria predominante (maior número de itens vencidos, desempate por maior `rank_score` máximo e ordem lexicográfica) e limita a **`TAB_MAX_BLOCKED_TARGET_ITEMS = 2`** unidades da **mesma** categoria (`single_category_focus`).

3. **Agrupamento Semântico (`build_semantic_clusters`) e Teto Diário (`TAB_MAX_NEW_UNITS_PER_DAY = 4`):**
   - `build_semantic_clusters` agrupa unidades consolidadas em até `3` `TabSemanticClusterDTO`s rotulados contendo no máximo **`TAB_MAX_CLUSTER_ITEMS = 4`** expressões por bloco (com *fallback* por trilha quando o histórico ainda está vazio), acompanhados de `2–3` `sentence_starters` concretos (`build_sentence_starters`), compensando o déficit de `Semantic Clustering` (`p = 0.012`, Ha et al., 2012) e iniciação verbal (Sakın et al., 2026) via *borrowing* (Sweller, 2017).
   - O `AtomicIngestionPipeline` aplica **`max_new_units_per_day = 4`** (`TAB_MAX_NEW_UNITS_PER_DAY`, abaixo do *span* inicial `K-CVLT Trial 1 = 5.08` em Ha et al., 2012 e dentro do limite de `3–4` itens de WM em Sweller, 2017), reduzindo para **`0`** quando `pacing_guard_active == True` ou quando a fila de revisões vencidas consome `>= 480s` (`DEBT_FREEZE_THRESHOLD_SEC`).

### 6.4 Isenção de Penalidade por Latência no FSRS (`ignore_latency_penalties=True`)

Velocidade psicomotora e tarefas Stroop não respondem ao treino no TAB (Veeh et al., 2017, $p > .05$) e menor latência não implica maior acurácia (Rotenberg et al., 2025). Quando `cognitive_profile == "tab_support"`, `PerformanceSignals.ignore_latency_penalties = True` é injetado no Bloco 1 e no `FeedbackStateMachine`:

- **Em `is_high_friction(signals)` (`features/fsrs_scheduler/rating_mapper.py`):**
  - Se `modality == "speaking"` e `ignore_latency_penalties == True`: retorna **`False`** (isenta integralmente `response_latency_ms > 3500` e `hesitation_ratio >= 0.30`).
  - Se `modality == "writing"` e `ignore_latency_penalties == True`: ignora `response_latency_ms > 8000` (mantendo apenas `edit_backtrack_count >= 3`).
- **Efeito:** Acertos limpos de 1ª tentativa em `speaking` (ou escrita lenta sem excesso de reedições) recebem **`Rating.Good (3)`** em vez de serem rebaixados para `Rating.Hard (2)`.

### 6.5 Etapa 1 Condicional do `feedback_loop` (`stable`/`accelerated` vs. `low_energy`)

| Condição de Entrada | Transição Pós-Detecção (`dispatch_stage1_prompt`) | Contrato de Resposta & Guardrails | Regra de Fechamento & FSRS |
| :--- | :--- | :--- | :--- |
| **`tab_support` + `energy_mood_state in {"stable", "accelerated"}`** (`allow_gentle_recast=False`) | `detected` → `prompted_attempt_1` (`attempt_count = 1`) | Mantém retenção de `target_correction` nas 4 camadas e `HintLeakGuard` (§1.3). Emite `Stage1PromptResponse` com `supportive_note_pt` normalizador (sanitizado por `_safe_supportive_note`) e `word_bank_cues` filtrados sem vazamento (`_filter_safe_word_bank_cues`), combatendo pessimismo/autodepreciação (`FLEI`, Veeh et al., 2017). | `attempt_1` válida → `reformulation_verified` (`Rating.Hard = 2`); falha → `recast_shown` (`Rating.Again = 1` após frase original inédita). |
| **`tab_support` + `energy_mood_state == "low_energy"`** (`allow_gentle_recast=True`) | **`detected` → `recast_shown`** (`attempt_count = 2`, `recast_shown = True`, `noticed = True`) | Exclusivo de `tab_support` + `low_energy`: alivia custo de busca pré-frontal (Sweller *borrowing*) e evita espiral de incompetência (`MADRS d = 1.24`, Veeh et al., 2017). Emite `Stage2RecastResponse` com `target_correction`, `contrastive_explanation`, `supportive_note_pt` acolhedor e `word_bank_cues`. | **Anti-Cópia Mantido (Ha et al., 2012 `ROCF Copy` vs. `Delayed`):** Exige frase original inédita (`lexical_novelty_ratio >= 0.40`, `jaccard_token_overlap < 0.70`, `token_count >= 5`) para transitar a `reformulation_verified` (`Rating.Again = 1`). |

> **Invariante de Segurança para `standard`:** A transição direta `detected → recast_shown` continua estritamente bloqueada quando `allow_gentle_recast == False` (ou `cognitive_profile == "standard"`).

**[v2 — modelo] Fim do *Recast* gentil imediato (p16).** A linha `low_energy` acima é **substituída**:
- **Pista sempre primeiro.** Em `tab_support` + `low_energy`, a transição continua `detected → prompted`.
- **Pista mais leve.** A resposta é `Stage1PromptResponse` com:
  - `supportive_note_pt` acolhedor;
  - `word_bank_cues`, filtrados pelo `HintLeakGuard`;
  - pista parcial (*cued recall*), com `hint_round` começando pela pista **mais explícita** permitida.
- **Revelação.** A resposta só aparece quando a autocorreção falha, ou quando o aprendiz pede explicitamente (`explicit_reveal_request`, com aviso).
- **Fim do campo.** `allow_gentle_recast` deixa de existir.
- **Sem exceções.** A transição direta `detected → recast_shown` passa a ser proibida para **todos** os perfis.
- **Base.** O atalho da v1 vinha de uma dedução teórica. A vantagem da pista sobre a resposta pronta é medida diretamente (Lyster & Saito). Por isso, a pista com apoio prevalece.

### 6.6 *Streak* Compassivo (`grace_days = 3`)

Para mitigar abandono diante de oscilações interepisódicas (`38.5%` de *dropout* em Veeh et al., 2017), `tab_support` configura `streak_grace_days = TAB_COMPASSIONATE_GRACE_DAYS = 3` (`gamification.py`):
- Seja `gap_days = (today_local - last_active_local_date).days`.
- Se `gap_days == 1`: continuidade diária padrão (`current_streak_days + 1` ao ganhar XP).
- Se **`2 <= gap_days <= 3`** (`streak_grace_days = 3`) e `stored_streak > 0`: `build_gamification_snapshot` preserva `current_streak_days` intacto e sinaliza `streak_protected_by_grace = True` (sem zeragem nem penalidade visual); ao concluir nova interação com XP, `apply_consistency_xp` incrementa `current_streak_days + 1`.
- Se `gap_days > 3`: `current_streak_days` é zerado no snapshot e reinicia em `1` na próxima sessão.

**[v2 — modelo] Sequência tolerante para todos (p6):**
- **Margem para todos os perfis.** `streak_grace_days` vale para **todos os perfis**, como parâmetro configurável (*padrão sugerido:* `3`).
- **Total de dias.** Um novo contador, `total_practice_days`, é monotônico e nunca diminui. Ele conta os dias civis com qualquer prática.
- **Passada a margem.** A interface deixa de destacar a sequência e passa a destacar `total_practice_days`. A sequência reinicia sem mensagem punitiva.
- **Retorno após ausência.** A primeira sessão depois de uma ausência maior que a margem começa mais leve: só consolidação, com as revisões atrasadas distribuídas no orçamento diário.

### 6.7 Critérios Adicionais de Aceitação (`pytest` — Casos 7–10)

### Caso 7 — `test_tab_onboarding_preferences_and_pacing_guard`
- **Módulo:** `tests/auth/test_preferences.py` & `tests/session_orch/test_tab_adaptation.py`
- **Ações & Asserções:**
  1. Usuário autenticado envia `PATCH /api/v1/auth/preferences` com `{"cognitive_profile": "tab_support"}` após o onboarding CEFR → `HTTP 200`, `user.cognitive_profile == "tab_support"` sem recalibrar `cefr_band`.
  2. `build_tab_session_adaptation(energy_mood_state="accelerated", ...)` → `pacing_guard_active is True`, `max_new_units_today == 0` e `blocked_targets == []`.
  3. `build_tab_session_adaptation(energy_mood_state="stable", sessions_today=2, ...)` → `pacing_guard_active is True`, `max_new_units_today == 0` e `blocked_targets == []`.

### Caso 8 — `test_tab_single_category_blocking_clusters_and_daily_cap_4`
- **Módulo:** `tests/session_orch/test_tab_adaptation.py`
- **Ações & Asserções:**
  1. `apply_single_category_blocking()` recebe candidatos em `3` categorias distintas → retorna no máximo `2` itens e `len({i.unit.error_category for i in blocked}) == 1`.
  2. `build_semantic_clusters()` organiza unidades em grupos com no máximo `4` itens por cluster (`TAB_MAX_CLUSTER_ITEMS == 4`).
  3. `AtomicIngestionPipeline.ingest_session()` com `max_new_units_per_day=4` admite no máximo `4` novos cards FSRS no dia civil local.

### Caso 9 — `test_tab_fsrs_ignores_latency_penalties_and_compassionate_streak`
- **Módulo:** `tests/fsrs_scheduler/test_rating_mapper.py` & `tests/session_orch/test_tab_adaptation.py`
- **Ações & Asserções:**
  1. `compute_fsrs_rating(PerformanceSignals(..., modality="speaking", produced_correctly_first_try=True, response_latency_ms=6000, hesitation_ratio=0.45, ignore_latency_penalties=True))` → **`Rating.Good (3)`**.
  2. `build_gamification_snapshot(..., streak_grace_days=3)` com `gap_days == 3` mantém `current_streak_days` preservado e `streak_protected_by_grace is True`; com `gap_days == 4` zera `current_streak_days == 0`.

### Caso 10 — `test_tab_conditional_stage1_gentle_recast_vs_normalized_prompt`
- **Módulo:** `tests/feedback_loop/test_state_machine.py`
- **Ações & Asserções:**
  1. `dispatch_stage1_prompt(..., allow_gentle_recast=False, supportive_note_pt=..., word_bank_cues=...)` (`stable`) → `Stage1PromptResponse` com `attempt_count == 1`, `"target_correction" not in payload`, e `supportive_note_pt` / `word_bank_cues` sanitizados pelo filtro anti-vazamento.
  2. `dispatch_stage1_prompt(..., allow_gentle_recast=True, ...)` (`low_energy`) → transição condicional `detected → recast_shown` (`attempt_count == 2`), emitindo `Stage2RecastResponse` com `requires_original_sentence is True` e filtro anti-cópia ativo antes de `reformulation_verified`.

---

## 7. [v2 — modelo] Regras do Modelo Conceitual Ainda Sem Contrato na v1

Esta seção traz para o motor as regras do modelo (2026-12-05) que a v1 não cobre. Os nomes de campos são propostas de contrato e os valores são *padrões sugeridos* configuráveis.

### 7.1 Tipos de Sessão (p11, p22)

| `session_type` | Relógio | Estrutura | Correção | Restrições |
| :--- | :--- | :--- | :--- | :--- |
| **`free`** (Sessão Livre) | **Nenhum.** O `estimated_minutes` do aprendiz é só uma estimativa; a UI não mostra contagem regressiva e o tempo não encerra a sessão. | Aquecimento → Produção → Fechamento. As proporções `20/60/20` são só orientação. | Pista **logo depois** da fala com Erro (`clarification_request` como 1ª rodada na fala). | Vale tudo o que foi praticado, mesmo encerrando antes. |
| **`pressure_rehearsal`** (Ensaio sob Pressão) | Pode ter pressão de tempo por turno, definida no cenário. | Aquecimento **breve** → Simulação → Correção pós-ensaio. | **Nenhuma** durante a simulação: os Erros ficam em `detected` com `deferred_until_rehearsal_end = True`. O ciclo começa ao fim do ensaio. | O aprendiz define `rehearsal_spec` (empresa ou contexto, papel, tipo de entrevista, idioma de trabalho). Disponível para `tab_support`, com `explicit_choice_warning` se `energy_mood_state != "stable"`. |

Os dois tipos leem e alimentam o mesmo repositório `learning_units`. Um Erro surgido numa sessão `free` pode ser alvo num `pressure_rehearsal`, e o inverso também.

### 7.2 Incentivo Gradual à Fala (p1, p5, p13)

- **Medição.** `speech_share_14d` = proporção de turnos de fala nas sessões dos últimos 14 dias.
  - Se `speech_share_14d < speech_nudge_threshold` (*padrão sugerido:* `0.2`), a próxima sessão oferece **um** convite curto para uma tarefa de fala. Exemplos: completar o trecho da música em voz alta, ou dizer a frase que acabou de escrever.
  - O convite sempre lembra que o objetivo é destravar a conversação.
- **Para `tab_support`:**
  - **Dia difícil.** Não há convite em `low_energy` nem em `accelerated`.
  - **Recusa.** Recusar não tem nenhum efeito em XP, sequência ou ritmo.
  - **Recusas repetidas.** Depois de `nudge_refusal_limit` recusas seguidas (*padrão sugerido:* `5`), os convites param. Por `nudge_cooldown_days` (configurável), o sistema passa a usar uma mensagem de reconexão baseada nas `motivations` declaradas, sem pedir fala.

### 7.3 Perfil do Aprendiz: Motivações, Objetivos e Nível (p3, p9, p24, p25, p26)

- **Motivações (`motivations[]`).**
  - São opcionais. Se o aprendiz pular, `motivation_prompt_due_at` reagenda a pergunta.
  - São revisitáveis e servem de base para as mensagens de reconexão (§7.2).
- **Objetivo pessoal (`personal_goal`).**
  - Campos: `description`, `target_date?` (opcional) e `status ∈ {active, achieved, changed}`.
  - Os objetivos anteriores ficam em `goal_history[]`.
  - **Gatilhos de verificação**, que **sempre perguntam** antes de mudar o `status`:
    - `target_date` passou;
    - `goal_inactivity_days` sem prática relacionada;
    - o avaliador detecta na produção uma menção de que o objetivo foi atingido (`goal_achievement_mention = True`).
- **Nível.**
  - O sistema calcula `level_signal` numa janela `level_window_days`. Os sinais são `ActiveChunk` acima do nível, a tendência de Ocorrências e a fração de Erros típicos do nível que já estão `resolved`.
  - Os dias `tab_support` com `energy_mood_state != "stable"` ficam **fora** da janela.
  - Quando o sinal cruza o limiar para cima ou para baixo, o sistema cria um `level_change_proposal`. O nível **só muda** quando o aprendiz confirma; ele também pode ajustar manualmente a qualquer momento.
  - Quando o nível sobe, a primeira rodada de pista fica mais implícita e os apoios (*word bank*, *sentence starters*) diminuem.

### 7.4 Escolha Explícita e Avisos (p12)

- **Registro.** Toda escolha que contraria o padrão baseado em evidência para o aprendiz gera um registro em `explicit_choices(user_id, kind, created_at, context)`.
- **Tipos (`kind`).** `reveal_answer`, `more_new_units`, `intensity_on_accelerated`, `pressure_rehearsal_tab`, `multiple_choice_only` e `disable_adaptations`.
- **Resposta.** A escolha é **respeitada** e devolve um `explicit_choice_warning` curto, em linguagem simples, **sem bloquear** nada.
- **Preferência permanente.** Uma escolha como `multiple_choice_only` vira preferência e é lembrada de forma leve, não a cada tela.

### 7.5 Critérios Adicionais de Aceitação (`pytest` — Casos 11–15)

#### Caso 11 — `test_graduated_hints_and_pending_cycle`
- Com `max_hint_rounds=2`, a 1ª tentativa falha → `prompted` com `hint_round == 2` e **sem** `target_correction` no payload. A 2ª tentativa falha → `recast_shown`.
- Encerrar a sessão em `recast_shown` sem frase original → o estado é preservado, `0` ratings são aplicados e `0` `affective_friction_events` são registrados. A próxima sessão retoma o ciclo antes de qualquer alvo novo.

#### Caso 12 — `test_explicit_reveal_request_with_warning`
- `POST /feedback/{id}/explicit-reveal` em `prompted` com `acknowledged_warning=true` → `Stage2RecastResponse` + `explicit_choice_warning`, 1 registro em `explicit_choices` e rating `Again` ao fechar.
- Sem `acknowledged_warning` → `HTTP 422`.

#### Caso 13 — `test_tab_low_energy_keeps_hint_first`
- `tab_support` + `low_energy` → `detected → prompted` com `supportive_note_pt` e `word_bank_cues`.
- Tentativa de `detected → recast_shown` → `InvalidStateTransitionError` em **qualquer** perfil.

#### Caso 14 — `test_daily_summary_one_per_day_and_short_sessions_count`
- Duas sessões no mesmo dia civil local, uma delas com `20s` de áudio → `1` `EpisodicSummary` para `(user_id, local_date)`, com os dados das duas.
- Um dia sem sessão → `0` resumos.

#### Caso 15 — `test_pacing_guard_overridden_by_explicit_choice`
- `tab_support` + `accelerated` sem escolha explícita → `pacing_guard_active is True` e `0` alvos novos.
- Com `explicit_intensity_choice=True` → a trava é suspensa para a sessão, vem `explicit_choice_warning` e 1 registro entra em `explicit_choices`.
