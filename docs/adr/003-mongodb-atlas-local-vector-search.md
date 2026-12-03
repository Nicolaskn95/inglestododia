# ADR-003: MongoDB Atlas Local (`$vectorSearch` 768d), PyMongo Async (`AsyncMongoClient`), Paridade Cosseno e Lock Atômico

- **Status:** Aceita
- **Data:** 2026-12-02
- **Decisores:** Arquitetura de Dados & Motor Cognitivo (`services/cognitive-engine`)
- **Documentos Relacionados:** `docs/pedagogy-engine.md`, `docs/PRD.md`, `CLAUDE.md`, `docs/adr/001-unified-rag-fsrs-core.md`

---

## 1. Contexto

O motor cognitivo precisa executar quatro operações acopladas com consistência forte e baixa latência em ambiente local via Docker Compose (privacidade total, sem serviços proprietários externos além da Gemini API):

1. **Persistência documental polimórfica** de unidades atômicas (`ErrorNode`, `ActiveChunk`), resumos episódicos (`EpisodicSummary`), logs append-only de revisão FSRS (`review_logs`), sessões (`sessions`), eventos de fricção afetiva (`affective_friction_events`) e transcrições brutas isoladas (`session_transcripts`).
2. **Busca vetorial híbrida + pré-filtragem FSRS** sobre embeddings de `768` dimensões (`gemini-embedding-001`), combinando similaridade semântica com retrievability dinâmica (lei de potência FSRS) e diversidade por categoria gramatical (`category_rank`).
3. **Deduplicação vetorial determinística** com limiares exatos em escala de similaridade de cosseno ($\cos \ge 0.92$ para `ErrorNode`, $\cos \ge 0.90$ para `ActiveChunk`).
4. **Controle de concorrência estrito** na máquina de estados de feedback corretivo para impedir que envios duplicados (*double-submit*) saltem da Etapa 1 para a Etapa 2 expondo `target_correction`.

---

## 2. Decisão

### 2.1 MongoDB Atlas Local (`mongodb/mongodb-atlas-local:latest`)
Adotamos a imagem oficial `mongodb/mongodb-atlas-local:latest` no `docker-compose.yml`, provendo MongoDB + processo `mongot` com suporte nativo a `$vectorSearch` em ambiente 100% local.

- **Índice Vetorial (`learning_units_vector_idx`):**
  - `type: "vectorSearch"`, `path: "embedding"`, `numDimensions: 768`, `similarity: "cosine"`.
  - Campos de pré-filtro nativos: `user_id`, `unit_type`, `noticed`, `feedback_state`, `memory_stage`, `target_reached`, `error_category`.
- **Índice B-Tree Composto (`learning_units`):**
  - `(user_id, unit_type, feedback_state, fsrs.target_reached, fsrs.due_at)` para consultas FSRS rápidas de aquecimento e telemetria.
- **Anti-Poluição Vetorial (Separação Física):**
  - Transcrições brutas e textos completos são salvos exclusivamente na coleção `session_transcripts` (sem campo `embedding` e sem índice `$vectorSearch`).
  - Qualquer tentativa de indexar payload fora de `{ErrorNode, ActiveChunk, EpisodicSummary}` ou com `> 150` tokens lança `VectorPollutionError`.

### 2.2 Driver Oficial PyMongo Async (`AsyncMongoClient`)
Utilizamos o driver nativo assíncrono `pymongo.AsyncMongoClient` (alinhado ao ecossistema FastAPI/asyncio, sem dependência de `motor` em depreciação), encapsulado atrás do contrato `MemoryRAGRepositoryPort`:
- Em produção: `MongoMemoryRAGRepository` executa pipelines de agregação `$vectorSearch` + `$setWindowFields` em paralelo via `asyncio.gather` (Pipeline A `target_i_plus_1` e Pipeline B `consolidated_i`), injetando `fsrs_factor` (`19.0 / 81.0`) e `fsrs_decay` (`-0.5`) diretamente do `FSRSSchedulerPort` ativo para paridade numérica com `py-fsrs`.
- Em testes unitários/contrato: `InMemoryMemoryRAGRepository` implementa exatamente a mesma matemática de busca, deduplicação, ordenação determinística (desempate por `_id ASC`) e transições atômicas sem depender de rede ou Docker.

### 2.3 Invariante Matemática de Conversão do `vectorSearchScore`
O estágio `$vectorSearch` do MongoDB Atlas com `similarity: "cosine"` normaliza o escore para o intervalo $[0, 1]$ segundo:

$$\text{vectorSearchScore} = \frac{1 + \cos(u, v)}{2}$$

Para preservar paridade matemática exata com $\cos(u, v) \in [-1, 1]$ e com os limiares da especificação pedagógica, **toda** leitura de score vetorial aplica explicitamente a transformação inversa `vector_score_to_cosine`:

