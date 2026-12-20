"""
API REST + Dashboard do dataset de empresas da Grande Vitória (FastAPI).

- Serve o dashboard web (dashboard/index.html) na raiz `/`.
- Expõe o dataset por HTTP (mesma lógica de consulta do MCP,
  src/dataset_queries) e permite exportar a lista filtrada em Excel e PDF.

Rodar:
    uvicorn api:app --reload      # abre em http://localhost:8000
Docs da API: http://localhost:8000/docs
"""
import contextlib
import threading
import os
import hashlib
import io
import json
import re

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request, Depends
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse, JSONResponse, Response

import config
from src import dataset_queries, geocode as geocode_lib, midia, notificar_telegram, processo_detalhes
from mcp_server import mcp
from src import contas
from src.contas_rotas import router as contas_router, exigir_usuario, SITE_URL as _SITE_URL_CONTAS
from src import seo_paginas, oauth_mcp, assinaturas

# Expõe o mesmo servidor MCP (mcp_server.py) por HTTP em /mcp, além do uso
# local via stdio (.mcp.json). streamable_http_path vira "/" porque o mount
# abaixo já prefixa "/mcp" — sem isso o caminho final ficaria "/mcp/mcp".
mcp.settings.streamable_http_path = "/"
# Proteção anti DNS-rebinding do SDK só libera localhost por padrão — precisa
# incluir o domínio público, senão toda requisição cai com "Invalid Host header".
for _dominio in ("empresas.brunokobi.tech", "empresas.brunokobi.duckdns.org"):
    mcp.settings.transport_security.allowed_hosts.append(_dominio)
    mcp.settings.transport_security.allowed_origins.append(f"https://{_dominio}")
mcp_app = mcp.streamable_http_app()


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    # Aquecimento: monta as estatísticas (usadas no HTML da página inicial) logo
    # ao iniciar, em segundo plano. Sem isso o 1º visitante depois de um deploy
    # esperava o cálculo inteiro — em 21/11/2026, com o servidor ocupado, passou
    # dos 100 s do Cloudflare (erro 524).
    import threading

    def _aquecer():
        try:
            _dashboard_com_numeros()
        except Exception as e:  # não pode derrubar o serviço
            print("[aquecimento] falhou:", repr(e), flush=True)
    threading.Thread(target=_aquecer, daemon=True).start()
    async with mcp_app.router.lifespan_context(mcp_app):
        yield


app = FastAPI(
    title="Empresas da Grande Vitória — API + Dashboard",
    description=(
        "Dataset consolidado de ~367 mil empresas ativas da Grande Vitória (ES): cadastro "
        "(Receita Federal), sócios, dívida ativa (PGFN), sanções (CEIS/CNEP/CEPIM/TCEES/Lista "
        "Suja), infrações e embargos ambientais (IBAMA), processos judiciais (DJEN), vínculos "
        "políticos (TSE/PEP), contratos públicos (PNCP/Portal da Transparência), marcas (INPI) "
        "e benefícios fiscais. `GET /empresas/{cnpj}` traz também `processos_socios` (processos "
        "achados pelo nome do sócio, só tribunais do ES) e `ocorrencias_socios` (due diligence "
        "dos sócios: PGFN pessoa física, servidor federal, CEAF, Bolsa Família, embargo IBAMA, "
        "Banco Central, CVM, TCU, OFAC/ONU/Reino Unido e ICIJ Offshore Leaks — possível "
        "correspondência por CPF mascarado + nome). Cada processo traz `djen_resumo`: assuntos "
        "(DataJud), classe, ajuizamento, órgão, publicações/intimados/advogados do arquivo do "
        "DJEN, valor da causa quando citado e a `validacao` do vínculo empresa↔processo (CNPJ no "
        "texto + homônimos na base nacional da Receita); homônimos descartados vêm em "
        "`processos_descartados`. `risco_pais_socios` traz os sócios estrangeiros com o país registrado na Receita, a situação no GAFI (chamado à ação / monitoramento reforçado) e a nota do Índice de Percepção da Corrupção 2025. `grupo_economico` lista outras empresas dos mesmos sócios no Brasil (base nacional da Receita), empresas sócias e participações. Filtros: `com_socio_estrangeiro`/`socio_estrangeiro_gafi`, `com_grupo_economico`/`grupo_relacao`/`grupo_min_empresas` e `processo_validacao` (vínculo conferido do processo). `GET /processos/{numero}/detalhes` consulta DataJud/DJEN ao "
        "vivo e `GET /empresas/{cnpj}/midia` busca menções na imprensa. Atualizado a cada 2h a "
        "partir do Release público do dataset."
    ),
    version="2.0.0",
    lifespan=lifespan,
)
app.include_router(contas_router)
app.include_router(seo_paginas.router)
app.include_router(oauth_mcp.router)
app.include_router(assinaturas.router)
app.mount("/mcp", mcp_app)
# Mesmo servidor MCP, mas exigindo login (OAuth 2.1): é o endereço para os
# conectores do claude.ai e outros clientes que fazem o login sozinhos.
app.mount("/mcp-conta", oauth_mcp.ExigirToken(mcp_app))

DASHBOARD_HTML = config.BASE_DIR / "dashboard" / "index.html"
MUNICIPIOS_GEOJSON = config.BASE_DIR / "reference" / "municipios_grande_vitoria.geojson"
BAIRROS_GEOJSON = config.BASE_DIR / "reference" / "bairros_grande_vitoria.geojson"
OCORRENCIAS_BAIRRO = config.BASE_DIR / "reference" / "ocorrencias_bairro.json"
UNIDADES_CONSERVACAO_GEOJSON = config.BASE_DIR / "reference" / "unidades_conservacao_es.geojson"
FISCALIZACAO_AMBIENTAL_GEOJSON = config.BASE_DIR / "reference" / "fiscalizacao_ambiental_es.geojson"
BARRAGENS_GEOJSON = config.BASE_DIR / "reference" / "barragens_es.geojson"
OUTORGAS_HIDRICAS_GEOJSON = config.BASE_DIR / "reference" / "outorgas_hidricas_es.geojson"
RISCO_GEOLOGICO_GEOJSON = config.BASE_DIR / "reference" / "risco_geologico_es.geojson"
OG_IMAGE = config.BASE_DIR / "docs" / "dashboard.png"
SITE_URL = "https://empresas.brunokobi.tech"


