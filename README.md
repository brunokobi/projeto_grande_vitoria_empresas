<div align="center">

# 🗺️ Dataset de Empresas da Grande Vitória (ES)

### A base aberta mais completa de empresas ativas do Espírito Santo — pronta para prospecção, pesquisa e análise de mercado.

**367 mil empresas ativas** de **7 municípios**, cruzando dados cadastrais, **sócios**, jurídicos, sanções, dívida ativa, infrações ambientais, **flags de risco** (trabalho escravo, CEPIM, leniência) e **due diligence dos sócios** (dívida ativa pessoal, sanções nacionais e internacionais, offshores) — tudo de **fontes públicas oficiais**. Com **mapa interativo**, **dashboard**, **API REST**, **MCP** (Claude) e **classificação de leads**.

<br>

[![Empresas](https://img.shields.io/badge/empresas%20ativas-367k%2B-2563eb?style=flat-square)](#)
[![Sócios](https://img.shields.io/badge/s%C3%B3cios-242k%2B-2563eb?style=flat-square)](#)
[![Municípios](https://img.shields.io/badge/munic%C3%ADpios-7-16a34a?style=flat-square)](#)
[![API](https://img.shields.io/badge/API-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)](#-consumir-o-dataset)
[![MCP](https://img.shields.io/badge/MCP-compat%C3%ADvel-8A2BE2?style=flat-square)](#-consumir-o-dataset)
[![Status](https://img.shields.io/badge/status-%F0%9F%9A%A7%20em%20constru%C3%A7%C3%A3o-f59e0b?style=flat-square)](#-projeto-em-construção)

<br>

<a href="https://github.com/sponsors/brunokobi">
  <img src="https://img.shields.io/badge/%E2%9D%A4%EF%B8%8F%20Apoiar%20este%20projeto-GitHub%20Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Apoiar no GitHub Sponsors" height="42">
</a>

<sub>Projeto aberto e sem fins lucrativos — seu apoio custeia o pipeline rodando 24/7 e o dataset atualizando sozinho a cada 2h.</sub>

<br><br>

### ⭐ Se este projeto te for útil, **deixe uma estrela** — leva 1 segundo, é de graça e ajuda demais a dar visibilidade ao trabalho!

</div>

---

## 🌐 Acesse online (sem instalar nada)

| | |
|---|---|
| 🖥️ **Dashboard** | **[empresas.brunokobi.tech](https://empresas.brunokobi.tech)** |
| 🔌 **API REST** | [empresas.brunokobi.tech/docs](https://empresas.brunokobi.tech/docs) |
| 🤖 **MCP** (Claude, Cursor, Windsurf, VS Code, Cline...) | `https://empresas.brunokobi.tech/mcp/` — instruções por cliente em **[MCP.md](MCP.md)** |
| 👤 **Cadastro grátis** (Google ou link por e-mail, sem senha) | **10 relatórios completos por mês** (visão 360º de uma empresa), a mesma cota no site, na API e no MCP |
| ⭐ **Planos** | Profissional (100 relatórios/mês, R$ 19,90 ou R$ 9,99/mês no anual) e Empresa (1.000/mês, R$ 79,90 ou R$ 59,99/mês no anual), pagos por Pix — botão **Ver planos** em "Minha conta" |
| 💛 **Apoie** | Pix (celular) `(27) 99945-2979` ou [GitHub Sponsors](https://github.com/sponsors/brunokobi) — botão **Apoiar** no site |

Busca, filtros, mapa, estatísticas e ranking de doações continuam livres, sem
cadastro. O relatório completo de cada empresa, a exportação Excel/PDF, as
notícias e os detalhes de processo pedem login. O banco completo continua
público para download no Release (ver "Começar em 1 comando"): rodando sua
própria instância, não há cota.

---

## ⚡ Começar em 1 comando

O dataset é distribuído como **GitHub Release** (não fica versionado no repo — mantém tudo leve). O script de setup usa o [uv](https://docs.astral.sh/uv/) para criar o ambiente com um Python 3.12 isolado (instalando o próprio uv se preciso), instalar dependências e **baixar o dataset** — **não precisa ter Python pré-instalado**, nem depende da versão que o sistema operacional já traz.

**Linux, macOS ou WSL:**

```bash
git clone https://github.com/brunokobi/projeto_grande_vitoria_empresas.git
cd projeto_grande_vitoria_empresas
bash setup.sh
source .venv/bin/activate
uvicorn api:app        # http://localhost:8000
```

**Windows (PowerShell nativo, sem precisar de WSL):**

```powershell
git clone https://github.com/brunokobi/projeto_grande_vitoria_empresas.git
cd projeto_grande_vitoria_empresas
powershell -ExecutionPolicy Bypass -File setup.ps1
.venv\Scripts\Activate.ps1
uvicorn api:app        # http://localhost:8000
```

Pronto: **dashboard** em `http://localhost:8000`, **API** em `/docs`, e o **MCP** detectado pelo Claude Code (`.mcp.json`).

> **Nota (LGPD).** Os dados vêm de fontes públicas oficiais, mas o dataset consolida dados de pessoas (nomes de sócios, CPF mascarado, endereços). Use de forma responsável e conforme a LGPD.

---

## 📸 Telas

<div align="center">

**Dashboard — lista, filtros e mapa interativo**

<img src="docs/dashboard.png" alt="Dashboard" width="100%">

**Visão 360º da empresa** — cadastro, sócios + rede, pendências detalhadas e mapa

<img src="docs/empresa-360.png" alt="Visão 360º da empresa" width="70%">

</div>

---

## 🚧 Projeto em construção

Em desenvolvimento ativo. Estado atual:

| Componente | Status |
|---|---|
| Cadastro (Receita) · **Sócios** · JUCEES | ✅ pronto (**366.995 empresas ativas** e **242.897 sócios** em produção — base de outubro/2026 da Receita, atualizada em 07/11/2026) |
| Dívida ativa **PGFN** (detalhada) | ✅ pronto — 3º trimestre/2026: **201.098 inscrições** em **39.586 empresas** |
| Sanções federais **CEIS/CNEP** + estaduais **TCEES** | ✅ pronto |
| Infrações **IBAMA** (detalhadas) | ✅ pronto |
| **CEPIM** (impedidas de verba federal) · **Acordos de Leniência** (CGU) | ✅ pronto (leniência: nenhum registro na base até agora) |
| **Lista Suja do trabalho escravo** (MTE) | ✅ pronto |
| **Mapa interativo** (MapLibre) + **satélite** na visão 360º | ✅ pronto |
| Geocodificação (coordenadas de todas as empresas) | ✅ **100% concluído em produção** (366.995/366.995 — empresas novas do mês são geocodificadas pelo cron mensal) |
| Processos judiciais (**DJEN/CNJ**, por nome da parte) | ✅ **~5,2 milhões de registros** em produção (15/11/2026), **todo o universo atual consultado** (empresas e sócios, 07/11/2026); **~94,8 mil empresas** aparecem como **ré** em processo próprio (sem contar homônimos descartados). Processos achados pelo **nome do sócio** ficam numa seção separada do modal, só de tribunais do ES (TJES, TRT17, TRF2, TRE-ES), e não contam como pendência da empresa |
| **🔎 Due diligence dos sócios** (dívida ativa pessoal, servidor federal, expulsões, Bolsa Família, embargos IBAMA, Banco Central, CVM, TCU, OFAC/ONU/Reino Unido, Offshore Leaks) | ✅ **novo** — seção no modal da empresa; sócios cruzados pelo **CPF mascarado + nome** (ou só nome, nas fontes sem CPF), sempre marcados como *possível correspondência*. Ex.: dívida ativa da União do próprio sócio em **24 mil empresas**. TCU e OFAC/ONU/Reino Unido ainda sem nenhum registro na base. A página de fontes (botão **?**) traz o critério de cada fonte e quantas empresas cada uma atinge |
| **📰 Menções na mídia** (Google Notícias + GDELT) | ✅ **novo** — botão no modal busca a razão social/nome fantasia entre aspas e lista as notícias; manchetes com termos como *fraude*, *operação*, *lavagem* ganham destaque de **possível menção negativa** (triagem de mídia adversa, não entra na nota). Sob demanda, com cache de 7 dias (`GET /empresas/{cnpj}/midia`) |
| **🎯 Filtros de due diligence e nota de integridade** | ✅ **novo** — no painel: "Sócio com ocorrência (due diligence)" por fonte (qualquer das marcadas), com opção de ficar só com cruzamentos por CPF mascarado/CNPJ; e "Nota de integridade (nível)" — Baixo/Moderado/Alto/Crítico. A nota de cada empresa é pré-calculada pela **mesma função do modal**, no próprio arquivo do banco antes da troca (`src/integridade_lote.py`, chamado pelo `refresh_dataset.py`); empresas sem nenhum registro de risco ficam com nota 0, conferido numa amostra pela função real. Se a versão da metodologia não bater com a do código, o filtro some em vez de mostrar nota de outra versão. A metodologia completa (fatores, pontos-base, força da evidência, tetos, impeditivos e níveis) está na página de fontes do site (botão **?**). |
| **⚖️ Detalhes do processo** (DataJud + DJEN, CNJ) | ✅ **novo** — ao abrir um processo no modal, consulta pelo **número** (sem cruzamento por nome): por instância, órgão julgador, ajuizamento, classe, assuntos e movimentações (DataJud); e as intimações publicadas com partes, advogados, texto e link do documento (DJEN). Mostra se a razão social da empresa (ou o nome do sócio) consta mesmo entre os destinatários oficiais. Cache de 7 dias (`GET /processos/{numero}/detalhes`) |
| **🗃️ Processo completo e validado** | ✅ **novo** — ao abrir um processo: o **motivo** (assuntos oficiais do CNJ via DataJud em lote), classe, ajuizamento, órgão julgador e instâncias; valor da causa e da condenação quando citados na publicação (com o trecho); publicações, atos, intimados e advogados do arquivo do DJEN; e ao vivo todas as movimentações e publicações. **Validação do vínculo empresa↔processo** só com dado concreto: CNPJ no texto da publicação e homônimos na base nacional da Receita (UF da sede × estado do tribunal). Homônimo comprovado ou provável sai da lista, da pendência, dos filtros e da nota, e aparece à parte com o motivo (`processos_descartados`). **Filtro** de vínculo dentro de "Em processo judicial" (`processo_validacao`: cnpj_confirmado, nome_unico_brasil, nome_repetido, homonimo_mesmo_estado — OU) |
| **🔗 Grupo econômico (base nacional)** | ✅ **novo** — no modal: outras empresas, em qualquer estado, em que os mesmos sócios participam (mesmo CPF mascarado + mesmo nome, como a Receita identifica a pessoa), empresas sócias desta e participações desta em outras — com UF da matriz, situação cadastral e link quando a empresa também está na base. Gerado no ETL a partir da base nacional de sócios da Receita (tabela `grupo_economico`). **Filtro** "Grupo econômico" (`com_grupo_economico`, `grupo_relacao`, `grupo_min_empresas`) |
| **🌐 Risco-país dos sócios estrangeiros** | ✅ **novo** — país de cada sócio estrangeiro (pessoa ou empresa) como registrado na Receita, cruzado com as listas do **GAFI** (chamado à ação e monitoramento reforçado, plenária de out/2026) e o **Índice de Percepção da Corrupção 2025** (Transparência Internacional). O GAFI entra na nota de integridade (v1.1, Rec. 19); o IPC é só informativo (licença CC BY-ND). Tabelas `risco_pais_socios` e `paises_risco`. **Filtros** "Sócio estrangeiro" e "Só país da lista do GAFI" (`com_socio_estrangeiro`, `socio_estrangeiro_gafi` — país com código ambíguo na Receita fica de fora) |
| **🔍 Dossiê de Due Diligence via IA** (nota de integridade + grafo societário + parecer redigido) | ✅ **novo** — botão no modal da empresa gera um relatório (nota de integridade como índice principal, scores preditivos como sinal auxiliar, rede de sócios em comum via grafo Neo4j e um parecer redigido por LLM em cima só dos dados enviados) — ver seção própria abaixo |
| **🌐 Site e redes sociais (dado provável)** | ✅ **novo** — por raiz de CNPJ, das maiores (porte e capital) para as menores. O site só entra com prova: domínio registrado no mesmo CNPJ no **Registro.br** (RDAP), ou CNPJ exibido no site, ou domínio do e-mail da Receita compatível com o nome; e-mail de contador é descartado. As redes (Instagram, Facebook, LinkedIn, YouTube, X, TikTok) e o WhatsApp são os links publicados no próprio site. No modal aparecem em "Contato & redes", com aviso de **dado provável, pode conter falhas** e o motivo da aceitação. Tabela `redes_sociais`. Detalhes no registro de extração (repositório privado) |
| Dashboard · API · MCP · export Excel/PDF | ✅ funcionais |
| **🔒 Privacidade (LGPD)** | ✅ **novo** — página "Política de privacidade" em [/privacidade](https://empresas.brunokobi.tech/privacidade) (indexável, no sitemap; também abre como janela no dashboard pelo rodapé, pela página de fontes e por `/#privacidade`): responsável e encarregado, finalidade, dados pessoais exibidos, base legal, compartilhamento (API/MCP/download, OpenRouter no dossiê), cookies, direitos do titular (art. 18), anúncios do Google AdSense e ANPD. Cada empresa tem o link "Solicitar correção ou remoção", que abre um e-mail já preenchido com o CNPJ |
| **Classificação de leads** (via API/MCP) | ✅ funciona — 🚧 removida temporariamente da UI do dashboard |
| **Mapa: Unidades de Conservação/Zona de Amortecimento** (MMA/CNUC + IEMA-ES) | ✅ pronto — camada no mapa + filtro/badge: **10.771 empresas** dentro de UC/zona de amortecimento (universo atual, 366.995 empresas) — entrou no cron mensal, atualiza sozinho todo mês |
| **Mapa: proximidade ambiental** (fiscalização IDAF/IEMA, barragem IDAF, outorga AGERH) | ✅ pronto — camada no mapa + filtro/badge: **86.572 empresas** a até 500m de um ponto ambiental — mesma cobertura/atualização automática acima |
| **Mapa: risco geológico/inundação** (Defesa Civil-ES, CPRM, PMRR Serra/Viana) | ✅ pronto — camada no mapa + filtro/badge: **18.277 empresas** dentro de algum setor de risco mapeado (767 setores, cobertura desigual entre os 7 municípios) — entrou no cron mensal, atualiza sozinho todo mês |

> 🔄 **Atualização automática:** o pipeline de extração publica o dataset
> (Release) **a cada 2 horas**, e o site baixa a versão nova sozinho meia hora
> depois. O cadastro base (Receita Federal) e as demais fontes rodam
> mensalmente numa VPS, sempre baixando os arquivos novos de cada fonte
> (Receita, PGFN do trimestre mais recente, IBAMA, INPI, TSE...). Desde
> 15/11/2026, a coleta de **site e redes sociais** e a do **DataJud em lote**
> rodam 24/7 na mesma VPS. **Processos judiciais (DJEN)** rodam à parte, numa
> máquina local, porque a API do DJEN recusa acessos de fora do Brasil.
>
> ✅ **Geocodificação** já terminou (100%, dependia do OpenStreetMap a ~1
> req/s). No mapa, qualquer empresa sem coordenada (ex.: cadastro novo do
> mês) ainda é localizada **na hora pelo endereço**, como fallback.
>
> ⚖️ **Processos judiciais:** a API pública do DataJud **não expõe as partes**
> (CPF/CNPJ), então é impossível achar processos por empresa por ela. Em vez disso
> usamos o **DJEN / Comunica API do CNJ** (busca por nome da parte) — cobre
> litígio recente (era do DJEN, ~2022+).

---

## 💼 O que você recebe

| | |
|---|---|
| 🏢 **Cadastro** | CNPJ, razão social, CNAE (por nome), porte, regime, capital, endereço, situação |
| 👥 **Sócios + rede** | Quadro societário (nome, qualificação, faixa etária) e **em quais outras empresas o mesmo sócio aparece** |
| ⚖️ **Situação jurídico-fiscal detalhada** | Dívida ativa (tipo de tributo, ajuizamento, risco), sanções federais/estaduais (fundamentação, valor da multa), infrações IBAMA (valor, gravidade), processos (DJEN, com **link direto pro Jusbrasil**; os achados pelo nome do sócio aparecem à parte), contratos públicos e renúncia fiscal — **cards com total em R$ de cada categoria**, só exibidos quando a empresa tem algum resultado |
| 🔎 **Due diligence dos sócios** | Por sócio: dívida ativa da União em nome próprio, servidor público federal, expulsão do serviço público (CEAF), Bolsa Família, embargo do IBAMA, inabilitação pelo Banco Central, processo sancionador da CVM, sanções OFAC/ONU/Reino Unido e Offshore Leaks (ICIJ) — sempre como *possível correspondência*, com o critério do cruzamento |
| 📰 **Menções na mídia** | Notícias com o nome da empresa (Google Notícias + GDELT), com destaque das manchetes de possível mídia adversa — sob demanda, cache de 7 dias |
| 🚩 **Flags de risco** | **Lista Suja do trabalho escravo** (MTE), **CEPIM** (impedidas de verba federal), **acordos de leniência** (nenhum registro até agora) — filtráveis |
| 📄 **Contratos públicos** | PNCP (municipais, estaduais e federais, últimos 4 anos) e Portal da Transparência (federais, jan/2025 a jun/2026): órgão, objeto, valor, vigência |
| 🗺️ **Mapa interativo** | Mapa geral da Grande Vitória com todos os pontos (clique → empresa) e **satélite** na visão 360º; filtros recortam o mapa |
| 🧭 **Enriquecimento** | Geolocalização e site/redes sociais (dado provável, com o motivo da aceitação) |
| 🎯 **Classificação de leads** | Questionário por objetivo comercial → score 0–100 (🔥 Quente / 🙂 Morno / ❄️ Frio) |
| 🔍 **Dossiê de Due Diligence via IA** | Botão no modal da empresa → relatório com a nota de integridade, rede societária (grafo), scores preditivos auxiliares e parecer redigido por IA — ver seção abaixo |
| 🔌 **Acesso** | Dashboard web, API REST, servidor MCP (Claude), export Excel e PDF |

---

## 🔗 Fontes de dados cruzadas

> Como cada fonte é extraída e cruzada fica registrado em detalhe no repositório de extração, que é privado.

Empresas cruzadas pelo **CNPJ**; sócios pelos **6 dígitos do meio do CPF mascarado + nome completo** (ou só nome, nas fontes que não publicam CPF) — exclusivamente de **fontes públicas oficiais**:

Na página de fontes do site (botão **?**), cada fonte leva uma tag de origem: **nacional** (órgão ou base federal), **estadual** (órgão do ES), **municipal** (prefeitura) ou **internacional** (fora do Brasil); sem tag = dado derivado pelo próprio projeto.

| Fonte | O que agrega | Status |
|---|---|:--:|
| **Receita Federal** (CNPJ) | Cadastro, **sócios**, CNAE, porte, capital, endereço | ✅ |
| **JUCEES** (dados.es.gov.br) | NIRE, constituição, natureza jurídica | ✅ |
| **PGFN** | Dívida ativa da União (tipo de tributo, valor, ajuizamento): tributos federais (SIDA), **FGTS** não depositado e **previdenciário** (base antiga do INSS), desde 15/11/2026 | ✅ |
| **Receita Federal** (razão social) + DJEN | **Recuperação judicial / falência**: selo e filtro `com_insolvencia` só pelo marcador oficial da Receita na razão social ("EM RECUPERACAO JUDICIAL", "MASSA FALIDA"). Os processos dessas classes aparecem no modal como informação neutra, porque o polo do DJEN não identifica a devedora (credores aparecem como Autor/Réu). Não entra na nota de integridade | ✅ |
| **dados.es.gov.br** | **PAR/SECONT** (processos anticorrupção do Governo do ES, inclui sem decisão), **INVEST-ES** (incentivo ao investimento, tipo `INVEST_ES` em benefícios), **contratos do TCEES** (prefeituras, câmaras e órgãos estaduais, desde 2021) e **contratos do Governo do ES** (Portal da Transparência/SEGER). Filtros `com_par_es`, `com_contrato_tcees`, `com_contrato_estadual_es`. Na nota (v1.2), os contratos TCEES e estaduais contam como "contratos públicos" nos 3 fatores de contrato (fonte de maior valor, sem somar; atas de registro de preços fora da soma); PAR e INVEST-ES não entram | ✅ |
| **SEFAZ-ES** | **Devedores contumazes de ICMS** (lista oficial, Lei 12.124/2024), pela raiz do CNPJ: aviso no modal e filtro `com_devedor_contumaz`. Entra na nota de integridade (situação fiscal, 12 pontos) desde a v1.2 | ✅ |
| **CGU** — Portal da Transparência | Sanções **CEIS/CNEP**, **CEPIM**, **Acordos de Leniência** (leniência sem registro até agora) | ✅ |
| **TCEES** | Sanções estaduais (processo/deliberação) | ✅ |
| **IBAMA** | Infrações ambientais (valor da multa, gravidade, situação) | ✅ |
| **MTE** — Cadastro de Empregadores | **Lista Suja** do trabalho escravo | ✅ |
| **OpenStreetMap / Nominatim** | Geolocalização (mapa; fallback por endereço) | ✅ |
| **DJEN / CNJ** (Comunica API) | Processos judiciais (por nome da parte — empresa e sócios) | ✅ |
| **DataJud / CNJ** (API pública) | Motivo (assuntos), classe, órgão julgador, instâncias e movimentações, consultados pelo **número** do processo | ✅ |
| **Receita Federal** — base nacional | **Grupo econômico** (mesmos sócios em qualquer estado) e índice de **homônimos** para validar processos | ✅ |
| **CGU** — Portal da Transparência | **Contratos com órgãos públicos federais** (objeto, valor, vigência), jan/2025 a jun/2026, carga manual | ✅ |
| **PNCP** (Portal Nacional de Contratações Públicas) | **Contratos municipais, estaduais e federais** dos órgãos que compram na Grande Vitória, últimos 4 anos | ✅ |
| **CGU** — Portal da Transparência | **Renúncias/Benefícios Fiscais federais** (valor por ano, imunidade/isenção IRPJ, habilitação) | ✅ |
| **SEDES-ES** — Programa COMPETE-ES | **Incentivo fiscal de ICMS estadual** (portaria de habilitação, vigência, exclusão) | ✅ |
| **INPI** | **Marcas registradas** (sinal indireto de atividade/inovação) | ✅ |
| **TSE** | **Vínculo político do sócio** — candidaturas e doações eleitorais (candidatura cruzada só pelo nome, porque o TSE publica o CPF anonimizado) e a própria empresa como **fornecedora de campanha** (pelo CNPJ) | ✅ |
| **CGU** — Portal da Transparência (PEP) | **Pessoa exposta politicamente** entre os sócios | ✅ |
| **MMA/CNUC + IEMA-ES** (WFS GeoBases-ES) | **Unidade de Conservação/Zona de Amortecimento** — empresa geolocalizada dentro do polígono (identidade, point-in-polygon) | ✅ |
| **IDAF/IEMA + AGERH/ANA** (WFS GeoBases-ES) | **Proximidade ambiental** — fiscalização grave, barragem e outorga hídrica a até 500m (proximidade; barragem também por nome do interessado quando bate com sócio) | ✅ |
| **PGFN** (pessoa física) | **Dívida ativa da União do próprio sócio** (nº de inscrições, valor total, ajuizamento) | ✅ |
| **CGU** — Portal da Transparência | **Servidor público federal** (SIAPE), **expulsões** (CEAF) e **Novo Bolsa Família** entre os sócios | ✅ |
| **IBAMA** — Termos de embargo | **Embargo ambiental** do sócio (CPF) ou da própria empresa (CNPJ) | ✅ |
| **Banco Central** | **Inabilitados** para cargo em instituição financeira | ✅ |
| **CVM** | Acusados em **processo administrativo sancionador** | ✅ |
| **TCU** | **Inabilitados** para cargo público | 🚧 (serviço do TCU fora do ar na implantação) |
| **OFAC (EUA) · ONU · Reino Unido** | **Sanções internacionais** (nome + ano de nascimento × faixa etária do sócio); a lista da ONU inclui as difusões especiais Interpol–ONU. Nenhuma correspondência até agora | ✅ |
| **GAFI/FATF** · **Transparência Internacional** (IPC 2025) | **Risco-país do sócio estrangeiro** — GAFI entra na nota de integridade; IPC só informativo (CC BY-ND) | ✅ |
| **ICIJ Offshore Leaks** (licença ODbL) | Sócio/empresa como **dirigente, beneficiário ou intermediário de offshore** (Panama/Pandora/Paradise Papers…), só registros ligados ao Brasil | ✅ |
| **Registro.br** (RDAP) + site da própria empresa | **Site e redes sociais** (dado provável): site aceito só com prova; redes = links publicados no site | ✅ |
| **Defesa Civil-ES + CPRM + PMRR Serra/Viana** (WFS GeoBases-ES) | **Setor de risco geológico/inundação** — empresa geolocalizada dentro do polígono do setor mapeado (identidade, point-in-polygon; cobertura desigual entre os 7 municípios) | ✅ |

> A construção/atualização do dataset é feita por um pipeline de extração mantido em repositório separado. Este é o **produto de consumo** — o histórico completo de fontes já testadas (implementadas e descartadas, com o motivo de cada descarte) fica documentado lá, não aqui.

---

## 🖥️ Consumir o dataset

Lógica de consulta compartilhada (`src/dataset_queries.py`) entre dashboard, API e MCP — todos leem o SQLite em **somente-leitura**.

### Dashboard web
`uvicorn api:app` → **http://localhost:8000**. **Mapa geral** da Grande Vitória (MapLibre GL, fundo vetorial [OpenFreeMap](https://openfreemap.org/) — gratuito, sem API key) com todos os pontos geolocalizados — clique num ponto abre a empresa. 6 **abas independentes** sobre o mapa — **Empresas**, 🚨 **Crime**, 🏘️ **Bairros**, 🌳 **UC**, 🌱 **Ambiental** e 🏔️ **Risco Geo** — cada uma liga/desliga sua própria camada sem mexer nas outras, dá pra combinar quantas quiser ao mesmo tempo (não é mais grupo exclusivo tipo rádio; modo "Risco" por município — o choropleth de pendência, sem relação com o "Risco Geo" geológico — fica temporariamente fora da UI, lógica comentada no código pra reativar rápido se precisar). **Crime** mostra um **choropleth de ocorrências criminais por bairro** (furto/roubo/estelionato — SESP-ES, 2018–2026, dado agregado — a fonte não traz coordenada exata, só município+bairro) **sem esconder os pontos das empresas**, que continuam visíveis por cima quando as duas abas estão ligadas. **Bairros**: limites de bairro (fonte: [IJSN/GeoBases-ES](https://ide.geobases.es.gov.br/), Projeto Bairros, 2012 — sem atualização mais recente na origem, é referência visual — nome do bairro aparece a partir do zoom 12). **UC**: Unidades de Conservação/Zonas de Amortecimento (fonte: MMA/CNUC + IEMA-ES via GeoBases-ES — 38 UCs federais/estaduais/municipais + 2 zonas de amortecimento que tocam a Grande Vitória). **Ambiental**: fiscalização/autuação IDAF+IEMA (1.963 pontos), barragens licenciadas/dispensadas IDAF (346) e outorgas de recursos hídricos AGERH/ANA (490), tudo via GeoBases-ES — são pontos de **proximidade**, a fonte pública não traz CNPJ/nome do autuado ou outorgado. **Risco Geo**: 767 setores de risco geológico/inundação (Defesa Civil-ES + CPRM, mapeamento de campo, cobrindo os 7 municípios de forma desigual + PMRR de Serra/Viana via SEDURB, os únicos 2 dos 7 municípios com plano próprio nessa base), via GeoBases-ES — é sinal de **identidade** (a empresa cai dentro do polígono do setor), mas a cobertura reflete onde a Defesa Civil/CPRM/prefeitura de fato mapeou um setor, não a ausência real de risco onde não há polígono. E os filtros recortam o mapa (payload enxuto: só os campos que o mapa desenha, sem inflar o JSON a cada filtro aplicado). Filtros (CNPJ, busca, sócio, segmento CNAE, **município com seleção múltipla**, porte, regime, tipo de pendência, acordo de leniência, capital, contato, due diligence, nível da nota de integridade, sócio estrangeiro/GAFI, grupo econômico e vínculo conferido do processo) — cada checkbox de pendência **só aparece quando tem resultado** (some se zerado). Trabalho escravo (MTE) e CEPIM não são mais checkboxes soltos — viraram opções do submenu de tipo em "Com sanções administrativas" (evita duplicar o mesmo filtro em dois lugares). **"Dentro de Unidade de Conservação"** (identidade — empresa geolocalizada CAI dentro do polígono da UC/zona de amortecimento, point-in-polygon pré-computado), **"Perto de ocorrência ambiental"** (fiscalização grave/barragem/outorga a até 500m — proximidade, não identidade, exceto barragem quando o nome do interessado bate com sócio da empresa) e **"Dentro de setor de risco geológico/inundação"** (identidade — mesmo point-in-polygon, submenu de grau Baixo/Médio/Alto/Muito Alto com seleção múltipla e semântica AND) são filtros que **não contam como pendência jurídico-fiscal** (são contexto, não sanção). "Em processo judicial", "Com sanções administrativas", "Com benefício fiscal", "Vínculo político (sócio)" e "Contrato via PNCP" têm **submenu de refinamento com seleção múltipla** (polo do processo — réu/autor/terceiro — e classe; tipo de sanção; tipo de benefício fiscal — renúncia/imune-isento/habilitado/incentivo ICMS; fonte do vínculo — doação/candidatura; categoria do contrato PNCP) que também filtra a lista exibida no modal da empresa, sem afetar o resumo/pendência (que sempre reflete o total real, inclusive os valores em R$ somados). Nesses 5 submenus, marcar mais de um valor é **"E" (AND), não "OU"**: marcar "Doação eleitoral" **e** "Candidatura" busca só empresas cujo sócio tenha registro dos **dois** tipos (não qualquer um dos dois) — diferente do filtro de município (esse sim é "OU": marcar Vitória + Serra traz empresas de qualquer uma das duas). O resumo/pendência sempre reflete o total real, e a lista do modal mostra todos os registros dos tipos marcados (já que a empresa exibida garantidamente tem pelo menos 1 de cada). **Visão 360º** por empresa com **cards expansíveis** (processos com link direto pro Jusbrasil, dívida, sanção, infração e sócios detalhados), **cards de resumo** cobrindo todas as categorias (quantidade + valor total em R$ quando aplicável, layout que nunca deixa espaço vazio nem passa de 3 linhas), **tag de idade da empresa** (constituição JUCEES ou situação cadastral), **link direto pra empresa via URL** (`?empresa=<cnpj>`, com botão de copiar) + **mapa por satélite**, **export Excel/PDF** e **ranking de doações eleitorais** (candidatos que mais receberam e empresas que mais aparecem doando, por quantidade ou valor).

> A **classificação de leads** (questionário → score 0–100) segue disponível via API (`GET /classificar`) e MCP (`classificar_empresas`) — só foi tirada temporariamente da interface do dashboard.

> **Contato:** os checkboxes "Com site confirmado", "Com rede social" e "Com WhatsApp publicado no site" (`com_site`/`com_rede_social`/`com_whatsapp`) leem a tabela `redes_sociais` (dado provável; a coleta começa pelas maiores empresas e ainda não cobre a base toda). O WhatsApp é só o que a própria empresa divulga no site (link wa.me / api.whatsapp.com do botão "fale conosco"): não há forma oficial de checar se um número tem WhatsApp, e o antigo palpite pelo formato do telefone foi abandonado em 15/11/2026.

> **Deploy em produção**: o site roda na VPS `vpsrafa` como serviço systemd `gv-dashboard` (sem Coolify e sem git no servidor) — deploy = copiar os arquivos e `sudo systemctl restart gv-dashboard`. Quem mantém o dataset em dia é o **cron do usuário `ubuntu`** (`30 */2 * * *`, meia hora depois da publicação do pipeline de extração) rodando `refresh_dataset.py`: só baixa se o asset do Release mudou, garante os índices, pré-calcula a nota de integridade e troca o arquivo atomicamente via `os.replace`, sem restart. Para forçar antes do próximo ciclo: `python3 refresh_dataset.py --force` na pasta do app.

### API REST (FastAPI) — docs em `/docs`
- `GET /estatisticas` · `GET /segmentos`
- `GET /vinculos/ranking-doacoes` — ranking de doações eleitorais (TSE): candidatos que mais receberam e empresas que mais aparecem doando, por quantidade ou valor
- `GET /empresas` — busca com filtros (município, `cnae_prefix`, porte, regime, `socio` (nome), `tem_pendencia`, `com_processos`/`com_sancoes`/`com_ambiental`/`com_divida`, `com_trabalho_escravo`/`com_cepim`/`com_leniencia`/`com_contratos_governamentais`/`com_contrato_pncp`/`com_beneficio_fiscal`/`com_incentivo_estadual`/`com_marca_registrada`/`com_vinculo_politico`/`com_unidade_conservacao`/`com_ambiental_proximidade`, `com_telefone`/`com_email`/`com_site`/`com_rede_social`/`com_whatsapp`, capital, ordenação, paginação) — `processo_polo`/`processo_classe` refinam `com_processos`; `processo_validacao` (cnpj_confirmado/nome_unico_brasil/nome_repetido/homonimo_mesmo_estado, OU) restringe ao vínculo conferido; `com_ocorrencia_socio` + `ocorrencia_fonte`/`ocorrencia_criterio_forte` (due diligence dos sócios); `nivel_integridade` (Baixo/Moderado/Alto/Crítico, OU); `com_socio_estrangeiro`/`socio_estrangeiro_gafi`; `com_grupo_economico` + `grupo_relacao`/`grupo_min_empresas`; `com_risco_geologico` + `risco_geologico_grau`; `sancao_tipo`/`sancao_orgao` refinam `com_sancoes`; `beneficio_tipo` refina `com_beneficio_fiscal` (RENUNCIA/IMUNE_ISENTO/HABILITADO/COMPETE_ES — os antigos `com_renuncia_fiscal`/`com_imune_isento`/`com_habilitado_beneficio` continuam funcionando à parte, por compatibilidade); `vinculo_fonte` refina `com_vinculo_politico` (TSE_DOACAO/TSE_CANDIDATURA); `pncp_categoria` refina `com_contrato_pncp`; `ambiental_proximidade_tipo` refina `com_ambiental_proximidade` (fiscalizacao/barragem/outorga) — `processo_polo`/`processo_classe`/`sancao_tipo`/`beneficio_tipo`/`vinculo_fonte`/`pncp_categoria`/`ambiental_proximidade_tipo` aceitam **múltiplos valores** (repita o parâmetro na querystring, ex. `?vinculo_fonte=TSE_DOACAO&vinculo_fonte=TSE_CANDIDATURA`) — 2+ valores é **"E"**, exige que a empresa tenha registro de CADA valor informado, não só de algum (diferente de `municipio`, que é "OU")
- `GET /processos/classes` · `GET /sancoes/orgaos` — valores disponíveis pra `processo_classe`/`sancao_orgao`, com contagem
- `GET /empresas/perto` — busca por **raio (km) a partir de um ponto** (`lat`/`lon`), ordenado por distância, combinável com os mesmos filtros de `/empresas`
- `GET /mapa` — pontos geolocalizados (lat/lng) com os mesmos filtros, para o mapa. `formato=compacto` (o que o dashboard usa) devolve colunas sem o nome, com a latitude em diferenças de 1e-5 grau: ~1/5 do tamanho (base inteira: ~10,9 MB → ~2 MB baixados). Responde com `ETag`; o navegador revalida e recebe 304 enquanto o banco não muda
- `GET /empresas/{cnpj}` — visão 360º (cadastro, sócios+rede, pendências detalhadas, geo). **Exige login no site ou chave de API** (`Authorization: Bearer gv_...` ou `X-API-Key`) e gasta 1 relatório da cota mensal (10 grátis; o mesmo CNPJ no mesmo mês não conta de novo). Sem login → `401 login_necessario`; cota esgotada → `429 cota_esgotada` (os dois trazem os dados básicos da empresa)
- `GET /conta` · `POST /conta/chaves` · `DELETE /conta/chaves/{prefixo}` · `DELETE /conta` — conta, uso do mês, chaves de API e exclusão da conta
- `GET /doacao` · `GET /doacao/pix.svg` — Pix copia e cola + QR Code e link do GitHub Sponsors
- `/mcp-conta/` — o mesmo MCP, exigindo login por **OAuth 2.1** (registro dinâmico, PKCE S256): para os conectores do Claude e outros clientes que fazem login sozinhos. Rotas `/.well-known/oauth-*` e `/oauth/{register,authorize,token,revoke}`; `DELETE /conta/aplicativos/{client_id}` desconecta um aplicativo
- `GET /geocode` — resolve um endereço em lat/lng (fallback do mapa quando a empresa ainda não tem coordenada; combine com `/empresas/perto` pra buscar por endereço)
- `GET /empresas/{cnpj}/midia` — menções na mídia (Google Notícias + GDELT), cache de 7 dias (exige login/chave, não gasta cota)
- `GET /processos/{numero}/detalhes` — detalhes de um processo pelo número (DataJud/DJEN), cache de 7 dias (exige login/chave, não gasta cota)
- `GET /classificar` — pontua e ranqueia leads por objetivo comercial
- `GET /export/empresas.xlsx` · `GET /export/empresas.pdf` (exigem login/chave, não gastam cota)
- `GET /robots.txt` · `GET /sitemap.xml` · `GET /og-image.png` — SEO/indexação (ver seção abaixo)

### SEO / indexação em buscadores
O dashboard tem meta description/keywords, Open Graph/Twitter Card (preview de link) e um bloco **JSON-LD schema.org/Dataset** — esse último é o que alimenta o [Google Dataset Search](https://datasetsearch.research.google.com/).

Desde 20/11/2026 há **páginas públicas geradas no servidor** (`src/seo_paginas.py`), feitas para buscadores:

| Página | Exemplo |
|---|---|
| Empresa | `/empresa/{cnpj}-{nome}` (endereço sem o nome certo redireciona 301) |
| Cidade | `/cidade/vila-velha` — totais, todas as atividades e bairros |
| Cidade + atividade (CNAE) | `/cidade/serra/atividade/5611201-restaurantes-e-similares` — com análise do setor (bairros, MEI, capital mediano, filiais, comparação entre as cidades) |
| Cidade + bairro | `/cidade/vitoria/bairro/jardim-da-penha` (junta grafias diferentes do mesmo bairro) |
| Inglês | `/en/city/serra`, `/en/city/serra/activity/5611201-restaurants-and-similar-establishments`, `/en/city/vitoria/neighborhood/...` |
| Espanhol | `/es/ciudad/serra`, `/es/ciudad/serra/actividad/5611201-restaurantes-y-similares`, `/es/ciudad/vitoria/barrio/...` |

As páginas de cidade, atividade e bairro existem em **português, inglês e espanhol**, com `hreflang` (inclusive no sitemap) e seletor PT · EN · ES. As descrições de atividade vêm de `reference/cnaes_en.json` e `reference/cnaes_es.json` (as 1.359 subclasses CNAE, traduzidas no estilo ISIC/CIIU Rev.4; não são tradução oficial do IBGE). A página de cada empresa e o relatório ficam só em português: nome, endereço e registros não se traduzem.

- **Só dado cadastral neutro** da Receita: nome, CNPJ, situação, porte, regime, atividades, endereço e mapa. Processos, dívidas, sanções, sócios, contratos e nota de integridade ficam no relatório completo, com login (botão "Ver relatório completo" em cada página).
- **MEI:** só bairro e cidade (sem logradouro, número, CEP, mapa ou coordenadas). Telefone e e-mail não aparecem em nenhuma página.
- **CPF no nome do MEI:** a Receita põe o CPF do titular no fim da razão social; o site inteiro (páginas, dashboard, API, MCP, exportações) mostra mascarado (`***.456.789-**`). O banco guarda como veio da Receita.
- **Anúncios (opcional):** com `ADSENSE_CLIENT=ca-pub-...` no ambiente, as páginas públicas exibem anúncios automáticos do Google AdSense e `/ads.txt` declara o vendedor; o dashboard e o relatório nunca têm anúncio. Sem a variável, nada muda.
- **Remoção a pedido:** CNPJs em `data/seo_remocoes.txt` (um por linha, fora do git) respondem 410 e saem do sitemap. Para tirar a empresa do banco inteiro (busca, mapa, relatório, API, MCP e o Release para download), use `data/remocoes.txt` (ver `src/remocoes.py`).
- **Análise do setor** (`src/seo_analise.py`, desde 31/12/2026): na primeira página de cada atividade com 20 ou mais empresas na cidade. São só agregados do cadastro. Não há aberturas por ano: o banco não guarda a data de início de atividade.
- Atividade com menos de 20 empresas ou bairro com menos de 5 ficam `noindex` e fora do sitemap (continuam no ar e listados na página da cidade; atividade, a partir de 3 empresas).
- `GET /sitemap.xml` é um índice: `/sitemaps/paginas.xml` (cidades, atividades e bairros) e `/sitemaps/empresas-N.xml` (10 mil empresas cada; desde 31/12/2026 só as 20 mil maiores que não são MEI, limite em `MAX_EMPRESAS_SITEMAP`; as demais e as páginas de MEI continuam no ar, linkadas pelas listas, para o Google não gastar o rastreamento em páginas quase iguais). `robots.txt` bloqueia as rotas de API, login e conta.
- Páginas com cache em memória, renovado quando o banco é trocado; `refresh_dataset.py` cria os índices `empresas(municipio, cnae_principal)` e `empresas(municipio, bairro)`.

### Servidor MCP
Ferramentas `estatisticas`, `buscar_empresas`, `buscar_empresas_perto` (busca por raio — aceita coordenada ou um **endereço em texto livre**, geocodificado automaticamente), `obter_empresa`, `classificar_empresas`, `ranking_doacoes_eleitorais`, `classes_processos` e `orgaos_sancionadores` para o Claude e outros clientes MCP. Duas formas de conectar: **remoto**, direto em `https://empresas.brunokobi.tech/mcp/` (sem instalar nada); ou **local**, via `.mcp.json` (detectado automaticamente pelo Claude Code após o `setup.sh`). No remoto, `obter_empresa` exige a chave de API da conta e usa a cota mensal; as outras ferramentas são livres. Local não tem limite.

`obter_empresa` já devolve um `resumo` agregado (mesma lógica dos cards do dashboard) com quantidade **e** valor total em R$ de cada categoria — processos, sanções, infrações ambientais, dívida ativa, contratos públicos, renúncia fiscal e contratos PNCP — além do **link direto pro Jusbrasil** em cada processo (`url_jusbrasil`). É dado suficiente pra pedir ao Claude (ou outro cliente MCP) **"me dá um parecer completo dessa empresa"** e receber uma análise em cima de tudo isso, sem precisar cruzar nada manualmente.

📘 **Tutorial completo de conexão** (Claude Desktop, Claude Code, Cursor, Windsurf, VS Code/Copilot, Cline): **[MCP.md](MCP.md)**.

---

## 🔍 Dossiê de Due Diligence via IA

Botão **"Gerar dossiê com IA"** no modal de qualquer empresa do dashboard — gera, em ~30-90s, um relatório de due diligence combinando:

| Parte | O que traz |
|---|---|
| **Nota de risco de integridade** | O **índice principal** — a mesma nota do modal (metodologia na página de fontes, botão **?**), junto com os dados factuais da empresa |
| **Rede societária (grafo)** | Sócio em comum entre empresas e endereço compartilhado — via banco de grafos (Neo4j) |
| **Scores preditivos** | **Sinais auxiliares** (0-100) de modelos de machine learning (XGBoost e rede neural de grafo) treinados sobre o próprio dataset — sempre com nota metodológica: sinal de priorização pra investigação manual, não veredito |
| **Parecer** | Redigido por um LLM do plano gratuito do **OpenRouter** (serviço externo; padrão `llama-3.1-8b-instruct`, trocado por outro modelo gratuito quando está indisponível), instruído a usar só os dados enviados. Por ser texto gerado por IA, pode conter erros de interpretação: confira na fonte |

O botão pede confirmação antes de rodar. O dossiê gerado fica salvo (mostra a data da última geração e um botão para regerar). Mantido no repositório irmão **`kobi-intelligence-hub`** (privado).

### 🧠 Por trás do grafo: pesquisa acadêmica de verdade, não só um recurso de produto

A "rede societária" e o score preditivo do dossiê não são um enfeite — vêm de um
**projeto de pesquisa de mestrado dedicado** (`experimento2026`, repositório privado),
que usa este mesmo dataset pra investigar uma pergunta concreta: **uma empresa
conectada a uma empresa já sancionada — via sócio em comum, mesmo endereço, ou
vínculo político do sócio — tem risco maior de também estar envolvida em
irregularidade**, mesmo quando isso não aparece nos dados tabulares comuns (CNAE,
porte, capital social)? E, se sim, **qual tipo de conexão carrega mais sinal**?

Pra responder isso, o trabalho constrói uma **Rede Heterogênea de Informação (HIN)**
com as empresas deste dataset (nós de empresa, sócio, endereço, município
e vínculo político) e compara, com rigor estatístico real, **3 famílias de modelo**:

- **Tabular** (XGBoost, com features de grafo explícitas — grau de sócio/endereço em comum)
- **GNN homogênea** (grafo colapsado, via PyTorch Geometric)
- **HAN/HGT** (grafo heterogêneo "de verdade", tratando cada tipo de conexão à parte)

Validado com **CV estratificada repetida (30 folds) + teste de Wilcoxon**, não só uma
rodada — e reportado **sem maquiagem**, inclusive quando o resultado contraria a
hipótese inicial da tese (o modelo "mais sofisticado", HAN/HGT, acabou **perdendo**
estatisticamente pro homogêneo em várias rodadas). É esse tipo de honestidade
metodológica — comparar contra o *último* resultado, não o mais favorável, e publicar
o achado negativo do mesmo jeito que o positivo — que dá lastro real ao score que
aparece no dossiê.

**Preprint publicado em acesso aberto (Zenodo, CC BY 4.0, DOI permanente)**:
[10.5281/zenodo.21961063](https://doi.org/10.5281/zenodo.21961063) — indexado também
via [OpenAIRE](https://explore.openaire.eu/search/result?pid=10.5281/zenodo.21961063)
e no [Currículo Lattes/CNPq](http://lattes.cnpq.br/3842437456265629) do autor.

---

## 💛 Apoie o projeto

**Pix (celular): `(27) 99945-2979`** — o site tem QR Code e Pix copia e cola no botão **💛 Apoiar**.
Doação é apoio voluntário: não dá cota extra nem outro benefício.

[![GitHub Sponsors](https://img.shields.io/badge/❤%EF%B8%8F%20Apoiar-github.com%2Fsponsors%2Fbrunokobi-ea4aaa?style=flat-square&logo=githubsponsors&logoColor=white)](https://github.com/sponsors/brunokobi) · níveis em [![SPONSORS.md](https://img.shields.io/badge/SPONSORS.md-24292e?style=flat-square&logo=markdown&logoColor=white)](SPONSORS.md)

## 🗺️ Planos

O que já está no ar e o que vem a seguir (cadastro e cota, SEO por CNPJ,
versões em inglês e espanhol, OAuth no MCP) está em **[docs/PLANOS.md](docs/PLANOS.md)**.

## 💬 Contato, sugestões e contribuições

| Quero... | Como |
|---|---|
| 🔗 Sugerir nova fonte de dados | [![Abrir issue](https://img.shields.io/badge/Abrir%20issue-2563eb?style=flat-square&logo=github&logoColor=white)](https://github.com/brunokobi/projeto_grande_vitoria_empresas/issues/new?template=nova-fonte.yml) |
| 💡 Sugestão, melhoria ou pedido | [![Abrir issue](https://img.shields.io/badge/Abrir%20issue-2563eb?style=flat-square&logo=github&logoColor=white)](https://github.com/brunokobi/projeto_grande_vitoria_empresas/issues/new?template=sugestao.yml) |
| 🐞 Problema ou reclamação | [![Abrir issue](https://img.shields.io/badge/Abrir%20issue-2563eb?style=flat-square&logo=github&logoColor=white)](https://github.com/brunokobi/projeto_grande_vitoria_empresas/issues/new?template=problema.yml) |
| 📧 Falar direto | [![E-mail](https://img.shields.io/badge/brunokobi2@hotmail.com-EA4335?style=flat-square&logo=maildotru&logoColor=white)](mailto:brunokobi2@hotmail.com) |
| 🌐 Site / portfólio | [![Site](https://img.shields.io/badge/brunokobi.tech-00C7B7?style=flat-square&logo=netlify&logoColor=white)](https://brunokobi.tech) |

---

<div align="center">
<sub>Feito com 💛 no Espírito Santo · Dados de fontes públicas oficiais · Use conforme a LGPD</sub>
</div>
