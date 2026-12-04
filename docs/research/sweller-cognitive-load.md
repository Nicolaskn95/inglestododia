# Teoria da Carga Cognitiva no Ensino de Inglês como L2 para Adultos — Sweller (2017)

## 1. Tese Central e Evidência Empírica
Sweller (2017) aplica a **Teoria da Carga Cognitiva** (*Cognitive Load Theory*, CLT) e a psicologia educacional evolucionária ao ensino de inglês como segunda língua (ESL) para adultos, refutando a eficácia de procedimentos puramente "naturalísticos" de imersão nessa população:
- **Conhecimento Biologicamente Primário vs. Secundário (Geary, 2012; Geary & Berch, 2016):** Ouvir e falar a língua materna (L1) na infância constituem conhecimento **biologicamente primário**, adquirido sem esforço consciente nem instrução explícita. Em contrapartida, aprender ouvir/falar uma segunda língua (L2) na idade adulta — assim como ler e escrever tanto em L1 quanto em L2 — constitui conhecimento **biologicamente secundário**, exigindo **esforço consciente do aprendiz e instrução explícita** do instrutor (*"Little will be learned solely by immersion"*, p. 6).
- **Base Empírica da Arquitetura Cognitiva:** As recomendações instrucionais derivam diretamente das restrições da memória de trabalho (*working memory*, WM) e dos mecanismos da memória de longo prazo (*long-term memory*, LTM), e o autor enfatiza que tais recomendações da CLT foram extensivamente testadas em **ensaios clínicos randomizados controlados** (*randomised, controlled trials*, Sweller, 2015, 2016; Sweller, Ayres, & Kalyuga, 2011; Kirschner, Sweller, & Clark, 2006). *(Nota de escopo: por ser um artigo teórico e de síntese instrucional, o texto não reporta novos dados experimentais originais nem valores de $N$ ou $p$ próprios).*
- **Objetivo Central da Instrução:** Facilitar o armazenamento de conhecimento específico de domínio na LTM (*Information-store principle*), respeitando os limites severos de capacidade e duração da WM durante o processamento de informação inédita.

## 2. Mecanismos e Taxonomias
**Cinco Princípios da Arquitetura Cognitiva Humana (Sweller & Sweller, 2006):**
1. ***Information-store principle*:** A competência em qualquer área, incluindo L2, é fortemente determinada pela quantidade de informação armazenada na LTM (Ericsson & Charness, 1994; Nandagopal & Ericsson, 2012).
2. ***Borrowing and reorganising principle*:** Conhecimento secundário é obtido principalmente de outras pessoas — lendo o que escrevem e ouvindo o que dizem — e reorganizado ao se combinar com conhecimento prévio na LTM; logo, aprender L2 exige instrução escrita ou falada copiosa e explícita.
3. ***Randomness-as-genesis principle*:** Na ausência de conhecimento prévio completo, o aprendiz precisa recorrer à geração e teste aleatórios (*generate and test*), processo lento, impreciso e custoso. Quanto maior o conhecimento prévio armazenado, menor a dependência de geração aleatória.
4. ***Narrow limits of change principle*:** Ao lidar com informação inédita do ambiente, a WM sofre gargalo extremo de capacidade e duração para evitar explosão combinatória do *randomness-as-genesis*. Sentenças facilmente analisadas na L1 podem impor carga impossível à WM na L2.
5. ***Environmental organising and linking principle*:** Embora severamente limitada para informação nova, a WM **não possui limites conhecidos** ao processar informação familiar recuperada da LTM via sinais ambientais, permitindo ações complexas sem sobrecarga.