# --------------------------------------------------------------------------
# Filtros compartilhados entre /empresas e os exports
# --------------------------------------------------------------------------
def filtros_comuns(
    cnpj: str = Query(None, description="Busca por CNPJ (aceita com ou sem máscara)"),
    municipio: list[str] = Query(None, description="Um ou mais municípios (repita o parâmetro)"),
    cnae: str = Query(None),
    cnae_prefix: str = Query(None, description="Prefixo CNAE = segmento (2 dígitos)"),
    porte: str = Query(None),
    regime_tributario: str = Query(None),
    texto: str = Query(None),
    socio: str = Query(None, description="Nome (ou parte) do sócio"),
    tem_pendencia: bool = Query(None),
    com_telefone: bool = Query(None),
    com_email: bool = Query(None),
    com_whatsapp: bool = Query(None, description="WhatsApp publicado pela própria empresa no site confirmado (link wa.me / api.whatsapp.com; tabela redes_sociais). Dado provável; a coleta começa pelas maiores empresas"),
    com_rede_social: bool = Query(None, description="Rede social (Instagram, Facebook, LinkedIn, YouTube, X ou TikTok) publicada no site confirmado da empresa (tabela redes_sociais, por raiz de CNPJ). Dado provável; a coleta começa pelas maiores empresas"),
    com_site: bool = Query(None, description="Site confirmado como da empresa: domínio no mesmo CNPJ no Registro.br, CNPJ exibido no site ou domínio do e-mail da Receita compatível com o nome. Dado provável; a coleta começa pelas maiores empresas"),
    com_processos: bool = Query(None, description="Só empresas com processos judiciais"),
    processo_polo: list[str] = Query(None, description="Restringe o(s) polo(s) do processo: Réu (padrão quando com_processos e nenhum polo é informado), Autor, Terceiro, ou TODOS pra qualquer polo. Repita o parâmetro pra exigir MAIS DE UM (AND — precisa ter processo de cada polo informado, não só de algum)"),
    processo_classe: list[str] = Query(None, description="Restringe à(s) classe(s) exata(s) do processo (ver GET /processos/classes). Repita o parâmetro pra exigir MAIS DE UMA (AND — precisa ter processo de cada classe informada)"),
    com_sancoes: bool = Query(None, description="Só empresas com sanções"),
    sancao_tipo: list[str] = Query(None, description="Restringe o(s) tipo(s) da sanção: CEIS/CNEP/CEPIM/TRABALHO_ESCRAVO/TCEES - Contas Irregulares, ou TODOS pra qualquer tipo. Repita o parâmetro pra exigir MAIS DE UM (AND — precisa ter sanção de cada tipo informado)"),
    sancao_orgao: str = Query(None, description="Restringe ao órgão sancionador exato (ver GET /sancoes/orgaos)"),
    com_ambiental: bool = Query(None, description="Só empresas com infração ambiental"),
    com_divida: bool = Query(None, description="Só empresas com dívida ativa"),
    com_trabalho_escravo: bool = Query(None, description="Só empresas na Lista Suja do trabalho escravo (MTE)"),
    com_cepim: bool = Query(None, description="Só empresas no CEPIM (impedidas de receber recursos federais)"),
    com_leniencia: bool = Query(None, description="Só empresas com acordo de leniência"),
    com_contratos_governamentais: bool = Query(None, description="Só empresas com contratos com órgãos públicos federais"),
    com_renuncia_fiscal: bool = Query(None, description="Só empresas com renúncia fiscal federal (valor R$/ano)"),
    com_imune_isento: bool = Query(None, description="Só empresas imunes/isentas de IRPJ"),
    com_habilitado_beneficio: bool = Query(None, description="Só empresas habilitadas a regime de benefício fiscal"),
    com_vinculo_politico: bool = Query(None, description="Só empresas com vínculo político do sócio (PEP, candidatura ou doação eleitoral)"),
    vinculo_fonte: list[str] = Query(None, description="Restringe a(s) fonte(s) do vínculo: TSE_DOACAO (doação eleitoral), TSE_CANDIDATURA, ou TODOS. Repita o parâmetro pra exigir os DOIS (AND — sócio que é candidato E doou, não só um dos dois)"),
    com_contrato_pncp: bool = Query(None, description="Só empresas com contrato via PNCP (municipal/estadual/federal)"),
    pncp_categoria: list[str] = Query(None, description="Restringe à(s) categoria(s) exata(s) do contrato PNCP (ex.: Compras, Serviços, Obras...), ou TODOS. Repita o parâmetro pra exigir MAIS DE UMA (AND — precisa ter contrato de cada categoria informada)"),
    com_marca_registrada: bool = Query(None, description="Só empresas com marca registrada no INPI"),
    com_incentivo_estadual: bool = Query(None, description="Só empresas com incentivo fiscal de ICMS estadual (COMPETE-ES)"),
    com_par_es: bool = Query(None, description="Empresa com Processo Administrativo de Responsabilização (Lei Anticorrupção) no Governo do ES — SECONT, dados.es.gov.br"),
    com_contrato_tcees: bool = Query(None, description="Empresa contratada por prefeitura, câmara ou órgão estadual capixaba (instrumentos contratuais do TCEES, desde 2021)"),
    com_contrato_estadual_es: bool = Query(None, description="Empresa com contrato do Governo do Estado do ES (Portal da Transparência / SEGER)"),
    com_insolvencia: bool = Query(None, description="Empresa em recuperação judicial ou falência segundo a Receita Federal (EM RECUPERACAO JUDICIAL / MASSA FALIDA na razão social)"),
    com_devedor_contumaz: bool = Query(None, description="Só empresas cujo grupo (raiz do CNPJ) está na lista oficial de devedores contumazes de ICMS da SEFAZ-ES (Lei 12.124/2024)"),
    com_beneficio_fiscal: bool = Query(None, description="Só empresas com algum benefício fiscal (renúncia/imune-isento/habilitado/incentivo ICMS)"),
    beneficio_tipo: list[str] = Query(None, description="Restringe o(s) tipo(s) do benefício: RENUNCIA/IMUNE_ISENTO/HABILITADO/COMPETE_ES, ou TODOS. Repita o parâmetro pra exigir MAIS DE UM (AND — precisa ter benefício de cada tipo informado)"),
    com_unidade_conservacao: bool = Query(None, description="Só empresas geolocalizadas DENTRO de alguma Unidade de Conservação ou Zona de Amortecimento (MMA/CNUC + IEMA-ES)"),
    com_ambiental_proximidade: bool = Query(None, description="Só empresas a até 500m de um ponto de fiscalização ambiental grave, barragem ou outorga hídrica — sinal de PROXIMIDADE, a fonte pública não traz CNPJ/nome do autuado ou outorgado"),
    ambiental_proximidade_tipo: list[str] = Query(None, description="Restringe o(s) tipo(s) de ponto ambiental: fiscalizacao/barragem/outorga. Repita o parâmetro pra exigir MAIS DE UM (AND)"),
    com_risco_geologico: bool = Query(None, description="Só empresas geolocalizadas DENTRO de algum setor de risco geológico/inundação mapeado (Defesa Civil/CPRM/PMRR Serra-Viana) — cobertura desigual entre municípios, reflete onde há setor mapeado"),
    risco_geologico_grau: list[str] = Query(None, description="Restringe o grau de risco: Baixo/Médio/Alto/Muito Alto. Repita o parâmetro pra exigir MAIS DE UM (AND)"),
    com_ocorrencia_socio: bool = Query(None, description="Só empresas com ocorrência na due diligence dos sócios (PGFN PF, servidor federal, CEAF, Bolsa Família, IBAMA, BCB, CVM, TCU, OFAC/ONU/Reino Unido, ICIJ) — POSSÍVEL correspondência, sem o CPF completo"),
    ocorrencia_fonte: list[str] = Query(None, description="Restringe a(s) fonte(s): PGFN_PF, SERVIDOR_FEDERAL, CEAF, BOLSA_FAMILIA, IBAMA_EMBARGO, BCB_INABILITADO, CVM_SANCIONADOR, TCU_INABILITADO, OFAC, ONU, UK_SANCOES, ICIJ_OFFSHORE. Repita o parâmetro pra aceitar QUALQUER UMA delas (OU)"),
    ocorrencia_criterio_forte: bool = Query(None, description="Só cruzamentos por CNPJ, razão social ou CPF mascarado + nome (descarta os feitos só pelo nome, sujeitos a homônimo)"),
    com_socio_estrangeiro: bool = Query(None, description="Só empresas com sócio residente no exterior (QSA da Receita; risco_pais_socios, por raiz de CNPJ)"),
    socio_estrangeiro_gafi: bool = Query(None, description="Só empresas com sócio em país da lista do GAFI (chamada à ação ou monitoramento reforçado) com o país CONFIRMADO — código de país ambíguo da RFB (ex.: 187) fica de fora"),
    com_grupo_economico: bool = Query(None, description="Só empresas com grupo econômico pela base NACIONAL de sócios da Receita (qualquer relação)"),
    grupo_relacao: list[str] = Query(None, description="Relação no grupo econômico: socio_em_comum (sócio PF em outras empresas — mesmo CPF mascarado + nome), empresa_socia (tem PJ como sócia), participacao (é sócia de outras). Repita pra aceitar mais de uma (OU)"),
    grupo_min_empresas: int = Query(None, ge=1, le=50, description="Nº mínimo de OUTRAS empresas distintas ligadas no grupo econômico (nas relações de grupo_relacao, ou em qualquer uma). O ETL grava até 50 por sócio"),
    processo_validacao: list[str] = Query(None, description="Com com_processos: só processos cujo vínculo com a empresa foi conferido no arquivo do DJEN — cnpj_confirmado (CNPJ no texto), nome_unico_brasil (razão social sem homônimo no país), nome_repetido (homônimos, mas processo no ES/tribunal superior), homonimo_mesmo_estado (homônimo no ES — ambíguo). Repita pra aceitar mais de um (OU)"),
    nivel_integridade: list[str] = Query(None, description="Nível da nota de integridade: Baixo/Moderado/Alto/Crítico (repita pra aceitar mais de um — OU). Pré-calculado com a mesma função do modal; indisponível se a versão da metodologia não bater (ver /estatisticas → integridade)"),
    capital_min: float = Query(None),
    capital_max: float = Query(None),
    ordenar_por: str = Query("razao_social"),
) -> dict:
    return dict(
        cnpj=cnpj, municipio=municipio, cnae=cnae, cnae_prefix=cnae_prefix, porte=porte,
        regime_tributario=regime_tributario, texto=texto, socio=socio, tem_pendencia=tem_pendencia,
        com_telefone=com_telefone, com_email=com_email, com_whatsapp=com_whatsapp,
        com_rede_social=com_rede_social, com_site=com_site, com_processos=com_processos,
        processo_polo=processo_polo, processo_classe=processo_classe,
        sancao_tipo=sancao_tipo, sancao_orgao=sancao_orgao,
        com_sancoes=com_sancoes, com_ambiental=com_ambiental, com_divida=com_divida,
        com_trabalho_escravo=com_trabalho_escravo, com_cepim=com_cepim, com_leniencia=com_leniencia,
        com_contratos_governamentais=com_contratos_governamentais,
        com_renuncia_fiscal=com_renuncia_fiscal, com_imune_isento=com_imune_isento,
        com_habilitado_beneficio=com_habilitado_beneficio,
        com_vinculo_politico=com_vinculo_politico, vinculo_fonte=vinculo_fonte,
        com_contrato_pncp=com_contrato_pncp, pncp_categoria=pncp_categoria,
        com_marca_registrada=com_marca_registrada,
        com_incentivo_estadual=com_incentivo_estadual, com_devedor_contumaz=com_devedor_contumaz, com_insolvencia=com_insolvencia, com_par_es=com_par_es, com_contrato_tcees=com_contrato_tcees, com_contrato_estadual_es=com_contrato_estadual_es,
        com_beneficio_fiscal=com_beneficio_fiscal, beneficio_tipo=beneficio_tipo,
        com_unidade_conservacao=com_unidade_conservacao,
        com_ambiental_proximidade=com_ambiental_proximidade,
        ambiental_proximidade_tipo=ambiental_proximidade_tipo,
        com_risco_geologico=com_risco_geologico,
        risco_geologico_grau=risco_geologico_grau,
        com_ocorrencia_socio=com_ocorrencia_socio, ocorrencia_fonte=ocorrencia_fonte,
        ocorrencia_criterio_forte=ocorrencia_criterio_forte, nivel_integridade=nivel_integridade,
        com_socio_estrangeiro=com_socio_estrangeiro, socio_estrangeiro_gafi=socio_estrangeiro_gafi,
        com_grupo_economico=com_grupo_economico, grupo_relacao=grupo_relacao,
        grupo_min_empresas=grupo_min_empresas, processo_validacao=processo_validacao,
        capital_min=capital_min, capital_max=capital_max, ordenar_por=ordenar_por,
    )


