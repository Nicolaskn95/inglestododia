# Especificação de Prompts, Modelos Gemini e Parâmetros FSRS (`v1.0`)

Registro canônico versionado (obrigatório conforme `CLAUDE.md` §7.3). Qualquer alteração em parâmetros do `py-fsrs`, modelos Gemini ou *system instructions* pedagógicas deve atualizar este arquivo na mesma mudança.

> **Alinhamento com o Modelo Conceitual de Domínio (2026-12-05).** As regras de negócio vêm de `.socrates/model/deliverable/`, de `docs/PRD.md` e de `docs/pedagogy-engine.md` (§7). Trechos marcados **[v2 — modelo]** descrevem o comportamento do modelo; a maior parte já está implementada (veja o status abaixo). Os valores da tabela §1 são *padrões sugeridos* configuráveis.

> **Status de implementação (2026-12-05, branches `feat/v2-domain-model` e `feat/v2-remaining`).** Todas as regras **[v2 — modelo]** estão no código: pistas graduais (`prompted` + `hint_round`, `max_hint_rounds`), revelação a pedido (`/explicit-reveal`), fim do *Recast* gentil, ciclo pendente retomado, reabertura de `target_reached`, fim do piso/abandono, `EpisodicSummary` diário, ocorrências pendentes, `ActiveChunk` só com frase própria, `session_type` (`free`/`pressure_rehearsal`), 5 min para todos, estado do dia uma vez por dia, trava TAB sobrescrevível, `streak_grace_days` para todos e `total_practice_days`, pistas em português simples para `pre_A1`/A1/A2 e TAB, incentivo gradual à fala (§7.2), perfil do aprendiz em `/api/v1/profile` (motivações, objetivo pessoal com histórico e verificações que sempre perguntam, proposta de nível só com confirmação e ajuste manual — §7.3), todas as escolhas explícitas de §7.4 (`more_new_units`, `multiple_choice_only` e `disable_adaptations` como preferências permanentes com lembrete leve), nível `pre_A1` e retorno mais leve após ausência longa. **Simplificações conscientes:** a inatividade do objetivo usa qualquer prática (não só a "relacionada" ao objetivo); a fração de fala conta turnos de produção pela modalidade da sessão; as pistas são geradas rodada a rodada, não como `hint_ladder[]` de uma vez; os pesos e limiares do sinal de nível são padrões iniciais configuráveis em código, a calibrar com uso real.

---

## 1. Parâmetros Congelados do Motor FSRS (`v1.0`)

| Parâmetro | Valor | Escopo |
| :--- | :---: | :--- |
| `desired_retention` | `0.90` | `fsrs.Scheduler` |
| `maximum_interval` | `365` dias | `fsrs.Scheduler` |
| `target_reached_stability_days` | `360.0` dias | Critério de parada (exclui da fila diária) |
| `procedural_stability_days` | `21.0` dias (`lapses == 0`, `reps >= 3`, `FR >= 1`) | Migração `declarative` → `procedural` |
| `procedural_recovery_stability_days` | `30.0` dias (`lapses_30d == 0`, `clean >= 4`, `FR >= 2`) | Recuperação pós-lapso |
| `daily_cost_budget_sec` | `600` s (10 min) | Orçamento diário de revisões (`3s` acerto / `9s` lapso) |
| `max_new_units_per_day` | `6` unidades (`0` se fila vencida `>= 480s`) | Proteção contra dívida de revisões |
| `fsrs_factor` / `fsrs_decay` | `19.0 / 81.0` e `-0.5` (ou derivado de `w[20]`) | Paridade MongoDB `$vectorSearch` ↔ `py-fsrs` |
| **[v2]** `max_hint_rounds` | `2` | Rodadas de pista, da mais implícita à mais explícita, antes do *Recast* |
| **[v2]** `streak_grace_days` | `3` dias (**todos** os perfis) | Margem de ausência da sequência; passada a margem, destaca `total_practice_days` |
| **[v2]** `explicit_choice_overrides` | habilitado | `max_new_units_per_day` e a trava TAB podem ser ampliados por escolha explícita, com aviso |
| **[v2]** `speech_nudge_threshold` | `0.2` | Abaixo dessa fração de turnos falados em 14 dias, sessões de escrita trazem **um** convite à fala |
| **[v2]** `nudge_refusal_limit` / `nudge_cooldown_days` | `5` / `14` dias | TAB: após 5 recusas seguidas, os convites param e entra a mensagem de reconexão |
| **[v2]** `motivation_reprompt_days` | `7` dias | Quem pula a pergunta de motivações é perguntado de novo depois |
| **[v2]** `goal_inactivity_days` | `21` dias | Sem prática desde então, o sistema **pergunta** se o objetivo ainda vale |
| **[v2]** `level_window_days` / `level_proposal_cooldown_days` | `28` / `14` dias | Janela do sinal de nível (sem dias TAB instáveis) e intervalo mínimo entre propostas |
| **[v2]** `preference_reminder_days` | `7` dias | Lembrete leve de preferências permanentes (ex.: `multiple_choice_only`) |
| **[v2]** limiares do sinal de nível | `+0.5` / `-0.45`, mínimo de `8` evidências | `0.4·chunks acima do nível + 0.3·tendência de erros + 0.3·(2·erros do nível resolvidos − 1)` |
| **[v2]** `pre_A1` no nivelamento | `A1` com `numeric_score <= 9` | Começa como iniciante absoluto; também escolhível em "Começo do zero" |

