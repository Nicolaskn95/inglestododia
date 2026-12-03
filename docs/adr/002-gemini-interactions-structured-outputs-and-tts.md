# ADR-002: Padronização na Gemini Interactions API v1 (`google-genai >= 3.2.0`), Structured Outputs, Embeddings 768d e TTS com DI Explícita

- **Status:** Aceita
- **Data:** 2026-12-02
- **Decisores:** Arquitetura de IA & Auditoria Pedagógica (`services/cognitive-engine`)
- **Documentos Relacionados:** `docs/prompts-spec.md`, `docs/pedagogy-engine.md`, `docs/PRD.md`, `CLAUDE.md`

---

## 1. Contexto

O microsserviço `services/cognitive-engine` depende da **Gemini API** para três funções críticas no loop cognitivo:

1. **Geração de cenários `i+1` e análise multimodal (áudio `.webm`/`.wav` e texto):** precisa responder em `< 4s` para áudios de até 60s com **100% de confiabilidade de schema** (validação Pydantic v2 antes de atingir banco ou frontend), classificando até 3 erros de maior alavancagem pedagógica e separando `hint_prompt` (Etapa 1) de `target_correction` (retido no servidor até Etapa 2).
2. **Vetorização semântica (Embeddings):** geração de vetores densos de `768` dimensões para unidades atômicas (`ErrorNode`, `ActiveChunk`, `EpisodicSummary`) e consultas de tópico `i+1`.
3. **Síntese de voz (TTS):** geração de áudio leve (`audio/wav`) para perguntas do entrevistador/interlocutor no *Speaking Studio* com controle estilístico por persona.

Além disso, os guardrails pedagógicos exigem que **toda a suíte de testes (`pytest`) rode 100% offline e de forma determinística**, incluindo simulação explícita de modelos tentando vazar `target_correction` dentro de `hint_prompt`.

---

## 2. Decisão

### 2.1 SDK Oficial e Interactions API v1
Adotamos exclusivamente o SDK `google-genai >= 3.2.0` operando sobre a **Interactions API v1** (`client.interactions.create(...)`) para geração e análise multimodal, proibindo uso de SDKs depreciados (`google-generativeai`) ou endpoints legados (`generateContent`) fora das operações de embedding dedicadas.

### 2.2 Catálogo Canônico de Modelos (`docs/prompts-spec.md` v1.0)

| Capacidade | Modelo Oficial | Invocação & Contrato Obrigatório |
| :--- | :--- | :--- |
| Cenários `i+1` & Avaliação Multimodal (áudio/texto) | `gemini-3.5-flash-lite` (`thinking_level: minimal`, `< 4s` SLA; configurável via `GEMINI_MODEL`) | `client.interactions.create(..., response_format={"type": "text", "mime_type": "application/json", "schema": Model.model_json_schema()}, generation_config={"thinking_level": "minimal"})` |
| Embeddings Semânticos (768d) | `gemini-embedding-001` | `client.models.embed_content(..., config=types.EmbedContentConfig(output_dimensionality=768))` |
| Voz do Interlocutor (TTS) | `gemini-3.8-flash-lite-tts` | Saída `audio/wav` unária com `annotations=[{"type": "speech_metadata", "style": persona_style}]` |

### 2.3 Chamada Única + Defesa em Profundidade contra Vazamento Pedagógico
Para cumprir o SLA de latência (`< 4s` em áudios de 60s) sem abrir mão do guardrail de Lyster & Saito (proibição de correção direta na 1ª tentativa):

