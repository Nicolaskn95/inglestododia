# ADR-001: Núcleo Unificado de Memória RAG/FSRS (`learning_units`) Compartilhado entre Modos de Sessão

- **Status:** Aceita
- **Data:** 2026-12-02
- **Decisores:** Arquitetura Pedagógica & Engenharia (`cognitive-engine`, `apps/web`)
- **Documentos Relacionados:** `docs/PRD.md`, `docs/pedagogy-engine.md`, `docs/prompts-spec.md`, `CLAUDE.md`

---

## 1. Contexto

O **English Cognitive System** oferece duas jornadas de prática ativa sobre uma estrutura de sessão configurável (`10`, `15`, `20` ou `30` minutos), fatiada deterministicamente em **20% Aquecimento FSRS / 60% Produção Ativa / 20% Feedback Corretivo**:

1. **Preparo para Entrevista (`interview_prep`):**
   - `hr_interview`: *elevator pitch*, método STAR, conflitos e alinhamento cultural.
   - `tech_interview`: *thinking aloud*, arquitetura, *trade-offs* e defesa de projetos.
2. **Treino Diário Variado (`daily_learning`):**
   - `curated_topics`: rotação anti-repetição (7 dias) calibrada em `i+1`.
   - `free_topic`: tema livre digitado pelo usuário (`custom_topic >= 3` caracteres).

Em Aquisição de Segunda Língua (SLA), a competência morfossintática e colocacional pertence a uma **interlíngua única** do aprendiz. Um erro de tempo verbal ou preposição detectado durante uma conversa livre sobre hobbies (`daily_learning/free_topic`) representa exatamente a mesma lacuna de memória declarativa que causará hesitação ou erro em uma entrevista técnica (`interview_prep/tech_interview`).

Particionar a base de memória semântica (RAG) ou as curvas de esquecimento (FSRS) por modo ou trilha fragmentaria o histórico temporal ($\Delta t_{1:i-1}, r_{1:i-1}$), duplicaria cartões para o mesmo padrão gramatical e impediria a transferência comunicativa (*transfer-appropriate processing*, Lyster & Saito, 2010; Swain, 1995).

---

## 2. Decisão

Adotamos um **núcleo único e unificado de memória semântica e repetição espaçada** baseado na coleção `learning_units` (MongoDB Atlas Local) e no agendador `py-fsrs` (`desired_retention = 0.90`), compartilhado integralmente por todos os modos e trilhas de sessão:

1. **Ausência de Particionamento por Modo no RAG:**
   - Tanto `interview_prep` quanto `daily_learning` leem e gravam na mesma coleção `learning_units`.
   - Os atributos `origin_mode` e `origin_track` são armazenados **exclusivamente** para auditoria, diagnóstico e telemetria cognitiva — **nunca** aplicados como filtro restritivo nos pipelines `$vectorSearch` de montagem do pool `target_i_plus_1`, do pool `consolidated_i` ou da fila de aquecimento FSRS.
   - Consequentemente, um `ErrorNode` criado em `daily_learning` (`origin_mode="daily_learning"`) é elegível e recuperado no pool `target_i_plus_1` ao iniciar uma sessão `interview_prep/tech_interview` (e vice-versa).

2. **Orçamento Invariante de Calibração `i+1` (Krashen) sobre a Base Unificada:**
   - Toda sessão de produção monta contexto com `TOTAL_CONTEXT_SLOTS = 20`:
     - **Modo `normal`** (`friction_events_7d == 0` e `last_session_error_rate <= 0.20`): `17` unidades `consolidated_i` (`85%`, `retrievability >= 0.90`) + `3` unidades `target_i_plus_1` (`15%`, `unit_type="error_node"`, `retrievability < 0.90`, `noticed=True`, `feedback_state != "resolved"`).
     - **Modo `downshift`** (filtro afetivo elevado): `18` `consolidated_i` (`90%`) + `2` `target_i_plus_1` (`10%`).
   - A pontuação híbrida do pool alvo — $0.60(1 - R) + 0.30\max(\text{topic\_similarity}, 0) + 0.10(D/10)$ com `category_rank` por `error_category` — garante que lacunas vencidas mais afinadas ao contexto atual ganhem relevância natural sem ocultar erros críticos oriundos de outro modo.