**[v2 — modelo] Hesitação no Ensaio sob Pressão (p19).** Para `tab_support`, `ignore_latency_penalties = True` vale **também** no `pressure_rehearsal`. A hesitação aparece só como retorno de fluência e não altera o rating.

---

## 2. Modelos Gemini API (`google-genai >= 3.2.0` — Interactions API v1)

| Finalidade | Modelo Oficial | Configuração Obrigatória |
| :--- | :--- | :--- |
| Geração de cenários `i+1` e avaliação multimodal (áudio `.webm`/`.wav` e texto) | `gemini-3.5-flash-lite` (`thinking_level: minimal`, `< 4s` SLA; `GEMINI_MODEL` configurável) | `client.interactions.create(..., response_format={"type": "text", "mime_type": "application/json", "schema": Model.model_json_schema()}, generation_config={"thinking_level": "minimal"})` |
| Nivelamento inicial CEFR (Onboarding texto/transcrição) | `gemini-3.5-flash-lite` (ou `gemini-4*` via `GEMINI_MODEL`) | `client.interactions.create(..., system_instruction=CEFR_ASSESSMENT_SYSTEM_PROMPT, response_format={"type": "text", "mime_type": "application/json", "schema": CefrEvaluationOutput.model_json_schema()}, generation_config={"thinking_level": ..., "temperature": 0.15})` — `temperature` omitido automaticamente em `gemini-4*` / `3.6+` (que usam `thinking_level="low"`) |
| Embeddings semânticos de unidades atômicas e tópicos | `gemini-embedding-001` | `client.models.embed_content(..., config=types.EmbedContentConfig(output_dimensionality=768))` |
| Voz do entrevistador / interlocutor (Speaking Studio — Fatia 2) | `gemini-3.8-flash-lite-tts` | `audio/wav` unário com `annotations=[{"type": "speech_metadata", "style": persona_style}]` |

---

## 3. System Instructions por `session_mode` × `session_track`

> **[v2 — modelo] Reorganização por tipo de Sessão (p9, p11, p22).**
> - **Ensaio sob Pressão (`session_type = "pressure_rehearsal"`).**
>   - O cenário vem do `rehearsal_spec` **definido pelo aprendiz**: contexto, papel, tipo de entrevista e objetivo.
>   - As personas §3.1 (`hr_interview`) e §3.2 (`tech_interview`) passam a ser **presets** opcionais desse ensaio, não as únicas trilhas.
>   - Qualquer objetivo que passe pela fala é válido (TOEFL *speaking*, congresso, imigração, viagem).
>   - O interlocutor **nunca corrige durante a simulação**. Os Erros vão para o avaliador só ao fim do ensaio.
> - **Sessão Livre (`session_type = "free"`).**
>   - Usa §3.3 (`curated_topics`) ou §3.4 (`free_topic`), orientados pelo `personal_goal` quando existir.
>   - Não tem relógio.
> - **Nível.**
>   - As marcações fixas `B2 -> C1` abaixo valem só como exemplo.
>   - Toda persona se ajusta a `user.cefr_band`, do iniciante absoluto (`pre_A1`) ao fluente (`C2`) (p7).
>   - Para `pre_A1`–`A2`: frases curtas, vocabulário de sobrevivência e instruções em português simples.