1. A chamada de análise à Gemini API retorna `hint_type`, `hint_prompt`, `target_correction` e `contrastive_explanation` em um único payload JSON validado por Pydantic v2 (`Structured Outputs`).
2. O backend **nunca** serializa o modelo de domínio diretamente nas rotas HTTP:
   - Na Etapa 1 (`attempt_count == 1`), o roteador emite exclusivamente `Stage1PromptResponse` (`ConfigDict(extra="forbid")`), cujo schema **não possui** os campos `target_correction` ou `contrastive_explanation`.
   - Antes da emissão, o `HintLeakGuard` valida determinística e sincronamente se `normalize(target_correction)` ou o diff corretivo contíguo $\Delta_{\text{target}}$ vazou em `hint_prompt`. Em caso positivo, descarta o texto do modelo e substitui instantaneamente pelo template fallback indexado por `error_category` (0 ms de latência extra).
   - O `FeedbackResponseGuard` executa asserção final bloqueando qualquer resposta com `attempt_count <= 1` que contenha `target_correction`.

### 2.4 Injeção de Dependência Explícita (Ports & Adapters)
Todos os clientes externos são isolados atrás de `Protocol`s explícitos injetados via FastAPI `Depends`:
- `GeminiPort`: abstrai verificação de tentativas (`verify_attempt`), geração de cenários, avaliação multimodal e síntese TTS.
- `EmbeddingPort`: abstrai geração de embeddings `768d` (`embed_text` / `embed_batch`).
- `ClockPort`: abstrai tempo UTC (`now_utc`) para determinismo de FSRS e idempotência intradia.

Nos testes automatizados (`services/cognitive-engine/tests/conftest.py`), `app.dependency_overrides` substitui essas portas por `LeakingGeminiStub`, `DeterministicEmbeddingStub` e `FrozenClock`, garantindo execução 100% offline sem `GEMINI_API_KEY`.

---

## 3. Alternativas Consideradas

| Alternativa | Motivo da Rejeição |
| :--- | :--- |
| **Duas chamadas separadas ao LLM** (1ª gera só pista, 2ª gera recast se o usuário errar) | Dobra latência percebida, aumenta custo e cria risco de divergência entre a pista apresentada na Etapa 1 e a correção esperada na Etapa 2. |
| **Confiar apenas no System Prompt contra vazamento de `target_correction`** | Modelos generativos podem ocasionalmente vazar a forma flexionada no texto da pista; guardrails pedagógicos invioláveis exigem validação determinística em código (`HintLeakGuard` + DTOs discriminados). |
| **Embeddings de 3072 dimensões** | Quadruplica consumo de memória no índice `$vectorSearch` local sem ganho mensurável para unidades atômicas curtas (`<= 150` tokens). |
| **Instanciar `genai.Client()` globalmente dentro dos casos de uso** | Impossibilita testes offline determinísticos e acopla domínio à infraestrutura externa, violando `CLAUDE.md` §3.2. |

---

## 4. Consequências

### Positivas
- **Zero parsing frágil:** 100% das respostas da Gemini API passam por `response_format` + validação Pydantic v2.
- **Testabilidade determinística:** O `LeakingGeminiStub` comprova em CI que, mesmo sob falha adversarial do LLM, `target_correction` nunca chega ao frontend na Etapa 1.
- **Latência previsível:** Análise multimodal em chamada única + fallback determinístico local em caso de vazamento.

### Riscos e Mitigações
- **Risco:** Evolução de versões dos modelos Gemini ou alterações nos schemas de saída quebrarem o contrato.
  - **Mitigação:** Versionamento obrigatório em `docs/prompts-spec.md` (`CLAUDE.md` §7.3), validação estrita de schema Pydantic e separação total entre DTOs internos da Gemini API e DTOs públicos da API FastAPI.
- **Risco:** Indisponibilidade momentânea de TTS no *Speaking Studio*.
  - **Mitigação:** A pergunta em texto é sempre entregue junto ao envelope de áudio; o frontend degrada graciosamente exibindo o texto sem bloquear a gravação da resposta do usuário.

---

## 5. Referências

- `docs/prompts-spec.md` — Catálogo canônico de modelos Gemini e System Instructions (`v1.0`).
- `docs/pedagogy-engine.md` — Seções 1.3 (Trava de Backend em 4 camadas) e 1.4 (Taxonomia de `hint_prompt` e Templates de Fallback).
- `CLAUDE.md` — Seções 2, 3.2, 3.3 e 4.