**Efeitos Instrucionais Específicos para Adultos em L2:**
1. **Instrução Explícita vs. Indução Não Guiada:** Apresentar explicitamente gramática e vocabulário (*borrowing*) em vez de exigir que adultos induzam regras por conta própria (*randomness-as-genesis*).
2. **Separação de Conteúdo Curricular:** Evitar exigir de iniciantes adultos a aprendizagem simultânea de L2 e de outras áreas disciplinares inéditas (ex.: ciências ou história).
3. ***Split-Attention Effect*:** Ocorre quando múltiplas fontes precisam ser integradas mentalmente à distância. Apoios lexicais necessários devem ser integrados fisicamente junto ao trecho original ou revelados por clique na palavra — nunca forçando busca em dicionário separado.
4. ***Redundancy Effect*:** Informação desnecessária (como tradução de item já conhecido) ainda é processada e consome carga cognitiva desnecessária; quando dispensável, deve ser eliminada em vez de integrada.
5. ***Expertise-Reversal Effect*:** Desenhos instrucionais eficazes para novatos (como apoios integrados e exclusão de imersão pura) perdem eficácia e tornam-se disfuncionais conforme a proficiência aumenta; na fase avançada, elimina-se o suporte redundante e a imersão passa a ser produtiva.

## 3. Limiares e Parâmetros Quantitativos
- **Capacidade de retenção temporária da WM (informação inédita):** cerca de **7 itens** simultâneos (Miller, 1956).
- **Capacidade de processamento simultâneo na WM (informação inédita):** apenas **3 a 4 itens** de informação ao mesmo tempo (Cowan, 2001).
- **Duração da informação na WM sem ensaio (*rehearsal*):** aproximadamente **15 a 20 segundos** (p. 7).
- **Capacidade da LTM e do processamento de esquemas familiares (LTM $\to$ WM):** **sem limite conhecido** (*no known limits*, p. 7–8).

## 4. Anti-Padrões (O que destrói o aprendizado segundo o estudo)
1. **Imersão naturalística pura ou descoberta não guiada para adultos iniciantes:** Obriga o aprendiz a gerar fala/escrita via *randomness-as-genesis* sem base em LTM, produzindo texto impreciso e sobrecarga de WM.
2. **Atenção dividida (*split-attention*):** Exigir busca em dicionários externos, abas separadas ou fontes desconexas para compreender vocabulário ou regras necessárias à tarefa.
3. **Sobrecarga dupla simultânea (L2 + conteúdo conceitual inédito):** Impor complexidade temática inédita enquanto a língua ainda sobrecarrega os 3–4 slots de processamento da WM.
4. **Redundância e estagnação de andaimes (*redundancy* & *expertise-reversal*):** Manter apoios/glosas quando a estrutura já está consolidada na LTM ou negar prática imersiva quando o usuário já atingiu alta proficiência.

## 5. Tradução para Regras de Backend
- **FastAPI:** Enforçar teto de novidade por micro-bloco alinhado aos **3–4 itens** processáveis na WM (Sweller, 2017), entregar pistas/explicações ancoradas diretamente ao `span` ativo na mesma resposta da sessão (zero busca em telas externas — anti-*split-attention*) e desacoplar complexidade temática de complexidade gramatical para iniciantes ou perfis de sobrecarga cognitiva.
- **MongoDB Atlas Local (`$vectorSearch`):** Classificar unidades em `learning_units` por estágio de consolidação (`retrievability >= 0.90` e `memory_stage == "procedural"` vs. `active`/`novel`) para manter `85%–90%` do contexto em esquemas familiares da LTM (*Environmental organising and linking principle*, sem custo de WM) e restringir itens inéditos ao limite processável na sessão.
- **FSRS:** Usar o progresso de `stability` ($S$) e `reps` para acionar progressivamente o *expertise-reversal effect*: retirar suportes explícitos (como prefixos de modelagem ou *recasts* antecipados) conforme a unidade se aproxima da consolidação, evitando redundância cognitiva em usuários avançados.
- **Gemini API:** Instruir os prompts a fornecer modelos explícitos e decomposição clara antes de exigir produção sobre estruturas novas (*borrowing and reorganising*), gerar explicações contrastivas curtas em *plain language* inline (suporte integrado sem redundância) e calibrar o grau de imersão/andaime conforme `cefr_band` e `cognitive_profile` do usuário.