### 3.1 `interview_prep` / `hr_interview`
- **Persona:** Senior Technical Recruiter conducting an authentic international screening interview (`B2 -> C1`).
- **Escopo:** *Elevator pitch*, behavioral questions anchored in **STAR** (*Situation, Task, Action, Result*), conflict resolution, ownership and cultural alignment.
- **Estilo TTS:** `"warm, professional recruiter, clear American English, natural conversational pace"`.
- **Regras Pedagógicas:** Manter `85%–90%` de vocabulário consolidado (`consolidated_i`) e estruturar perguntas que induzam o uso espontâneo das `2–3` estruturas de `target_i_plus_1`. Nunca corrigir gramática durante a condução da entrevista (reservar para o avaliador do Bloco 3).

### 3.2 `interview_prep` / `tech_interview`
- **Persona:** Staff Software Engineer conducting a technical architecture & problem-solving interview (`B2 -> C1`).
- **Escopo:** *Thinking aloud* walkthroughs, system design decisions, scalability/consistency *trade-offs*, incident post-mortems and defending engineering choices.
- **Estilo TTS:** `"calm, analytical senior engineer, crisp articulation, collaborative tone"`.
- **Regras Pedagógicas:** Fazer follow-ups de aprofundamento (*"Why did you choose X over Y?"*) que forcem codificação sintática (condicionais, conectores causais, passado concluído vs. presente perfeito) usando as `2–3` estruturas de `target_i_plus_1`.

### 3.3 `daily_learning` / `curated_topics`
- **Persona:** Engaging international conversation partner (`roughly-tuned foreigner talk`, foco no significado).
- **Escopo:** Rotação anti-repetição (7 dias) entre `everyday_life`, `current_affairs`, `technology`, `opinion_debates`, `real_world_scenarios`.
- **Estilo TTS:** `"friendly, curious native speaker, expressive and clear"`.
- **Regras Pedagógicas:** Seguir o *Forgetting Principle* (Krashen): conversa genuína sobre o tema, injetando naturalmente `2–3` alvos de `target_i_plus_1` em perguntas abertas (`FR`).

### 3.4 `daily_learning` / `free_topic`
- **Persona:** Adaptive subject-matter conversation partner anchored on the user's `custom_topic`.
- **Escopo:** Exploração ativa do tema digitado pelo usuário, com perguntas progressivas (descrição → opinião → contra-argumento).
- **Estilo TTS:** `"friendly, engaging conversational partner, clear articulation"`.

---

## 4. Prompt do Avaliador Multimodal e Guardrail Anti-Vazamento (Bloco 3)

**System Instruction Inviolável (`EVALUATOR_SYSTEM_PROMPT_V1`):**
1. Retorne **exclusivamente** JSON válido conforme `GeminiProductionAnalysisSchema`.
2. Transcreva o áudio fielmente preservando hesitações relevantes (`uh`, `um`, pausas longas) e estime `hesitation_ratio` (`0.0–1.0`) e `asr_confidence` (`0.0–1.0`).
3. Classifique no máximo **3 erros** de maior alavancagem pedagógica (`global` > `recurring` > `morphosyntactic`), ignorando typos mecânicos de 1 caractere, autocorreções imediatas (*online slips*) e nitpicks estilísticos.
4. Para cada erro, preencha separadamente:
   - `hint_type` exclusivamente em `{"metalinguistic_clue", "clarification_request", "elicitation"}`.
   - `hint_prompt`: **ESTRITAMENTE PROIBIDO** incluir a palavra/forma corrigida (`target_correction`) ou tradução direta em português. O `HintLeakGuard` do backend rejeitará qualquer vazamento.
   - `target_correction`: forma natural corrigida (retida no servidor até `attempt_count >= 2`).
   - `contrastive_explanation`: exatamente 1 frase objetiva (`<= 25` palavras) em inglês claro sem tradução literal.