$$\cos(u, v) = 2.0 \times \text{vectorSearchScore} - 1.0$$

Pontos de verificação canônicos validados em teste unitário:
- `vectorSearchScore = 0.96` $\rightarrow$ `cosine = 0.92` (limiar de deduplicação/MERGE de `ErrorNode`)
- `vectorSearchScore = 0.95` $\rightarrow$ `cosine = 0.90` (limiar de deduplicação/MERGE de `ActiveChunk`)
- `vectorSearchScore = 0.50` $\rightarrow$ `cosine = 0.00` (vetores ortogonais)
- `vectorSearchScore = 1.00` $\rightarrow$ `cosine = 1.00` (vetores idênticos)
- `vectorSearchScore = 0.00` $\rightarrow$ `cosine = -1.00` (vetores opostos)

### 2.4 Lock Atômico via `find_one_and_update`
Todas as transições de estado do `feedback_loop` executam mutação atômica condicional em `learning_units`:

```python
filter_doc = {
    "_id": str(error_node_id),
    "user_id": str(user_id),
    "feedback_state": expected_state,
    "attempt_count": expected_attempt_count,
}
```

Se duas requisições concorrentes (*double-submit*) tentarem submeter a 1ª tentativa simultaneamente, apenas a primeira casa a pré-condição atômica; a segunda encontra `None` e falha de forma segura (`InvalidStateTransitionError` / conflito) sem saltar estágios nem vazar `target_correction`. O servidor é a única fonte de autoridade sobre `attempt_count` e `feedback_state`.

---

## 3. Alternativas Consideradas

| Alternativa | Motivo da Rejeição |
| :--- | :--- |
| **PostgreSQL + `pgvector`** (referenciado nos resumos exploratórios iniciais em `docs/research/`) | Exige modelagem relacional mais rígida para unidades atômicas polimórficas + subdocumentos FSRS/exemplos FIFO, além de separar pré-filtragem vetorial e agregação de janelas em queries mais verbosas para o protótipo de fatias verticais. |
| **Banco Vetorial Separado (Qdrant/Milvus/Pinecone) + Banco Documental/Relacional** | Introduz consistência eventual entre estado FSRS (`noticed`, `feedback_state`, `target_reached`) e o índice vetorial, criando risco de vazar unidades não notadas ou já resolvidas no contexto `i+1`. |
| **Driver `motor` sobre PyMongo** | Oficialmente descontinuado em favor do `AsyncMongoClient` nativo no `pymongo`. |
| **Comparar `vectorSearchScore` bruto contra `0.92` / `0.90` sem conversão** | Erro matemático silencioso: `vectorSearchScore = 0.92` corresponde a $\cos = 0.84$, causando falsos positivos agressivos na deduplicação de erros distintos. |

---

## 4. Consequências

### Positivas
- **Fonte única de verdade:** Estado FSRS, máquina de estados do feedback corretivo e índice vetorial coexistem no mesmo documento atômico.
- **Zero consistência eventual entre filtro e vetor:** Pré-filtros (`noticed=True`, `feedback_state != "resolved"`, `target_reached=False`) executam dentro do próprio estágio `$vectorSearch`.
- **Segurança contra concorrência:** `find_one_and_update` condicional elimina *race conditions* de *double-submit* na trava de 2 etapas.
- **Paridade matemática garantida:** Conversão explícita `2 * score - 1` garante comportamento idêntico entre MongoDB real e `InMemoryMemoryRAGRepository`.

### Riscos e Mitigações
- **Risco:** Consumo adicional de memória local do container `mongodb-atlas-local` devido ao processo `mongot`.
  - **Mitigação:** Uso restrito a embeddings `768d`, teto de unidades atômicas por sessão (máx. 3 `ErrorNode` + 3 `ActiveChunk` + 1 `EpisodicSummary`) e arquivamento automático (`is_archived = True`) de `EpisodicSummary` após 90 dias.
- **Risco:** Índice vetorial ausente no primeiro boot local.
  - **Mitigação:** Script/bootstrap idempotente em `services/cognitive-engine/src/core/indexes.py` cria `learning_units_vector_idx` e índices B-Tree na inicialização da aplicação.

---

## 5. Referências

- `docs/pedagogy-engine.md` — Seções 1.3 (Autoridade de estado via `find_one_and_update`), 3.2 (Pipelines `$vectorSearch` e Invariante Matemática do Score Cosseno) e 4 (Ingestão Atômica).
- `CLAUDE.md` — Seções 2 e 4 (RAG Atômico Anti-Poluição).
- MongoDB Atlas Vector Search Documentation (`similarity: "cosine"` score normalization formula).
