# Especificação de Prompts, Modelos Gemini e Parâmetros FSRS (`v1.0`)

Registro canônico versionado (obrigatório conforme `CLAUDE.md` §7.3). Qualquer alteração em parâmetros do `py-fsrs`, modelos Gemini ou *system instructions* pedagógicas deve atualizar este arquivo na mesma mudança.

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

---

## 2. Modelos Gemini API (`google-genai >= 3.2.0` — Interactions API v1)

| Finalidade | Modelo Oficial | Configuração Obrigatória |
| :--- | :--- | :--- |
| Geração de cenários `i+1` e avaliação multimodal (áudio `.webm`/`.wav` e texto) | `gemini-3.5-flash-lite` (`thinking_level: minimal`, `< 4s` SLA; `GEMINI_MODEL` configurável) | `client.interactions.create(..., response_format={"type": "text", "mime_type": "application/json", "schema": Model.model_json_schema()}, generation_config={"thinking_level": "minimal"})` |
| Embeddings semânticos de unidades atômicas e tópicos | `gemini-embedding-001` | `client.models.embed_content(..., config=types.EmbedContentConfig(output_dimensionality=768))` |
| Voz do entrevistador / interlocutor (Speaking Studio — Fatia 2) | `gemini-3.8-flash-lite-tts` | `audio/wav` unário com `annotations=[{"type": "speech_metadata", "style": persona_style}]` |

---

## 3. System Instructions por `session_mode` × `session_track`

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