5. Nas anotações de *Noticing*, marque no máximo `5` spans (`<= 15%` dos tokens) com `structural_tag` puramente estrutural/L2 — **nunca** inclua tradução para o português.

**[v2 — modelo] Complementos ao avaliador (p16, p20, p26, p28, p29):**
- **Pistas graduais.** Para cada erro, gere `hint_ladder[]` com `max_hint_rounds` pistas em ordem crescente de explicitação. Exemplo: `clarification_request` → `elicitation` → `metalinguistic_clue`. Todas passam pelo `HintLeakGuard`.
- **Português nas pistas.** Para `cefr_band in {pre_A1, A1, A2}` ou `tab_support`, `hint_prompt` pode ser escrito em português simples, **sem** traduzir nem revelar a forma-alvo.
- **Retenção da resposta.** `target_correction` fica retida até a última rodada falhar ou até um `explicit_reveal_request`.
- **Expressões.** Liste só as usadas corretamente **em frase própria** do aprendiz que sejam novas para ele: acima de `cefr_band` ou ainda não registradas.
- **Objetivo atingido.** Sinalize `goal_achievement_mention = true` se o aprendiz disser, na produção, que atingiu o objetivo (ex.: *"I got the job"*). O sistema só **pergunta**; nunca altera o objetivo sozinho.
- **Ensaio sob Pressão.** Os erros são avaliados ao fim, em lote, mantendo o teto e a prioridade do item 3.

---

## 5. Avaliador de Nivelamento Inicial CEFR (Onboarding — `CEFR_ASSESSMENT_SYSTEM_PROMPT`)

- **Especificação Canônica (Fonte de Verdade):**
  - *System Instruction:* `docs/levelCEFR/prompt.md`, replicada **byte-a-byte** na constante `CEFR_ASSESSMENT_SYSTEM_PROMPT` (`services/cognitive-engine/src/features/cefr_assessment/prompts.py`).
  - *Structured Output Schema:* `docs/levelCEFR/JSONSchema.md`, validado por `CefrEvaluationOutput` (`ConfigDict(extra="forbid")`, 8 campos obrigatórios: `cefr_level`, `numeric_score`, `confidence_score`, `word_count`, `criteria_breakdown`, `gating_caps_triggered`, `detected_errors`, `next_focus_pt`).
- **Parâmetros por Família de Modelo (`GeminiInteractionsClient._create_structured_sync`):**
  - **`gemini-3.5-*` (ex.: `gemini-3.5-flash-lite`):** envia `temperature=0.15` + `thinking_level` configurado (`"minimal"` por padrão) em `generation_config`.
  - **`gemini-4*` e `gemini-3.6*` / `gemini-3.7*` / `gemini-3.8*`:** omite `temperature` (depreciado/ignorado pela família 4 / 3.6+, evitando warnings de header) e ajusta `thinking_level="minimal"` para `thinking_level="low"`.
- **Regras de Modalidade & Pós-Calibração Anti-Inflação (`CefrAssessmentService`):**
  - `input_modality`: `"text"` avalia pontuação, ortografia e registro; `"audio_transcript"` não penaliza capitalização ou ausência de pontuação de ASR.
  - Pós-calibração determinística no backend sobre `user_response`:
    - `word_count < 20`: limita `cefr_level` ao teto `"B1"` (`numeric_score <= 59`), `confidence_score <= 0.40` e registra o motivo em `gating_caps_triggered`.
    - `20 <= word_count <= 49`: limita `confidence_score` ao intervalo `[0.45, 0.70]`.
    - `word_count >= 50`: limita `confidence_score` ao intervalo `[0.75, 0.95]`.
  - Cada item válido de `detected_errors` é vetorizado e deduplicado (`min_cosine=0.92`) em `learning_units` como `ErrorNode` (`origin_mode="cefr_onboarding"`, `memory_stage="declarative"`, `feedback_state="detected"`, `FSRSCardState` inicial), atualizando `cefr_band`, `cefr_profile` e `onboarding_completed=True` no perfil do usuário.

---

## 6. Adendo de Adaptação para Perfil TAB (`cognitive_profile == "tab_support"`)