3. **Alocação Determinística `20% / 60% / 20%` e Orçamento FSRS Global:**
   - `allocate_session_time(duration_minutes)` particiona exatamente:
     - `10 min` (600s): `120s / 360s / 120s` (`warmup_item_cap = 2`)
     - `15 min` (900s): `180s / 540s / 180s` (`warmup_item_cap = 3`)
     - `20 min` (1200s): `240s / 720s / 240s` (`warmup_item_cap = 4`)
     - `30 min` (1800s): `360s / 1080s / 360s` (`warmup_item_cap = 5`)
   - O orçamento global de revisões (`daily_cost_budget_sec = 600s`, `max_new_units_per_day = 6`) e a idempotência intradia (1ª revisão canônica por `(user_id, unit_id, local_date)`) são aplicados globalmente ao usuário, independentemente de alternar entre `interview_prep` e `daily_learning` no mesmo dia.

4. **Especialização Restrita à Camada de Orquestração (`session_orch`):**
   - A variação entre `hr_interview`, `tech_interview`, `curated_topics` e `free_topic` limita-se à *persona*, estilo TTS, instruções de gênero comunicativo (`docs/prompts-spec.md`) e validação de entrada (`free_topic` exige `custom_topic` com `>= 3` caracteres; combinações cruzadas inválidas retornam `HTTP 422`).

---

## 3. Alternativas Consideradas

| Alternativa | Motivo da Rejeição |
| :--- | :--- |
| **Coleções separadas por modo** (`interview_units` vs. `daily_units`) | Quebra a deduplicação vetorial (`cosine >= 0.92`), duplica cartões FSRS do mesmo erro morfossintático e corrompe o cálculo de `lapses` e `stability`. |
| **Filtro duro por `origin_mode` no `$vectorSearch`** | Impede que erros corrigidos no treino cotidiano sejam testados sob pressão comunicativa de entrevista (e vice-versa), reduzindo a transferência para produção livre (`FR`). |
| **FSRS apenas para `daily_learning` e simulação sem memória em `interview_prep`** | Desperdiça o principal valor científico do sistema: transformar erros reais de entrevista em alvos espaçados até migração `declarative → procedural` (`stability >= 21d`). |

---

## 4. Consequências

### Positivas
- **Curva de esquecimento fiel:** Todo contato produtivo em qualquer modo alimenta a série temporal única de `review_logs`, preservando a precisão do modelo DSR/FSRS (Ye et al., 2022).
- **Transferência comunicativa cruzada:** Estruturas treinadas em tópicos livres retornam como alvos de verificação espontânea (`FR`) em entrevistas simuladas, acelerando a migração para memória `procedural`.
- **Menor complexidade operacional:** Um único índice `$vectorSearch` (`learning_units_vector_idx`), um único pipeline de ingestão atômica (`AtomicIngestionPipeline`) e uma única máquina de estados de feedback corretivo.

### Riscos e Mitigações
- **Risco:** Jargão extremamente técnico de `tech_interview` aparecer fora de contexto em `daily_learning`.
  - **Mitigação:** O termo `0.30 * max(topic_similarity, 0.0)` no `hybrid_score` e a ordenação por `topic_similarity DESC` no pool `consolidated_i` priorizam semanticamente unidades coerentes com o tópico da sessão atual, mantendo erros gramaticais transversais priorizados pelo peso `0.60 * (1 - retrievability)`.
- **Risco:** Violação acidental por código futuro adicionando filtro `origin_mode` no repositório RAG.
  - **Mitigação:** Teste automatizado obrigatório em `tests/session_orch/test_session_setup_contracts.py` que cria `ErrorNode` com `origin_mode="daily_learning"` e comprova sua recuperação no pool `target_i_plus_1` de uma sessão `interview_prep/tech_interview`.

---

## 5. Referências

- Ye, J., Su, J., & Cao, Y. (2022). *A Stochastic Shortest Path Algorithm for Optimizing Spaced Repetition Scheduling* (`docs/research/fsrs-memory.md`).
- Lyster, R., & Saito, K. (2010). *Oral feedback in classroom SLA: A meta-analysis* (`docs/research/lyster-saito-feedback.md`).
- Krashen, S. (1982). *Principles and Practice in Second Language Acquisition* (`docs/research/krashen-input.md`).
- Swain, M. (1995/2005). *The Output Hypothesis* (`docs/research/swain-output.md`).