# --------------------------------------------------------------------------
# Dashboard + API JSON
# --------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def dashboard(request: Request, background_tasks: BackgroundTasks):
    if DASHBOARD_HTML.exists():
        background_tasks.add_task(
            notificar_telegram.notificar_visita_dashboard,
            request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for"),
            request.client.host if request.client else None,
            request.headers.get("user-agent"),
        )
        # Sem isso o navegador pode ficar horas sem revalidar com o servidor
        # (heurística padrão de cache), servindo uma versão antiga do
        # dashboard.html mesmo depois de um deploy novo.
        return HTMLResponse(_dashboard_com_numeros(), headers={"Cache-Control": "no-cache"})
    return JSONResponse({"erro": "dashboard/index.html não encontrado"}, status_code=404)


def _numero_curto(n: int) -> str:
    """367 mil, 5,2 milhões: como os números aparecem no título e na descrição do dashboard."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".replace(".", ",") + " milhões"
    return f"{round(n / 1000)} mil"


def _dashboard_com_numeros() -> str:
    """index.html com os totais atuais do banco na descrição, prévia de link e dados
    estruturados, para buscadores e o WhatsApp/LinkedIn verem sempre o número do dia."""
    html = DASHBOARD_HTML.read_text(encoding="utf-8")
    try:
        stats = json.loads(_estatisticas_json())
        tabelas = stats.get("registros_por_tabela", {})
        valores = {
            "EMPRESAS": _numero_curto(int(stats["total_empresas"])),
            "SOCIOS": _numero_curto(int(tabelas["socios"])),
            "PROCESSOS": _numero_curto(int(tabelas["processos_judiciais"])),
        }
    except Exception:
        valores = {"EMPRESAS": "367 mil", "SOCIOS": "243 mil", "PROCESSOS": "5,2 milhões"}
    for chave, valor in valores.items():
        html = html.replace("{{" + chave + "}}", valor)
    if config.ADSENSE_CLIENT:
        # Anúncios automáticos para quem não é assinante (contas.html_adsense);
        # GV_ANUNCIOS liga os trechos de anúncios na política de privacidade.
        html = html.replace("</head>", contas.html_adsense() + "<script>window.GV_ANUNCIOS=true</script></head>", 1)
    return html


@app.get("/ads.txt", include_in_schema=False)
def ads_txt():
    """Declaração de vendedor autorizado do AdSense (exigida pelo Google)."""
    if not config.ADSENSE_CLIENT:
        return Response("# anúncios desligados\n", media_type="text/plain")
    pub = config.ADSENSE_CLIENT.replace("ca-pub-", "pub-")
    return Response(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n", media_type="text/plain")


@app.get("/robots.txt", include_in_schema=False)
def robots_txt():
    """Libera indexação geral pra buscadores e aponta o sitemap — sem isso
    o Google segue o default (rastreia mesmo assim), mas ficar explícito
    evita qualquer robots.txt "fantasma" de proxy/CDN no meio do caminho."""
    # Páginas indexáveis: home, /cidade/... e /empresa/... (src/seo_paginas.py).
    # Rotas de API/JSON, login e conta ficam de fora (respostas 401 ou sem valor de busca).
    bloqueadas = ["/empresas", "/mapa", "/export/", "/auth/", "/conta", "/mcp/", "/classificar",
                  "/geocode", "/processos/", "/kobi-api/", "/oauth/", "/mcp-conta/", "/admin/", "/assinatura/"]
    conteudo = ("User-agent: *\nAllow: /\n" + "".join(f"Disallow: {b}\n" for b in bloqueadas)
                + f"Sitemap: {SITE_URL}/sitemap.xml\n")
    return Response(content=conteudo, media_type="text/plain")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap_xml():
    """Índice de sitemaps: páginas fixas, cidades, cidade+atividade e
    cidade+bairro (/sitemaps/paginas.xml) e uma página por empresa, dividida
    em blocos de 10 mil, só as que não são MEI e das maiores para as menores
    (/sitemaps/empresas-N.xml). Ver src/seo_paginas.py."""
    return seo_paginas.sitemap_indice()


@app.get("/og-image.png", include_in_schema=False)
def og_image():
    """Imagem usada no preview de link (Open Graph/Twitter Card) — o
    screenshot do dashboard já versionado em docs/ pro README."""
    if OG_IMAGE.exists():
        return FileResponse(OG_IMAGE, media_type="image/png",
                             headers={"Cache-Control": "public, max-age=86400"})
    return JSONResponse({"erro": "imagem não encontrada"}, status_code=404)


# Favicon e ícones (marca GV, mesmo desenho do .brand-icon) — arquivos em
# dashboard/. Uma rota fixa por arquivo (sem curinga, pra não sombrear rotas).
_ICONES = {
    "favicon.ico": "image/x-icon",
    "favicon.svg": "image/svg+xml",
    "favicon-192.png": "image/png",
    "favicon-512.png": "image/png",
    "apple-touch-icon.png": "image/png",
}


def _rota_icone(nome: str, tipo: str):
    caminho = DASHBOARD_HTML.parent / nome

    def servir():
        return FileResponse(caminho, media_type=tipo,
                            headers={"Cache-Control": "public, max-age=604800"})
    return servir


for _nome, _tipo in _ICONES.items():
    app.add_api_route(f"/{_nome}", _rota_icone(_nome, _tipo),
                      methods=["GET", "HEAD"], include_in_schema=False)


@app.get("/site.webmanifest", include_in_schema=False)
def site_webmanifest():
    """Manifesto mínimo: nome e ícones do atalho no celular."""
    return JSONResponse({
        "name": "Empresas · Grande Vitória",
        "short_name": "Empresas GV",
        "icons": [
            {"src": "/favicon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/favicon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
        "theme_color": "#04060a",
        "background_color": "#04060a",
        "display": "browser",
    }, media_type="application/manifest+json",
        headers={"Cache-Control": "public, max-age=604800"})


@app.get("/candidatos/{ano}/{sq_candidato}/foto.jpg", include_in_schema=False)
def foto_candidato(ano: str, sq_candidato: str):
    """Foto oficial de divulgação de candidatura (TSE) -- referenciada em
    perfil_candidato.foto_url (ver dataset_queries._anexar_perfil_candidato).
    `ano`/`sq_candidato` só dígitos (evita path traversal via URL)."""
    if not (ano.isdigit() and sq_candidato.isdigit()):
        raise HTTPException(status_code=404, detail="não encontrada")
    caminho = config.FOTOS_CANDIDATOS_DIR / ano / f"{sq_candidato}.jpg"
    if not caminho.exists():
        raise HTTPException(status_code=404, detail="foto não encontrada")
    return FileResponse(caminho, media_type="image/jpeg",
                         headers={"Cache-Control": "public, max-age=604800"})


@app.get("/api", summary="Índice da API")
def indice_api():
    return {
        "endpoints": {
            "GET /estatisticas": "Panorama geral",
            "GET /segmentos": "Segmentos (divisões CNAE) com contagem",
            "GET /processos/classes": "Classes de processo judicial mais frequentes",
            "GET /sancoes/orgaos": "Órgãos sancionadores mais frequentes",
            "GET /vinculos/ranking-doacoes": "Ranking de apoio financeiro eleitoral 2026 (candidatos e empresas) — ?ano= pra outro ciclo, ?limite= corta (default: todos)",
            "GET /vinculos/evolucao-eleitoral": "Total de apoio financeiro eleitoral por ano (2018+) — pro gráfico de evolução",
            "GET /municipios/risco": "Total e % de pendência por município (choropleth do mapa)",
            "GET /empresas": "Busca com filtros",
            "GET /empresas/perto": "Busca num raio (km) de um ponto (lat/lon)",
            "GET /empresas/{cnpj}": "Visão 360º",
            "GET /export/colunas": "Colunas disponíveis pra exportação",
            "GET /export/empresas.xlsx": "Lista filtrada em Excel",
            "GET /export/empresas.pdf": "Lista filtrada em PDF",
            "POST /mcp/": "Servidor MCP (Streamable HTTP) — ver MCP.md",
        }
    }


# Mesmo padrão de cache do /mapa: estatisticas() roda ~18 queries de
# COUNT(DISTINCT cnpj_empresa), uma por tabela satélite (algumas com
# milhões de linhas, ex. processos_judiciais) -- ~1-3s medidos, sempre o
# mesmo resultado até o dataset mudar (a cada 2h). Sem parâmetro nenhum,
# então a chave do cache é só a mtime do banco.
_ESTATISTICAS_CACHE = {}


@app.get("/estatisticas", summary="Panorama geral do dataset")
def get_estatisticas():
    return Response(content=_estatisticas_json(), media_type="application/json")


_ESTATISTICAS_ARQUIVO = config.BASE_DIR / "data" / "estatisticas_cache.json"
_ESTATISTICAS_LOCK = threading.Lock()
_ESTATISTICAS_RECALCULANDO = threading.Event()


def _versao_db():
    try:
        st = config.DB_PATH.stat()
        return [st.st_mtime, st.st_size]
    except OSError:
        return None


def _calcular_estatisticas(versao) -> bytes:
    """Calcula (~40 s com a base inteira) e grava em memória e em disco."""
    corpo = json.dumps(dataset_queries.estatisticas(), ensure_ascii=False).encode("utf-8")
    _ESTATISTICAS_CACHE["v"] = (versao, corpo)
    try:
        tmp = _ESTATISTICAS_ARQUIVO.with_suffix(".tmp")
        tmp.write_text(json.dumps({"versao": versao, "corpo": corpo.decode("utf-8")}), encoding="utf-8")
        os.replace(tmp, _ESTATISTICAS_ARQUIVO)
    except OSError as e:
        print("[estatisticas] não gravei o cache em disco:", repr(e), flush=True)
    return corpo


def _recalcular_em_segundo_plano(versao):
    if _ESTATISTICAS_RECALCULANDO.is_set():
        return
    _ESTATISTICAS_RECALCULANDO.set()

    def _go():
        try:
            with _ESTATISTICAS_LOCK:
                if (_ESTATISTICAS_CACHE.get("v") or [None])[0] != versao:
                    _calcular_estatisticas(versao)
        except Exception as e:
            print("[estatisticas] recálculo falhou:", repr(e), flush=True)
        finally:
            _ESTATISTICAS_RECALCULANDO.clear()
    threading.Thread(target=_go, daemon=True).start()


def _estatisticas_json() -> bytes:
    """Estatísticas do banco com cache em memória + disco (sobrevive a
    reinício). Banco trocado pelo refresh_dataset: responde na hora com os
    números anteriores e recalcula em segundo plano (stale-while-revalidate).
    Sem nenhum cache (1ª vez): calcula na hora, uma única vez (trava)."""
    versao = _versao_db()
    cacheado = _ESTATISTICAS_CACHE.get("v")
    if cacheado and cacheado[0] == versao:
        return cacheado[1]
    if not cacheado:
        try:
            d = json.loads(_ESTATISTICAS_ARQUIVO.read_text(encoding="utf-8"))
            cacheado = (d["versao"], d["corpo"].encode("utf-8"))
            _ESTATISTICAS_CACHE["v"] = cacheado
            if cacheado[0] == versao:
                return cacheado[1]
        except (OSError, ValueError, KeyError):
            pass
    if cacheado:
        _recalcular_em_segundo_plano(versao)
        return cacheado[1]
    with _ESTATISTICAS_LOCK:
        cacheado = _ESTATISTICAS_CACHE.get("v")
        if cacheado and cacheado[0] == versao:
            return cacheado[1]
        return _calcular_estatisticas(versao)


@app.get("/segmentos", summary="Segmentos (divisões CNAE) com contagem")
def get_segmentos():
    return dataset_queries.segmentos()


@app.get("/processos/classes", summary="Classes de processo judicial mais frequentes (pro filtro do dashboard)")
def get_classes_processos(limite: int = Query(100, ge=1, le=418)):
    return dataset_queries.classes_processos(limite=limite)


@app.get("/sancoes/orgaos", summary="Órgãos sancionadores mais frequentes (pro filtro do dashboard)")
def get_orgaos_sancionadores(limite: int = Query(100, ge=1, le=169)):
    return dataset_queries.orgaos_sancionadores(limite=limite)


@app.get("/vinculos/ranking-doacoes", summary="Ranking de apoio financeiro eleitoral (TSE) — candidatos e empresas")
def get_ranking_doacoes(limite: int | None = Query(None, ge=1, description="Corta o resultado — omitido/None devolve todo mundo com vínculo"),
                        ano: str | None = Query("2026", description="Ano da eleição (None/vazio combina todos os anos disponíveis)")):
    return dataset_queries.ranking_doacoes_eleitorais(limite=limite, ano=ano or None)


@app.get("/vinculos/evolucao-eleitoral", summary="Total de apoio financeiro eleitoral (TSE) por ano, pro gráfico de evolução")
def get_evolucao_eleitoral():
    return dataset_queries.evolucao_apoio_financeiro_por_ano()


@app.get("/municipios/geojson", summary="Fronteiras dos 7 municípios da Grande Vitória (GeoJSON)", include_in_schema=False)
def get_municipios_geojson():
    # Sem isso o navegador pode cachear a versão antiga do arquivo (sem
    # Cache-Control não há garantia de revalidação) — mesmo problema que
    # o dashboard() já evita.
    return FileResponse(MUNICIPIOS_GEOJSON, media_type="application/geo+json",
                         headers={"Cache-Control": "no-cache"})


@app.get("/bairros/geojson", summary="Fronteiras dos bairros da Grande Vitória (GeoJSON, fonte: IJSN/GeoBases-ES)", include_in_schema=False)
def get_bairros_geojson():
    # Fonte: camada "IJSN - BAIRROS - ES" do GeoBases-ES (WFS, IDE do Espírito
    # Santo — ide.geobases.es.gov.br), Projeto Bairros da Coordenação de
    # Geoprocessamento do IJSN, publicada em 31/01/2012 (trabalho de campo
    # IJSN + prefeituras municipais). Filtrada aqui pros 7 municípios da
    # Grande Vitória (498 de 1471 bairros do estado) e com geometria
    # simplificada (mapshaper, dp 8%) pra não pesar no carregamento do mapa —
    # original teria ~3,9MB, esse arquivo fica em ~400KB.
    # Sem data de atualização mais recente na origem — bairro pode ter mudado
    # desde 2012 (criação/redivisão), é referência visual, não fonte de verdade.
    return FileResponse(BAIRROS_GEOJSON, media_type="application/geo+json",
                         headers={"Cache-Control": "no-cache"})


@app.get("/unidades-conservacao/geojson", summary="Unidades de Conservação e Zonas de Amortecimento que tocam a Grande Vitória (GeoJSON, fonte: MMA/CNUC + IEMA-ES via GeoBases-ES)", include_in_schema=False)
def get_unidades_conservacao_geojson():
    # Fonte: WFS do GeoBases-ES (mesmo servidor dos bairros) — camadas
    # geonode:mma_cnuc_uc_es_utf8_epsg_31984 (Cadastro Nacional de Unidades
    # de Conservação, federal+estadual+municipal) e
    # geonode:zn_amortecimento_ucs_estaduais (zonas de amortecimento das UCs
    # estaduais). Filtradas pros municípios da Grande Vitória (38 de 131 UCs
    # do estado + 2 de 10 zonas de amortecimento) e com geometria
    # simplificada (mapshaper, dp 10%) — original ~700KB, esse arquivo ~100KB.
    return FileResponse(UNIDADES_CONSERVACAO_GEOJSON, media_type="application/geo+json",
                         headers={"Cache-Control": "no-cache"})


@app.get("/fiscalizacao-ambiental/geojson", summary="Pontos de fiscalização/autuação ambiental (IDAF/IEMA-ES) na Grande Vitória (GeoJSON)", include_in_schema=False)
def get_fiscalizacao_ambiental_geojson():
    # Fonte: WFS do GeoBases-ES -- geonode:idaf_gelcof_fiscalizacao_2018_2024
    # (8.598 registros no estado) + geonode:iema_fiscalizacao_ambiental
    # (10.031). Filtrado pros 7 municípios (1.963 pontos). ATENÇÃO: essa
    # camada pública NÃO tem CNPJ/nome do autuado (só local+tipo+data+
    # gravidade) -- é sinal de PROXIMIDADE ("empresa perto de onde já houve
    # fiscalização/autuação"), não de identidade ("essa empresa foi
    # autuada"). Pra identidade seria preciso a planilha interna do IDAF.
    return FileResponse(FISCALIZACAO_AMBIENTAL_GEOJSON, media_type="application/geo+json",
                         headers={"Cache-Control": "no-cache"})


@app.get("/barragens/geojson", summary="Barragens licenciadas e dispensadas de licenciamento (IDAF-ES) na Grande Vitória (GeoJSON)", include_in_schema=False)
def get_barragens_geojson():
    # Fonte: WFS do GeoBases-ES -- geonode:idaf_gelcof_barragens_licenciadas
    # (1.027 no estado) + geonode:idaf_gelcof_cad_barragens_disp_licmto
    # (18.401). Filtrado pros 7 municípios (346). Tem campo `interessado`
    # (nome de quem requereu) -- dá pra cruzar por nome com sócios, diferente
    # da fiscalização/outorga (que só dá pra cruzar por proximidade).
    return FileResponse(BARRAGENS_GEOJSON, media_type="application/geo+json",
                         headers={"Cache-Control": "no-cache"})


@app.get("/outorgas-hidricas/geojson", summary="Outorgas de recursos hídricos (ANA/AGERH-ES) na Grande Vitória (GeoJSON)", include_in_schema=False)
def get_outorgas_hidricas_geojson():
    # Fonte: WFS do GeoBases-ES -- geonode:ana_agerh_outorga_es (15.521 no
    # estado, já vem em EPSG:4326). Filtrado pros 7 municípios (490). Mesma
    # limitação da fiscalização: sem nome do outorgado, só proximidade.
    return FileResponse(OUTORGAS_HIDRICAS_GEOJSON, media_type="application/geo+json",
                         headers={"Cache-Control": "no-cache"})


@app.get("/risco-geologico/geojson", summary="Setores de risco geológico/inundação na Grande Vitória (Defesa Civil/CPRM/PMRR, GeoJSON)", include_in_schema=False)
def get_risco_geologico_geojson():
    # Fonte: WFS do GeoBases-ES -- geonode:DC_AREAS_RISCO_ES_2018_UTF8 (Defesa
    # Civil, 924 no estado) + geonode:cprm_setores_de_risco_es_epsg_31984
    # (CPRM, 1.272) + 4 camadas PMRR (Plano Municipal de Redução de Risco) de
    # Serra e Viana, via SEDURB -- únicos 2 dos 7 municípios com PMRR próprio
    # nessa base. Filtrado pros 7 municípios e normalizado num schema único
    # (fonte/municipio/local/tipo/grau_risco) a partir de 6 camadas originais
    # com esquemas bem diferentes entre si (767 setores). Cobertura desigual
    # entre municípios: reflete onde a Defesa Civil/CPRM/prefeitura de fato
    # mapeou setores, não a ausência real de risco onde não há polígono.
    return FileResponse(RISCO_GEOLOGICO_GEOJSON, media_type="application/geo+json",
                         headers={"Cache-Control": "no-cache"})


@app.get("/criminalidade/bairros", summary="Ocorrências criminais agregadas por bairro (SESP-ES) — pro modo 'Crime' do mapa", include_in_schema=False)
def get_criminalidade_bairros():
    # Dado ESTÁTICO: microdados baixados manualmente do portal da SESP-ES
    # (não faz parte do pipeline ETL automático) e agregados por bairro em
    # reference/ocorrencias_bairro.json (script one-off, não versionado —
    # a fonte não traz coordenada exata, só município+bairro, então o join
    # com reference/bairros_grande_vitoria.geojson já vem pronto no arquivo).
    if not OCORRENCIAS_BAIRRO.exists():
        return JSONResponse({"bairros": []})
    return FileResponse(OCORRENCIAS_BAIRRO, media_type="application/json",
                         headers={"Cache-Control": "no-cache"})


@app.get("/municipios/risco", summary="Total e % de pendência jurídico-fiscal por município (respeita os filtros) — pro choropleth do mapa")
def get_municipios_risco(filtros: dict = Depends(filtros_comuns)):
    return dataset_queries.risco_por_municipio(**filtros)


@app.get("/empresas", summary="Busca empresas com filtros de prospecção")
def get_empresas(
    filtros: dict = Depends(filtros_comuns),
    limite: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return dataset_queries.buscar_empresas(limite=limite, offset=offset, **filtros)


# Cache do JSON já serializado do /mapa -- o dataset_queries.pontos_mapa() já
# cacheia o dict em si (evita a query de ~350 mil linhas de novo), mas o
# FastAPI ainda reserializava esse dict (jsonable_encoder + json.dumps) EM
# TODA chamada mesmo com o dict cacheado -- ~0,7-2s medidos só nisso pra
# 150-350 mil pontos. Cacheando os bytes já prontos, a segunda chamada em
# diante não paga nem a query nem a reserialização, só a leitura do dict.
_MAPA_JSON_CACHE = {}
_MAPA_JSON_CACHE_MAX = 30


@app.get("/mapa", summary="Pontos geocodificados (lat/long) para o mapa, com os mesmos filtros")
def get_mapa(
    request: Request,
    filtros: dict = Depends(filtros_comuns),
    limite: int = Query(20000, ge=1, le=400000),
    formato: str = Query("completo", pattern="^(completo|compacto)$",
                         description="completo = [{cnpj,nome,lat,lng,tem_pendencia}]; compacto = colunas "
                                     "sem o nome (usado pelo dashboard; ~1/6 do tamanho)"),
):
    try:
        db_mtime = config.DB_PATH.stat().st_mtime
    except OSError:
        db_mtime = None
    chave = json.dumps({"limite": limite, "formato": formato, **filtros}, sort_keys=True, default=str)
    # ETag: o navegador revalida e recebe 304 (sem corpo) enquanto o banco não muda.
    etag = 'W/"' + hashlib.sha1(f"{chave}|{db_mtime}".encode()).hexdigest()[:20] + '"'
    cabecalhos = {"ETag": etag, "Cache-Control": "no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=cabecalhos)
    cacheado = _MAPA_JSON_CACHE.get(chave)
    if cacheado and cacheado[0] == db_mtime:
        corpo = cacheado[1]
    else:
        resultado = dataset_queries.pontos_mapa(limite=limite, **filtros)
        if formato == "compacto":
            resultado = _mapa_compacto(resultado)
        corpo = json.dumps(resultado, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(_MAPA_JSON_CACHE) >= _MAPA_JSON_CACHE_MAX:
            _MAPA_JSON_CACHE.pop(next(iter(_MAPA_JSON_CACHE)))
        _MAPA_JSON_CACHE[chave] = (db_mtime, corpo)
    return Response(content=corpo, media_type="application/json", headers=cabecalhos)


def _mapa_compacto(resultado: dict) -> dict:
    """Pontos do mapa em colunas, ~1/6 do JSON completo (48 MB -> ~8 MB com a
    base inteira). Sem o nome (o dashboard busca ao passar o mouse).
    - ordenados pela latitude: `lat` vem como diferença para o anterior, em
      1e-5 grau (~1 m), quase sempre 1-2 dígitos;
    - `lng` em 1e-5 grau a partir de `base_lng`;
    - `cnpj`: os 14 dígitos de todos os pontos concatenados, na mesma ordem;
    - `pend`: "1"/"0" por ponto (tem pendência jurídico-fiscal).
    Decodificação: lat_i = base_lat + soma(lat[0..i]) / 1e5."""
    pts = [p for p in resultado.get("pontos", []) if p.get("lat") is not None and p.get("lng") is not None]
    pts.sort(key=lambda p: p["lat"])
    if not pts:
        return {"total": resultado.get("total", 0), "limite": resultado.get("limite"), "v": 1,
                "base_lat": 0, "base_lng": 0, "lat": [], "lng": [], "cnpj": "", "pend": ""}
    lats = [round(p["lat"] * 1e5) for p in pts]
    lngs = [round(p["lng"] * 1e5) for p in pts]
    base_lat, base_lng = lats[0], min(lngs)
    dlat, ant = [], base_lat
    for v in lats:
        dlat.append(v - ant)
        ant = v
    return {"total": resultado.get("total", len(pts)), "limite": resultado.get("limite"), "v": 1,
            "base_lat": base_lat / 1e5, "base_lng": base_lng / 1e5,
            "lat": dlat, "lng": [v - base_lng for v in lngs],
            "cnpj": "".join(str(p["cnpj"]).zfill(14)[:14] for p in pts),
            "pend": "".join("1" if p.get("tem_pendencia") else "0" for p in pts)}


@app.get("/empresas/perto", summary="Empresas geocodificadas num raio (km) de um ponto — combine com /geocode pra buscar perto de um endereço")
def get_perto(
    lat: float = Query(..., description="Latitude do centro"),
    lon: float = Query(..., description="Longitude do centro"),
    raio_km: float = Query(5, gt=0, le=100),
    filtros: dict = Depends(filtros_comuns),
    limite: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return dataset_queries.buscar_por_raio(
        lat=lat, lon=lon, raio_km=raio_km, limite=limite, offset=offset, **filtros)


@app.get("/geocode", summary="Geocodifica um endereço (Nominatim/OSM) para o mapa do modal")
def geocode(q: str = Query(..., min_length=4)):
    """Fallback quando a empresa ainda não foi geocodificada pela etapa `geo`:
    resolve o endereço em lat/lng via Nominatim (server-side, com User-Agent
    identificado — evita bloqueio/CORS do acesso direto pelo navegador).
    Retorna {'lat','lng'} ou {'lat':null} se não encontrar."""
    ponto = geocode_lib.resolver_endereco(q)
    return {"lat": ponto["lat"], "lng": ponto["lon"]}


def _cobrar_relatorio(request: Request, cnpj: str, origem: str) -> dict:
    """Login + cota mensal do relatório (visão 360º). Sem login → 401; cota
    esgotada → 429. Os dois devolvem os dados básicos da empresa, pra tela de
    bloqueio mostrar de quem é o relatório. Rever o mesmo CNPJ no mês não
    conta de novo."""
    basico = dataset_queries.dados_basicos_empresa(cnpj)
    if basico is None:
        raise HTTPException(status_code=404, detail=f"CNPJ {cnpj} não encontrado.")
    basico = {"cnpj": cnpj, **basico}
    if not contas.cadastro_ativo():
        return None  # cadastro ainda não configurado: relatório aberto, sem cota
    usuario = contas.usuario_da_requisicao(request)
    if usuario is None:
        raise HTTPException(status_code=401, detail={
            "erro": "login_necessario", "empresa": basico, "cota_gratis": contas.COTA_MENSAL,
            "mensagem": f"Cadastre-se grátis em {_SITE_URL_CONTAS} para ver {contas.COTA_MENSAL} "
                        "relatórios completos por mês. Pela API, envie a chave em 'Authorization: Bearer gv_...'."})
    uso = contas.consumir(usuario, cnpj, origem)
    if not uso["ok"]:
        raise HTTPException(status_code=429, detail={
            "erro": "cota_esgotada", "empresa": basico, **uso,
            "mensagem": f"Você já usou os {uso['cota']} relatórios de {uso['mes']}. A cota renova no dia 1º; "
                        "relatórios já abertos neste mês continuam liberados. O limite evita abuso e sobrecarga "
                        "do servidor; o banco completo é público para download no GitHub do projeto, sem limite."})
    return uso


@app.get("/empresas/{cnpj}", summary="Visão 360º de uma empresa pelo CNPJ (requer login ou chave; gasta 1 relatório da cota mensal)")
def get_empresa(
    cnpj: str,
    request: Request,
    processo_polo: list[str] = Query(None, description="Filtra a lista de processos exibida por polo (Réu/Autor/Terceiro/TODOS, repita o parâmetro pra combinar mais de um) — não afeta o resumo/pendência, que sempre considera o total real"),
    processo_classe: list[str] = Query(None, description="Filtra a lista de processos exibida pela(s) classe(s) exata(s) — repita o parâmetro pra combinar mais de uma"),
    sancao_tipo: list[str] = Query(None, description="Filtra a lista de sanções exibida por tipo (CEIS/CNEP/CEPIM/TRABALHO_ESCRAVO/TCEES - Contas Irregulares/TODOS, repita o parâmetro pra combinar mais de um) — não afeta o resumo/pendência"),
    sancao_orgao: str = Query(None, description="Filtra a lista de sanções exibida pelo órgão sancionador exato"),
    beneficio_tipo: list[str] = Query(None, description="Filtra a lista de benefícios fiscais exibida por tipo (RENUNCIA/IMUNE_ISENTO/HABILITADO/COMPETE_ES/TODOS, repita o parâmetro pra combinar mais de um) — não afeta o resumo"),
    vinculo_fonte: list[str] = Query(None, description="Filtra a lista de vínculos políticos exibida por fonte (TSE_DOACAO/TSE_CANDIDATURA/TODOS, repita o parâmetro pra combinar os dois) — não afeta o resumo"),
    pncp_categoria: list[str] = Query(None, description="Filtra a lista de contratos PNCP exibida pela(s) categoria(s) exata(s) — repita o parâmetro pra combinar mais de uma; não afeta o resumo"),
    ambiental_proximidade_tipo: list[str] = Query(None, description="Filtra a lista de proximidade ambiental exibida por tipo (fiscalizacao/barragem/outorga) — não afeta o resumo"),
):
    cnpj = "".join(ch for ch in cnpj if ch.isdigit())
    uso = _cobrar_relatorio(request, cnpj, "site" if request.cookies.get(contas.COOKIE_SESSAO) else "api")
    try:
        resultado = dataset_queries.obter_empresa(
            cnpj, processo_polo=processo_polo, processo_classe=processo_classe,
            sancao_tipo=sancao_tipo, sancao_orgao=sancao_orgao,
            beneficio_tipo=beneficio_tipo, vinculo_fonte=vinculo_fonte,
            pncp_categoria=pncp_categoria,
            ambiental_proximidade_tipo=ambiental_proximidade_tipo)
    except Exception:
        if uso and uso.get("novo"):  # falhou depois de cobrar: devolve a cota
            contas.estornar(contas.usuario_da_requisicao(request), cnpj, uso["mes"])
        raise
    if resultado is None:
        raise HTTPException(status_code=404, detail=f"CNPJ {cnpj} não encontrado.")
    if uso:
        resultado["cota"] = {k: uso[k] for k in ("usados", "cota", "mes")}
    return resultado


@app.get("/empresas/{cnpj}/midia", summary="Menções da empresa na mídia (Google Notícias + GDELT), sob demanda com cache de 7 dias")
def get_midia_empresa(cnpj: str, forcar: bool = Query(False, description="Ignora o cache e busca de novo"),
                      _usuario: dict = Depends(exigir_usuario)):
    """Busca a razão social (sem sufixo societário) e o nome fantasia entre aspas
    no Google Notícias e no GDELT. Termos como "fraude"/"operação"/"lavagem" só
    destacam a manchete como *possível* menção negativa (triagem de mídia
    adversa) — pode ser homônimo ou a empresa citada como vítima. Não entra na
    nota de integridade."""
    cnpj = "".join(ch for ch in cnpj if ch.isdigit())
    e = dataset_queries.dados_basicos_empresa(cnpj)
    if e is None:
        raise HTTPException(status_code=404, detail=f"CNPJ {cnpj} não encontrado.")
    return midia.mencoes(cnpj, e["razao_social"], e["nome_fantasia"], e["municipio"], forcar=forcar)


@app.get("/processos/{numero}/detalhes", summary="Detalhes de um processo pelo número (DataJud ou DJEN, CNJ), sob demanda com cache de 7 dias")
def get_processo_detalhes(
    numero: str,
    tribunal: str = Query(..., description="Sigla do tribunal (ex.: TJES, TRT17, TRF2)"),
    fonte: str = Query(..., pattern="^(datajud|djen)$", description="datajud = metadados e movimentações por instância; djen = intimações publicadas (texto, partes, advogados)"),
    forcar: bool = Query(False),
    _usuario: dict = Depends(exigir_usuario),
):
    """Consulta pelo NÚMERO do processo — sem cruzamento por nome. Os campos são
    repassados como a fonte oficial entrega."""
    numero = "".join(ch for ch in numero if ch.isdigit())
    if len(numero) != 20:
        raise HTTPException(status_code=400, detail="Número de processo deve ter 20 dígitos (padrão CNJ).")
    if not re.fullmatch(r"[A-Za-z0-9-]{2,12}", tribunal):
        raise HTTPException(status_code=400, detail="Sigla de tribunal inválida.")
    return processo_detalhes.detalhes(numero, tribunal, fonte, forcar=forcar)


@app.get("/classificar", summary="Classifica/pontua empresas por objetivo de prospecção")
def get_classificar(
    objetivo: str = Query("generico"),
    pref_telefone: bool = Query(None),
    pref_email: bool = Query(None),
    pref_whatsapp: bool = Query(None),
    pref_rede: bool = Query(None),
    portes: list[str] = Query(None),
    presenca: str = Query("indiferente"),
    fiscal: str = Query("indiferente"),
    municipio: str = Query(None),
    cnae_prefix: str = Query(None),
    texto: str = Query(None),
    capital_min: float = Query(None),
    capital_max: float = Query(None),
    limite: int = Query(50, ge=1, le=500),
):
    return dataset_queries.classificar_empresas(
        objetivo=objetivo, pref_telefone=pref_telefone, pref_email=pref_email,
        pref_whatsapp=pref_whatsapp, pref_rede=pref_rede, portes=portes,
        presenca=presenca, fiscal=fiscal, municipio=municipio,
        cnae_prefix=cnae_prefix, texto=texto, capital_min=capital_min,
        capital_max=capital_max, limite=limite,
    )


# --------------------------------------------------------------------------
# Exports
# --------------------------------------------------------------------------
@app.get("/export/colunas", summary="Colunas disponíveis pra exportação (Excel/PDF)")
def get_colunas_export():
    return {
        "disponiveis": dataset_queries.colunas_export_disponiveis(),
        "padrao": dataset_queries.COLUNAS_EXPORT_PADRAO,
    }


def _fmt_valor_export(v):
    """Formata valor pra exibição em texto (PDF) — BRL pra número grande de
    capital/lat/lng mantém casas decimais, resto vira string direta."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "SIM" if v else "—"
    return str(v)