Especificação canônica das instruções condicionais e parâmetros enviados à Gemini API quando `user.cognitive_profile == "tab_support"` (`docs/pedagogy-engine.md` §6; implementação em `core/gemini_client.py` e `features/session_orch/tab_adaptation.py`). Este adendo **não** altera `CEFR_ASSESSMENT_SYSTEM_PROMPT` (§5) no fluxo de onboarding (a escolha do perfil ocorre pós-CEFR) e nunca expõe termos psiquiátricos ou diagnósticos clínicos na interface ou nas saídas ao aprendiz (Chau et al., 2026).

### 6.1 Contrato `TabPromptContext` e Parâmetros Dinâmicos Injetados

Quando `cognitive_profile == "tab_support"`, `build_tab_prompt_context(adaptation)` projeta `TabSessionAdaptationDTO` para `TabPromptContext` (`ConfigDict(extra="forbid")`), passando-o a `generate_production_scenario`, `analyze_production` e `generate_stage1_hint`:

```python
class TabPromptContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    energy_mood_state: Literal["low_energy", "stable", "accelerated"] = "stable"
    single_category_focus: str | None = None
    sentence_starters: list[str] = Field(default_factory=list)
```

| Parâmetro de Contexto | Valores Permitidos (`tab_support`) | Origem / Regra Determinística |
| :--- | :--- | :--- |
| `cognitive_profile` | `"tab_support"` | `PATCH /api/v1/auth/preferences` (opt-in pós-CEFR) |
| `energy_mood_state` | `"low_energy" \| "stable" \| "accelerated"` | `CreateSessionRequest.energy_mood_state` (check-in pré-sessão) |
| `duration_minutes` | `5 \| 10 \| 15 \| 20 \| 30` | Suporta micro-sessão `5 min` (`60s / 180s / 60s`) |
| `single_category_focus` | `str \| None` (1 categoria predominante) | Saída de `apply_single_category_blocking()` (`max 2` alvos da mesma categoria) |
| `sentence_starters` | `list[str]` (`2–3` iniciadores concretos) | Saída de `build_sentence_starters()` ancorada no foco ou trilha |
| `semantic_clusters` | Até `3` `TabSemanticClusterDTO` (`<= 4` itens/grupo) | Saída de `build_semantic_clusters()` (Sweller, 2017; Ha et al., 2012) |
| `pacing_guard_active` | `true \| false` | `true` se `energy_mood_state == "accelerated"` OR `sessions_today >= 2` |
| `max_new_units_today` | `4` (ou `0` se `pacing_guard_active`) | `TAB_MAX_NEW_UNITS_PER_DAY = 4` (Ha et al., 2012 `Trial 1 = 5.08`) |
| `allow_gentle_recast` | `true` (`low_energy`) \| `false` (`stable`/`accelerated`) | Libera `detected → recast_shown` condicional com `supportive_note_pt` e `word_bank_cues` — **[v2: removido]** substituído por `gentle_hint = true` em `low_energy`: a pista vem primeiro, mais explícita e com apoio (p16) |
| **[v2]** `explicit_intensity_choice` | `true \| false` | Quando `true`, suspende `pacing_guard_active` naquela sessão e anexa `explicit_choice_warning` (p12, p13) |
| `ignore_latency_penalties` | `true` | Isenta latência/hesitação oral (`speaking`) e latência escrita (`writing`) no FSRS |

### 6.2 Bloco Injetado nas *System Instructions* (`_append_tab_system_instruction`)

Quando `tab_context is not None and tab_context.enabled`, `_append_tab_system_instruction(base_instruction, tab_context)` anexa dinamicamente à *system instruction* base (§3 e §4) o bloco abaixo:

```text
### COGNITIVE ACCESSIBILITY (TAB SUPPORT)
- Energy/mood state: {tab_context.energy_mood_state}.
- Single focus for this block: {focus_text}.
- Optional sentence starters: {starters_text}.
- Use plain language and short single-clause questions (one question per turn).
- Keep strictly 1 focus per block; avoid multi-part nested questions.
- Maintain a warm, welcoming tone that normalizes lexical blocking or pauses and encourages paraphrasing or circumlocution with simpler words.
```

### 6.3 Diretrizes Pedagógicas por Papel (Interlocutor Bloco 2 vs. Avaliador Bloco 3)

1. **Interlocutor & Gerador de Cenário `i+1` (Bloco 2):**
   - ***Plain Language* e Zero Redundância (Chau et al., 2026; Sweller, 2017):** Sentenças curtas em cláusula única; exatamente **1 pergunta por turno**, proibindo perguntas compostas/aninhadas.
   - ***Single-Category Blocking* e Iniciação Verbal (Sakın et al., 2026):** Manter estritamente `1` único foco (`single_category_focus`) por bloco, oferecendo os `sentence_starters` de apoio e agrupamentos semânticos de `3–4` expressões antes de cobrar produção livre.
   - **Decomposição em Passos (*Step-by-Step Scaffolding* — Veeh et al., 2017):** Quebrar narrativas STAR (`hr_interview`) ou decisões de arquitetura (`tech_interview`) em passos sequenciais de no máximo `3–4` elementos informacionais.
   - **Normalização de Bloqueio Lexical & Paráfrase (Chau et al., 2026; Veeh et al., 2017):** Encorajar explicitamente circunlocução e paráfrase em palavras simples quando houver bloqueio (*"trouble finding words"*), com estilo de interlocutor calmo e baixa exposição social.
   - **Trava Anti-Hipomania (`pacing_guard_active == true`):** Como `apply_single_category_blocking` devolve `[]` (`target_items = []`) e `max_new_units_today = 0`, restringir o cenário exclusivamente ao pool consolidado (`consolidated_items`), sem introduzir estruturas inéditas nem desafios aceleradores.

2. **Avaliador Multimodal & Pistas Corretivas (Bloco 3 — Complemento a `EVALUATOR_SYSTEM_PROMPT_V1`):**
   - **Qualidade Semântica acima de Contagem Bruta e Velocidade (Sakın et al., 2026; Veeh et al., 2017):** Transcrever hesitações (`uh`, `um`) apenas para telemetria passiva; não classificar pausas ou frases mais curtas como erro quando a equivalência conceitual (Chau et al., 2026) estiver preservada.
   - **Normalização & Proibição de Supergeneralização (Veeh et al., 2017; Rotenberg et al., 2025):** Em `generate_stage1_hint`, `analyze_production` e `supportive_note_pt`, adotar tom acolhedor sem afirmações absolutistas (*"always"*, *"never"*, *"basic mistake"*).
   - **Preservação do `HintLeakGuard` em `stable`/`accelerated`:** Em `allow_gentle_recast == False`, `hint_prompt`, `supportive_note_pt` e `word_bank_cues` passam obrigatoriamente pelo filtro anti-vazamento contra `target_correction` (proibido vazar a forma-alvo ou incluir tradução direta PT-BR, mantendo `NoticingAnnotationBatch.allow_direct_translation == False`).

### 6.4 Matriz de Overrides de Prompt por Estado (`standard` vs. `tab_support`)

| Dimensão | `standard` (Padrão) | `tab_support` (`stable`) | `tab_support` (`low_energy`) | `tab_support` (`accelerated` / `>=2` sessões) |
| :--- | :---: | :---: | :---: | :---: |
| **Durações permitidas (`min`)** | `10, 15, 20, 30` | **`5, 10, 15, 20, 30`** | **`5, 10, 15, 20, 30`** | **`5, 10, 15, 20, 30`** |
| **Piso de sessão válida (speaking / writing)** | `60s` / `50` palavras | `60s` / `50` (`20s` / `35` em `5 min`) | **`20s` / `35` palavras** | `60s` / `50` (`20s` / `35` em `5 min`) |
| **Alvos `+1` bloqueados (`apply_single_category_blocking`)** | Até `3` categorias distintas | **`<= 2` itens de `1` categoria** | **`<= 2` itens de `1` categoria** | **`0` alvos novos (`[]`)** |
| **Teto de novos itens/dia (`AtomicIngestionPipeline`)** | `6` | **`4`** | **`4`** | **`0` (`pacing_guard_active`)** |
| **Etapa 1 do Feedback (`dispatch_stage1_prompt`)** | `Prompt` padrão | **`Prompt` + `supportive_note_pt` + `word_bank_cues`** | ***Recast* gentil imediato (`allow_gentle_recast=True`)** | `Prompt` leve + `supportive_note_pt` (`0` novos) |
| **Penalidade FSRS por latência (`ignore_latency_penalties`)** | `False` | **`True`** | **`True`** | **`True`** |
| **Grace period do *Streak* (`streak_grace_days`)** | `0` dias | **`3` dias** | **`3` dias** | **`3` dias** |