@app.get("/export/empresas.xlsx", summary="Exporta a lista filtrada em Excel")
def export_xlsx(
    filtros: dict = Depends(filtros_comuns),
    colunas: list[str] = Query(None, description="Chaves de /export/colunas — vazio usa a seleção padrão"),
    _usuario: dict = Depends(exigir_usuario),
):
    import pandas as pd
    colunas_validas = dataset_queries.colunas_export_valida(colunas)
    catalogo = dataset_queries.colunas_export_disponiveis()
    dados = dataset_queries.exportar_empresas(max_linhas=20000, colunas=colunas_validas, **filtros)
    df = pd.DataFrame(dados, columns=colunas_validas)
    df = df.rename(columns={c: catalogo[c] for c in colunas_validas})
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        df.to_excel(w, index=False, sheet_name="Empresas")
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="empresas_grande_vitoria.xlsx"'},
    )


@app.get("/export/empresas.pdf", summary="Exporta a lista filtrada em PDF")
def export_pdf(
    filtros: dict = Depends(filtros_comuns),
    colunas: list[str] = Query(None, description="Chaves de /export/colunas — vazio usa a seleção padrão"),
    _usuario: dict = Depends(exigir_usuario),
):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet

    LIMITE_PDF = 1500
    colunas_validas = dataset_queries.colunas_export_valida(colunas)
    dados = dataset_queries.exportar_empresas(max_linhas=LIMITE_PDF, colunas=colunas_validas, **filtros)

    verde = colors.HexColor("#00c853")
    rotulo_peso = dataset_queries.colunas_export_rotulo_peso(colunas_validas)
    cabecalho = [r for r, _ in rotulo_peso]
    pesos = [p for _, p in rotulo_peso]
    largura_util = landscape(A4)[0] - 24 * mm
    col_widths = [largura_util * (p / sum(pesos)) for p in pesos]
    # Trunca proporcional à largura da coluna (mm da coluna / mm por char)
    cortes = [max(4, int(w / mm / 1.7)) for w in col_widths]

    def corta(v, n):
        s = _fmt_valor_export(v)
        return s if len(s) <= n else s[: n - 1] + "…"

    linhas = [cabecalho]
    for d in dados:
        linhas.append([corta(d.get(c), n) for c, n in zip(colunas_validas, cortes)])

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=14 * mm, bottomMargin=12 * mm)
    styles = getSampleStyleSheet()
    titulo = Paragraph(
        f"<b>Empresas da Grande Vitória (ES)</b> — {len(dados)} empresas"
        + (f" (limitado a {LIMITE_PDF})" if len(dados) >= LIMITE_PDF else ""),
        styles["Title"])
    fonte = 7 if len(colunas_validas) <= 10 else 6
    tabela = Table(linhas, repeatRows=1, colWidths=col_widths)
    tabela.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), verde),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.black),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), fonte),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eafaf0")]),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#c8e6d4")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    doc.build([titulo, Spacer(1, 6), tabela])
    buf.seek(0)
    return StreamingResponse(
        buf, media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="empresas_grande_vitoria.pdf"'},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