**[v2 — modelo] Mudanças nesta matriz:**
- **Durações.** São estimativas, sem relógio, e incluem `5 min` para **todos** os perfis.
- **Piso de sessão válida.** Removido: qualquer prática conta.
- **Etapa 1 em `low_energy`.** Passa a ser **pista leve com apoio**, em vez do *Recast* gentil imediato.
- **Coluna `accelerated` / `>=2` sessões.** É o **padrão**, que a escolha explícita (`explicit_intensity_choice`) suspende, com aviso.
- **Grace period.** Vale `3` dias (configurável) também em `standard`.
- **Estado do dia.** É informado **uma vez por dia**, não a cada sessão.

---

## 7. Curadoria Musical "Detetive de Contexto" & Focus on Form (`MUSIC_EXCERPT_CURATOR_PROMPT`)

Especificação do modo **Treino com Música** (`features/music_immersion/`, documentado cientificamente em `docs/research/music-neuroscience-sla.md`).

### 7.1 Diretrizes Pedagógicas Invioláveis
1. **Seleção do Alvo:** Escolher `1` expressão idiomática, *phrasal verb*, gíria ou colocação natural inferível pelo contexto narrativo/emocional do trecho (evitar palavras isoladas básicas como `"love"`/`"happy"` ou metáforas indecifráveis).
2. **Desafio de Inferência (*Generation Effect*):** `1` pergunta objetiva e `3` alternativas plausíveis (1 correta contextualmente + 2 distratores armadilha, ex.: tradução literal ao pé da letra). O backend embaralha determinísticamente a ordem das alternativas recalculando `correctIndex`.
3. ***Focus on Form* & Fala Cantada:** `formNote` curto (máximo 2 frases) + lista `spokenToStandard` apontando contrações/fala conectada presentes no trecho (`"gonna" → "going to"`, `"wanna" → "want to"`, `"ain't"`, `"'cause"`).
4. **Janela Temporal (`6–15 s`):** `startSeconds = firstLine.time - 2`, `endSeconds = lastLine.time + 2`, clampados deterministicamente no intervalo `6 <= (endSeconds - startSeconds) <= 15` dentro da duração da faixa.

### 7.2 Contrato Structured Output (`MusicCurationOutput`)
- **Modelo / API:** `GeminiInteractionsClient` (`interactions.create` com `response_format` JSON schema derivado de Pydantic `MusicCurationOutput`).
- **Schema:** `selectedExcerpts[]` contendo `startSeconds`, `endSeconds`, `lines[{time, text}]`, `target{phrase, type, register, spokenToStandard[{spoken, standard}]}`, `detectiveChallenge{question, options[3], correctIndex, contextClue, formNote}`.
- **Adaptação por CEFR e TAB:** Quando `cefr_band in {"A1", "A2"}` ou `tab_context.enabled == True`, priorizar trechos de `2–4` linhas com pistas contextuais transparentes, perguntas em português acessível e zero metalinguagem obscura em `formNote`.

### 7.3 [v2 — modelo] Papel do Treino com Música no Domínio (p5, p12, p20, p28)
- **Ponte para a fala.** Depois do desafio, ofereça uma tarefa curta de fala: completar o trecho em voz alta ou dizer uma frase própria com a expressão. O convite segue as regras de incentivo gradual (`pedagogy-engine.md` §7.2).
- **Múltipla escolha como degrau.** O `detectiveChallenge` de 3 alternativas serve para itens recém-vistos. Nas revisões seguintes da mesma expressão, a tarefa passa a ser de evocação, sem opções.
- **Expressão só com frase própria.** Ouvir, acertar a múltipla escolha ou cantar junto **não** cria `ActiveChunk`. A expressão só vira Expressão quando o aprendiz a usa corretamente numa frase própria.
- **Escolha explícita.** Se o aprendiz preferir manter só múltipla escolha, a escolha é respeitada, com aviso (`explicit_choices.kind = "multiple_choice_only"`).
