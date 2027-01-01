"""
Camada de consultas do dataset consolidado — usada pelo servidor MCP
(mcp_server.py), pela API REST e pelo dashboard (api.py), pra não duplicar SQL.

Todas as funções abrem o SQLite em modo somente-leitura e usam queries
parametrizadas (sem interpolação de input do usuário) para evitar injeção.
"""
import json
import math
import re
import sqlite3
import unicodedata
from contextlib import contextmanager

import config
from src import avaliacao_integridade

# Tabela CNAE (código de 7 dígitos -> descrição), extraída da base oficial
# da Receita Federal e versionada em reference/cnaes.json.
try:
    _CNAE = json.loads((config.BASE_DIR / "reference" / "cnaes.json").read_text(encoding="utf-8"))
except Exception:
    _CNAE = {}

# Situação cadastral (código da Receita -> nome).
_SITUACAO = {"01": "Nula", "02": "Ativa", "03": "Suspensa",
             "04": "Inapta", "08": "Baixada"}

# Qualificação do sócio (código -> nome), da base oficial da RF.
try:
    _QUALIF = json.loads((config.BASE_DIR / "reference" / "qualificacoes.json").read_text(encoding="utf-8"))
except Exception:
    _QUALIF = {}

# Faixa etária (código da RF -> descrição).
_FAIXA = {"0": "Não informada", "1": "0 a 12", "2": "13 a 20", "3": "21 a 30",
          "4": "31 a 40", "5": "41 a 50", "6": "51 a 60", "7": "61 a 70",
          "8": "71 a 80", "9": "acima de 80"}


def qualif_desc(codigo):
    return _QUALIF.get(str(codigo or "").strip())


def faixa_desc(codigo):
    return _FAIXA.get(str(codigo or "").strip())


def cnae_desc(codigo):
    return _CNAE.get(str(codigo or "").strip())


# Valor de vínculo eleitoral (doação, doador originário ou fornecedor de
# campanha) não é coluna estruturada em vinculos_politicos — só vem embutido
# no texto livre de `detalhe`, tipo "Doou R$ 8.500,00 pra campanha de ...",
# "Empresa é a fonte original de R$ X doados pra campanha de ...", ou
# "Forneceu produto/serviço (R$ X, N despesa(s)) pra campanha de ..."
# (fontes TSE_DOACAO / TSE_DOADOR_ORIGINARIO / TSE_FORNECEDOR_CAMPANHA,
# ver grande_vitoria_empresas_extracao/src/tse_ingest.py) — regex genérica
# (primeiro "R$ <número>" no texto) cobre as três frases. Exige 2 casas
# decimais (\d{2}) pra não "vazar" pro próximo número quando o texto segue
# com mais coisa depois de uma vírgula (ex.: "R$ 136.492,50, 40 despesa(s))"
# -- sem essa borda, [\d.,]+ ganancioso capturava a vírgula seguinte junto
# e o float() quebrava, devolvendo None).
_RE_VALOR_DOACAO = re.compile(r"R\$ ([\d.]+,\d{2})")


def valor_doacao(detalhe) -> float | None:
    if not detalhe:
        return None
    m = _RE_VALOR_DOACAO.search(detalhe)
    if not m:
        return None
    try:
        return float(m.group(1).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def situacao_desc(codigo):
    return _SITUACAO.get(str(codigo or "").strip())


def url_jusbrasil(numero_processo) -> str | None:
    """Monta a URL de busca do Jusbrasil a partir do número do processo,
    extraindo só os 20 dígitos do padrão CNJ puro — descarta sufixos como
    "TRT17" que às vezes vêm junto no dado bruto. Mesma lógica usada no
    botão "Ver Processo" do dashboard (dashboard/index.html)."""
    if not numero_processo:
        return None
    cnj = re.sub(r"\D", "", str(numero_processo))[:20]
    if not cnj:
        return None
    return f"https://www.jusbrasil.com.br/busca?q={cnj}"


def _sem_acento(texto: str) -> str:
    if not texto:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in nfkd if not unicodedata.combining(c)).upper().strip()


def _lista_valores(v) -> list:
    """Normaliza um filtro de submenu que pode vir como valor único (uso
    programático via API/MCP) ou lista (multi-select do dashboard — mesmo
    `<select multiple>`, um parâmetro repetido na querystring) numa lista
    sem vazios nem o sentinel 'TODOS' ('qualquer valor', mantido por
    compatibilidade com quem já chamava a API assim)."""
    valores = v if isinstance(v, (list, tuple, set)) else ([v] if v else [])
    return [x for x in valores if x and x != "TODOS"]


def _distancia_km(lat1, lon1, lat2, lon2):
    """Distância em linha reta (Haversine) entre dois pontos, em km. SQLite
    não tem função geoespacial nativa — registrada como função SQL custom
    (`distancia_km`) em cada conexão, ver _conn()."""
    if None in (lat1, lon1, lat2, lon2):
        return None
    R = 6371.0  # raio médio da Terra, km
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


# CPF no nome do MEI/empresário individual (01/01/2027). A Receita põe o CPF do
# titular no fim da razão social ("FULANO DE TAL 12345678909"). O banco fica
# como veio; tudo o que lê por aqui (dashboard, API, MCP, páginas de SEO,
# export) recebe o CPF mascarado no padrão da Receita para sócios
# (***.456.789-**). Vale para qualquer nome que termine em 11 dígitos.
_CPF_NO_NOME = re.compile(r"^(.*\S)\s+\d{3}(\d{3})(\d{3})\d{2}$")
_COLUNAS_NOME = frozenset({"razao_social", "nome"})


def mascarar_cpf_nome(nome):
    if not isinstance(nome, str) or not nome[-1:].isdigit():
        return nome
    m = _CPF_NO_NOME.match(nome)
    return f"{m.group(1)} ***.{m.group(2)}.{m.group(3)}-**" if m else nome


def _linha(cursor, row):
    for i, col in enumerate(cursor.description):
        if col[0] in _COLUNAS_NOME and isinstance(row[i], str) and row[i][-1:].isdigit():
            novo = mascarar_cpf_nome(row[i])
            if novo is not row[i]:
                row = row[:i] + (novo,) + row[i + 1:]
    return sqlite3.Row(cursor, row)


@contextmanager
def _conn():
    uri = f"file:{config.DB_PATH}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = _linha
    # mmap deixa o SO cachear o arquivo direto (evita cópia pra buffer do
    # SQLite a cada leitura); cache_size maior reduz I/O em consultas
    # repetidas — o banco só cresce (hoje ~65MB+) e é só leitura aqui.
    conn.execute("PRAGMA mmap_size = 268435456")  # 256MB
    conn.execute("PRAGMA cache_size = -20000")     # ~20MB de cache de página
    conn.create_function("distancia_km", 4, _distancia_km, deterministic=True)
    try:
        yield conn
    finally:
        conn.close()


CRITERIOS_FORTES_DD = ("cnpj", "razao_social", "cpf_mascarado+nome")


def _integridade_ok(conn) -> bool:
    """O pré-cálculo de nota (integridade_empresas) existe nesta cópia do banco
    E foi gerado com a mesma versão da metodologia que está rodando?"""
    if not _tabela_existe(conn, "integridade_meta"):
        return False
    row = conn.execute("SELECT versao FROM integridade_meta").fetchone()
    return bool(row) and row[0] == avaliacao_integridade.VERSAO


def dados_basicos_empresa(cnpj: str) -> dict | None:
    """Razão social, nome fantasia e município — pra busca de mídia."""
    with _conn() as c:
        row = c.execute("SELECT razao_social, nome_fantasia, municipio FROM empresas "
                        "WHERE cnpj = ?", (cnpj,)).fetchone()
    if row is None:
        return None
    return {"razao_social": row[0], "nome_fantasia": row[1], "municipio": row[2]}


def _tabela_existe(conn, nome: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nome,)
    ).fetchone() is not None


def _coluna_existe(conn, tabela: str, coluna: str) -> bool:
    return any(r[1] == coluna for r in conn.execute(f"PRAGMA table_info({tabela})"))


def _buscar_perfis_candidatos(conn, chaves: set[tuple[str, str]]) -> dict[tuple[str, str], dict]:
    """Busca em lote o perfil rico do TSE (foto, redes sociais, bens
    declarados, dados pessoais) pra um conjunto de (sq_candidato, ano) --
    ver grande_vitoria_empresas_extracao/src/tse_ingest.py (26/09/2026).
    Retorna só as chaves encontradas (perfil ainda não importado = ausente
    do dict, não erro). Usado tanto por `_anexar_perfil_candidato` (por
    vínculo) quanto por `ranking_doacoes_eleitorais` (por candidato do
    ranking)."""
    if not chaves or not _tabela_existe(conn, "candidatos_perfil"):
        return {}
    tem_bens = _tabela_existe(conn, "candidatos_bens")
    perfis = {}
    for sq, ano in chaves:
        row = conn.execute(
            "SELECT nome_candidato, nome_urna, cargo, partido, municipio, situacao, genero, "
            "raca_cor, grau_instrucao, estado_civil, idade, naturalidade, ocupacao, tem_foto, "
            "redes_sociais, valor_total_bens FROM candidatos_perfil WHERE sq_candidato = ? AND ano = ?",
            (sq, ano)
        ).fetchone()
        if row is None:
            continue
        perfil = dict(row)
        try:
            perfil["redes_sociais"] = json.loads(perfil["redes_sociais"]) if perfil["redes_sociais"] else []
        except (TypeError, ValueError):
            perfil["redes_sociais"] = []
        perfil["foto_url"] = f"/candidatos/{ano}/{sq}/foto.jpg" if perfil["tem_foto"] else None
        if tem_bens:
            perfil["bens"] = [dict(r) for r in conn.execute(
                "SELECT tipo_bem, descricao, valor FROM candidatos_bens "
                "WHERE sq_candidato = ? AND ano = ? ORDER BY valor DESC", (sq, ano)
            )]
        else:
            perfil["bens"] = []
        perfis[(sq, ano)] = perfil
    return perfis


def _anexar_perfil_candidato(conn, vinculos: list[dict]) -> None:
    """Enriquece cada linha de vinculos_politicos que tenha `sq_candidato`
    com o perfil rico do TSE. Modifica `vinculos` in-place, adicionando a
    chave `perfil_candidato` (None quando não há sq_candidato ou o perfil
    ainda não foi importado -- ex.: vínculo PEP, que não vem do TSE)."""
    chaves = {(v["sq_candidato"], v["ano"]) for v in vinculos if v.get("sq_candidato") and v.get("ano")}
    perfis = _buscar_perfis_candidatos(conn, chaves)
    for v in vinculos:
        v["perfil_candidato"] = perfis.get((v.get("sq_candidato"), v.get("ano")))


def _fts_query(texto: str) -> str:
    """Converte texto livre numa query FTS5 (prefixo de cada palavra, AND
    implícito) — ex.: 'cyber suite' -> 'cyber* suite*'. Cada termo é escapado
    entre aspas duplas pra não quebrar com caractere especial do FTS5."""
    termos = re.findall(r"\w+", texto, flags=re.UNICODE)
    if not termos:
        return '""'
    return " ".join(f'"{t}"*' for t in termos)


# Colunas de ordenação permitidas (whitelist — nunca vem direto do usuário).
_ORDENAR_POR = {"razao_social", "capital_social", "municipio", "porte", "cnpj"}

def _tel_valido(col="e.telefone"):
    """Telefone com pelo menos 8 dígitos e nada além de dígitos depois de
    tirar a formatação. A base tem lixo como "(nan) nan" (NaN do pandas
    formatado na ingestão) e "(27) 0", que contavam como "com telefone"."""
    limpo = (f"replace(replace(replace(replace(replace({col},'(',''),')',''),"
             f"' ',''),'-',''),'.','')")
    return f"(length({limpo}) >= 8 AND {limpo} NOT GLOB '*[^0-9]*')"


# Processo achado pelo NOME DO SÓCIO no DJEN (match_confianca='socio'): a API
# só confirma pelo nome, sem CPF, então homônimo de qualquer lugar do país
# entra. Em nov/2026 81% dessas linhas eram de tribunais fora do ES (TJSP,
# TJMG, TJBA...). Mostramos só os de tribunais com jurisdição no ES, numa
# seção separada do modal, e eles não contam em filtro, contagem nem
# pendência da empresa. TRF2 cobre RJ+ES (não dá pra separar pela sigla).
TRIBUNAIS_ES = ("TJES", "TRT17", "TRF2", "TRE-ES")
_TRIBUNAIS_ES_SQL = ",".join(f"'{t}'" for t in TRIBUNAIS_ES)


# Expressão de pendência jurídico-fiscal (empresa tem registro em qualquer
# tabela satélite). Usada tanto como filtro quanto como coluna calculada.
_PENDENCIA_EXPR = (
    # Processo judicial só conta como pendência quando a empresa é RÉ — sendo
    # autora (ex.: cobrando uma dívida) não é um passivo/risco para quem
    # avalia a empresa como prospect. match_confianca='socio' exclui processo
    # achado só pelo nome do sócio (ação pessoal dele, não da empresa) -- sem
    # esse filtro a listagem divergia do detalhe (obter_empresa), que já
    # filtrava isso (achado real: NAZCA LTDA, CNPJ 66.240.957/0001-13).
    "(EXISTS (SELECT 1 FROM processos_judiciais p WHERE p.cnpj_empresa = e.cnpj AND p.polo = 'Réu' AND p.match_confianca != 'socio'{ND_p}) "
    "OR EXISTS (SELECT 1 FROM sancoes_administrativas s WHERE s.cnpj_empresa = e.cnpj) "
    "OR EXISTS (SELECT 1 FROM infracoes_ambientais i WHERE i.cnpj_empresa = e.cnpj) "
    "OR EXISTS (SELECT 1 FROM dividas_ativas d WHERE d.cnpj_empresa = e.cnpj))"
)

# Processos DESCARTADOS (homônimo comprovado: a publicação traz outro CNPJ junto
# ao nome — ver processos_descartados, gerada pelo djen_completo no repo de ETL)
# saem da pendência, das contagens e da lista do modal. A tabela pode não
# existir numa cópia antiga do banco — aí a cláusula some.
_descartados_cache = {"mtime": None, "existe": False}


def _tem_descartados() -> bool:
    try:
        mtime = config.DB_PATH.stat().st_mtime
    except OSError:
        return False
    if _descartados_cache["mtime"] != mtime:
        with _conn() as c:
            _descartados_cache.update(mtime=mtime, existe=_tabela_existe(c, "processos_descartados"))
    return _descartados_cache["existe"]


# Tabelas opcionais (geradas no ETL local) usadas direto em _filtros_sql, sem
# passar flag tem_* por todas as funções: existência cacheada pelo mtime do banco.
_tabelas_cache = {"mtime": None, "nomes": frozenset()}


def _tem_tabela(nome: str) -> bool:
    try:
        mtime = config.DB_PATH.stat().st_mtime
    except OSError:
        return False
    if _tabelas_cache["mtime"] != mtime:
        with _conn() as c:
            nomes = frozenset(r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'"))
        _tabelas_cache.update(mtime=mtime, nomes=nomes)
    return nome in _tabelas_cache["nomes"]


_colunas_cache = {"mtime": None, "cols": {}}


def _tem_coluna(tabela: str, coluna: str) -> bool:
    """Coluna existe (cacheado pelo mtime do banco) — para colunas que chegam
    depois da tabela, ex.: redes_sociais.whatsapp (15/11/2026)."""
    if not _tem_tabela(tabela):
        return False
    mtime = _tabelas_cache["mtime"]
    if _colunas_cache["mtime"] != mtime:
        _colunas_cache.update(mtime=mtime, cols={})
    if tabela not in _colunas_cache["cols"]:
        with _conn() as c:
            _colunas_cache["cols"][tabela] = frozenset(r[1] for r in c.execute(f"PRAGMA table_info({tabela})"))
    return coluna in _colunas_cache["cols"][tabela]


# Raiz com alguma rede social publicada no próprio site (tabela redes_sociais).
_TEM_REDE = ("(rs.instagram IS NOT NULL OR rs.facebook IS NOT NULL OR rs.linkedin IS NOT NULL "
             "OR rs.youtube IS NOT NULL OR rs.x IS NOT NULL OR rs.tiktok IS NOT NULL)")

# Recuperação judicial / falência (desde 15/11/2026). A MARCA (selo e filtro)
# vem só da Receita, que acrescenta "EM RECUPERACAO JUDICIAL" / "MASSA FALIDA"
# à razão social — exato. Os processos do DJEN dessas classes aparecem no modal
# como informação neutra: o polo do DJEN não identifica a devedora (testado em
# 15/11/2026: Banco do Brasil "Réu" na falência da COFAVI; ADM, Ingram Micro e
# Viatris "Autor" em recuperações de devedores delas).
_INSOLV_NOME = ("(e.razao_social LIKE '%RECUPERACAO JUDICIAL%' OR e.razao_social LIKE '%RECUPERAÇÃO JUDICIAL%' "
                "OR e.razao_social LIKE '%MASSA FALIDA%' OR e.razao_social LIKE '%EM FALENCIA%')")
_INSOLV_CLASSE = ("(classe LIKE '%RECUPERA%O JUDICIAL%' OR classe LIKE '%RECUPERA%O EXTRAJUDICIAL%' "
                  "OR classe LIKE 'FAL%NCIA DE EMPRES%' OR classe LIKE 'INSOLV%NCIA REQUERIDA%')")

# Validação do vínculo empresa↔processo (processos_djen_resumo.validacao, ver
# djen_completo.gerar_resumo no ETL). Só as que ficam no site — cnpj_divergente
# e homonimo_provavel já são descartadas.
VALIDACOES_PROCESSO = ("cnpj_confirmado", "nome_unico_brasil", "nome_repetido", "homonimo_mesmo_estado")
RELACOES_GRUPO = ("socio_em_comum", "empresa_socia", "participacao")


def _nao_descartado(alias: str) -> str:
    if not _tem_descartados():
        return ""
    return (f" AND NOT EXISTS (SELECT 1 FROM processos_descartados pd WHERE pd.cnpj_empresa = "
            f"{alias}.cnpj_empresa AND pd.numero_processo = {alias}.numero_processo)")


def _pend() -> str:
    return _PENDENCIA_EXPR.replace("{ND_p}", _nao_descartado("p"))


def _filtros_sql(*, tem_contato=False, tem_fts=False, tem_contratos=False,
                 tem_beneficios=False, tem_vinculos=False, tem_pncp=False, tem_marcas=False,
                 tem_uc=False, tem_ambiental_prox=False, tem_risco_geologico=False,
                 tem_dd=False, integ_ok=False,
                 com_ocorrencia_socio=None, ocorrencia_fonte=None, ocorrencia_criterio_forte=None, nivel_integridade=None,
                 com_socio_estrangeiro=None, socio_estrangeiro_gafi=None,
                 com_grupo_economico=None, grupo_relacao=None, grupo_min_empresas=None,
                 processo_validacao=None,
                 municipio=None, cnae=None, cnae_prefix=None,
                 porte=None, regime_tributario=None, texto=None, tem_pendencia=None,
                 com_telefone=None, com_email=None, com_whatsapp=None,
                 com_rede_social=None, com_site=None, capital_min=None, capital_max=None,
                 com_processos=None, com_sancoes=None, com_ambiental=None, com_divida=None,
                 com_trabalho_escravo=None, com_cepim=None, com_leniencia=None,
                 com_contratos_governamentais=None,
                 com_renuncia_fiscal=None, com_imune_isento=None, com_habilitado_beneficio=None,
                 com_vinculo_politico=None, com_contrato_pncp=None, com_marca_registrada=None,
                 com_incentivo_estadual=None, com_devedor_contumaz=None, com_insolvencia=None, com_par_es=None, com_contrato_tcees=None, com_contrato_estadual_es=None, processo_polo=None, processo_classe=None,
                 sancao_tipo=None, sancao_orgao=None,
                 com_beneficio_fiscal=None, beneficio_tipo=None,
                 vinculo_fonte=None, pncp_categoria=None,
                 com_unidade_conservacao=None,
                 com_ambiental_proximidade=None, ambiental_proximidade_tipo=None,
                 com_risco_geologico=None, risco_geologico_grau=None,
                 socio=None, cnpj=None):
    """Monta a cláusula WHERE (sobre o alias `e` = empresas) e os parâmetros."""
    where, params = [], []
    if cnpj:
        so_digitos = "".join(c for c in str(cnpj) if c.isdigit())
        if so_digitos:
            where.append("e.cnpj LIKE ?")
            params.append(f"%{so_digitos}%")
    if municipio:
        valores = municipio if isinstance(municipio, (list, tuple, set)) else [municipio]
        valores = [_sem_acento(v) for v in valores if v]
        if valores:
            where.append(f"e.municipio IN ({','.join('?' for _ in valores)})")
            params.extend(valores)
    if cnae:
        where.append("(e.cnae_principal = ? OR e.cnae_secundarios LIKE ?)")
        params.extend([cnae, f"%{cnae}%"])
    if cnae_prefix:
        where.append("e.cnae_principal LIKE ?")
        params.append(f"{cnae_prefix}%")
    if porte:
        where.append("e.porte = ?")
        params.append(porte)
    if regime_tributario:
        where.append("e.regime_tributario = ?")
        params.append(regime_tributario)
    if texto:
        if tem_fts:
            # FTS5: casa por PALAVRA (prefixo), não substring solto no meio
            # da palavra como o LIKE antigo — mais rápido (não varre a
            # tabela inteira) e já ignora acento (tokenizer remove_diacritics).
            where.append(
                "e.cnpj IN (SELECT cnpj FROM empresas_fts WHERE empresas_fts MATCH ?)"
            )
            params.append(_fts_query(texto))
        else:
            where.append("(e.razao_social LIKE ? OR e.nome_fantasia LIKE ?)")
            params.extend([f"%{texto}%", f"%{texto}%"])
    if socio:
        where.append("EXISTS (SELECT 1 FROM socios so WHERE so.cnpj_empresa = e.cnpj "
                     "AND so.nome_socio LIKE ?)")
        params.append(f"%{socio}%")
    if com_telefone:
        where.append(_tel_valido())
    if com_email:
        where.append("e.email IS NOT NULL AND e.email != ''")
    if capital_min is not None:
        where.append("e.capital_social >= ?")
        params.append(capital_min)
    if capital_max is not None:
        where.append("e.capital_social <= ?")
        params.append(capital_max)
    if tem_pendencia is True:
        where.append(_pend())
    elif tem_pendencia is False:
        where.append("NOT " + _pend())
    # Filtros por tipo específico de pendência jurídico-fiscal.
    if com_processos:
        # Padrão (processo_polo não informado) continua só Réu -- é o que
        # conta como pendência/risco (ver _pend()). processo_polo e
        # processo_classe aceitam valor único OU lista (multi-select do
        # dashboard) — "TODOS" (sentinel de compat) = qualquer polo.
        #
        # IMPORTANTE: marcar 2+ valores num submenu é "E", não "OU" -- ex.:
        # marcar "Doação" + "Candidatura" em vínculo político deve exigir que
        # a empresa tenha os DOIS tipos de registro, não só qualquer um deles
        # (um IN() sozinho daria "OU" e bastaria ter só um dos dois pra
        # bater). Por isso, quando uma dimensão tem 2+ valores marcados, ela
        # "explode" numa EXISTS separada por valor (todas ANDadas por estarem
        # na lista `where`, que é unida com AND no final da função).
        polos = _lista_valores(processo_polo)
        classes = _lista_valores(processo_classe)
        validacoes = [v for v in _lista_valores(processo_validacao) if v in VALIDACOES_PROCESSO]
        if _lista_valores(processo_validacao) and not validacoes:
            where.append("0")  # só valor desconhecido: nada bate (não ignora em silêncio)

        def _cond_processo(polo_fixo, classe_fixo):
            """EXISTS de UMA linha que satisfaz polo_fixo (ou o default Réu,
            se None e nada foi marcado) e classe_fixo (se informado)."""
            p = []
            if validacoes:
                # Vínculo conferido no arquivo do DJEN (OU entre os marcados);
                # processo sem resumo/validação não entra. Parte do resumo (PK
                # cnpj_empresa+processo) — bem menor que processos_judiciais.
                if not _tem_tabela("processos_djen_resumo"):
                    return "0", []
                sql = ("EXISTS (SELECT 1 FROM processos_djen_resumo rv JOIN processos_judiciais pr "
                       "ON pr.cnpj_empresa = rv.cnpj_empresa AND pr.numero_processo = rv.numero_processo "
                       "WHERE rv.cnpj_empresa = e.cnpj AND rv.validacao IN "
                       f"({','.join('?' for _ in validacoes)}) AND pr.match_confianca != 'socio'"
                       + _nao_descartado("pr"))
                p.extend(validacoes)
            else:
                sql = ("EXISTS (SELECT 1 FROM processos_judiciais pr WHERE pr.cnpj_empresa = e.cnpj"
                       " AND pr.match_confianca != 'socio'" + _nao_descartado("pr"))
            if polo_fixo is not None:
                sql += " AND pr.polo = ?"
                p.append(polo_fixo)
            elif not processo_polo:
                sql += " AND pr.polo = 'Réu'"
            if classe_fixo is not None:
                sql += " AND pr.classe = ?"
                p.append(classe_fixo)
            sql += ")"
            return sql, p

        if len(classes) > 1 and len(polos) > 1:
            # múltiplos nos dois -- decoupla (senão o cruzamento polo×classe
            # vira restritivo demais: precisaria da MESMA linha casando cada
            # combinação). Exige processo de CADA polo marcado e, à parte,
            # processo de CADA classe marcada.
            for pl in polos:
                sql, p = _cond_processo(pl, None)
                where.append(sql); params.extend(p)
            for c in classes:
                sql, p = _cond_processo(None, c)
                where.append(sql); params.extend(p)
        elif len(classes) > 1:
            # só classe é múltipla -- pra CADA classe marcada, uma linha
            # daquela classe no polo selecionado (ou Réu, por padrão).
            polo_fixo = polos[0] if polos else None
            for c in classes:
                sql, p = _cond_processo(polo_fixo, c)
                where.append(sql); params.extend(p)
        elif len(polos) > 1:
            classe_fixa = classes[0] if classes else None
            for pl in polos:
                sql, p = _cond_processo(pl, classe_fixa)
                where.append(sql); params.extend(p)
        else:
            # nenhuma múltipla -- comportamento original (0 ou 1 valor cada).
            sql, p = _cond_processo(polos[0] if polos else None, classes[0] if classes else None)
            where.append(sql); params.extend(p)
    if com_sancoes:
        # sancao_tipo aceita lista (múltiplos = "E", mesma lógica acima);
        # sancao_orgao continua valor único (não é multi-select no dashboard).
        tipos_sanc = _lista_valores(sancao_tipo)
        if len(tipos_sanc) > 1:
            for t in tipos_sanc:
                sql = "EXISTS (SELECT 1 FROM sancoes_administrativas s WHERE s.cnpj_empresa = e.cnpj AND s.tipo = ?"
                p = [t]
                if sancao_orgao:
                    sql += " AND s.orgao_sancionador = ?"
                    p.append(sancao_orgao)
                sql += ")"
                where.append(sql); params.extend(p)
        else:
            cond_sanc = "EXISTS (SELECT 1 FROM sancoes_administrativas s WHERE s.cnpj_empresa = e.cnpj"
            params_sanc = []
            if tipos_sanc:
                cond_sanc += " AND s.tipo = ?"
                params_sanc.append(tipos_sanc[0])
            if sancao_orgao:
                cond_sanc += " AND s.orgao_sancionador = ?"
                params_sanc.append(sancao_orgao)
            cond_sanc += ")"
            where.append(cond_sanc)
            params.extend(params_sanc)
    if com_ambiental:
        where.append("EXISTS (SELECT 1 FROM infracoes_ambientais i WHERE i.cnpj_empresa = e.cnpj)")
    if com_divida:
        where.append("EXISTS (SELECT 1 FROM dividas_ativas d WHERE d.cnpj_empresa = e.cnpj)")
    # Alertas de risco específicos (subtipos de sanção administrativa).
    if com_trabalho_escravo:
        where.append("EXISTS (SELECT 1 FROM sancoes_administrativas s WHERE s.cnpj_empresa = e.cnpj "
                     "AND s.tipo = 'TRABALHO_ESCRAVO')")
    if com_cepim:
        where.append("EXISTS (SELECT 1 FROM sancoes_administrativas s WHERE s.cnpj_empresa = e.cnpj "
                     "AND s.tipo = 'CEPIM')")
    if com_leniencia:
        where.append("EXISTS (SELECT 1 FROM sancoes_administrativas s WHERE s.cnpj_empresa = e.cnpj "
                     "AND s.tipo = 'LENIENCIA')")
    if com_contratos_governamentais:
        if not tem_contratos:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            where.append("EXISTS (SELECT 1 FROM contratos_governamentais c WHERE c.cnpj_empresa = e.cnpj)")
    if com_renuncia_fiscal or com_imune_isento or com_habilitado_beneficio or com_incentivo_estadual:
        if not tem_beneficios:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            if com_renuncia_fiscal:
                where.append("EXISTS (SELECT 1 FROM beneficios_fiscais b WHERE b.cnpj_empresa = e.cnpj "
                             "AND b.tipo = 'RENUNCIA')")
            if com_imune_isento:
                where.append("EXISTS (SELECT 1 FROM beneficios_fiscais b WHERE b.cnpj_empresa = e.cnpj "
                             "AND b.tipo = 'IMUNE_ISENTO')")
            if com_habilitado_beneficio:
                where.append("EXISTS (SELECT 1 FROM beneficios_fiscais b WHERE b.cnpj_empresa = e.cnpj "
                             "AND b.tipo = 'HABILITADO')")
            if com_incentivo_estadual:
                where.append("EXISTS (SELECT 1 FROM beneficios_fiscais b WHERE b.cnpj_empresa = e.cnpj "
                             "AND b.tipo = 'COMPETE_ES')")
    # com_beneficio_fiscal + beneficio_tipo consolida os 4 filtros acima num só
    # checkbox com submenu de tipo (mesmo padrão de com_processos/com_sancoes)
    # — os 4 booleanos antigos continuam funcionando (compat com quem já usa
    # a API), só não são mais expostos como checkboxes separados no dashboard.
    if com_beneficio_fiscal:
        if not tem_beneficios:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            tipos_ben = _lista_valores(beneficio_tipo)
            if len(tipos_ben) > 1:
                # 2+ marcados = "E": precisa ter registro de CADA tipo, não só de algum.
                for t in tipos_ben:
                    where.append("EXISTS (SELECT 1 FROM beneficios_fiscais b WHERE b.cnpj_empresa = e.cnpj AND b.tipo = ?)")
                    params.append(t)
            else:
                cond_ben = "EXISTS (SELECT 1 FROM beneficios_fiscais b WHERE b.cnpj_empresa = e.cnpj"
                p = []
                if tipos_ben:
                    cond_ben += " AND b.tipo = ?"
                    p.append(tipos_ben[0])
                cond_ben += ")"
                where.append(cond_ben)
                params.extend(p)
    if com_vinculo_politico:
        if not tem_vinculos:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            fontes = _lista_valores(vinculo_fonte)
            if len(fontes) > 1:
                # 2+ marcadas = "E": precisa ter vínculo de CADA fonte (ex.:
                # doação E candidatura), não só de uma delas.
                for f in fontes:
                    where.append("EXISTS (SELECT 1 FROM vinculos_politicos v WHERE v.cnpj_empresa = e.cnpj AND v.fonte = ?)")
                    params.append(f)
            else:
                cond_vinc = "EXISTS (SELECT 1 FROM vinculos_politicos v WHERE v.cnpj_empresa = e.cnpj"
                p = []
                if fontes:
                    cond_vinc += " AND v.fonte = ?"
                    p.append(fontes[0])
                cond_vinc += ")"
                where.append(cond_vinc)
                params.extend(p)
    if com_contrato_pncp:
        if not tem_pncp:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            categorias = _lista_valores(pncp_categoria)
            if len(categorias) > 1:
                # 2+ marcadas = "E": precisa ter contrato de CADA categoria.
                for c in categorias:
                    where.append("EXISTS (SELECT 1 FROM contratos_pncp cp WHERE cp.cnpj_empresa = e.cnpj AND cp.categoria = ?)")
                    params.append(c)
            else:
                cond_pncp = "EXISTS (SELECT 1 FROM contratos_pncp cp WHERE cp.cnpj_empresa = e.cnpj"
                p = []
                if categorias:
                    cond_pncp += " AND cp.categoria = ?"
                    p.append(categorias[0])
                cond_pncp += ")"
                where.append(cond_pncp)
                params.extend(p)
    if com_marca_registrada:
        if not tem_marcas:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            where.append("EXISTS (SELECT 1 FROM marcas_inpi m WHERE m.cnpj_empresa = e.cnpj)")
    if com_unidade_conservacao:
        # Empresa geolocalizada CAI DENTRO de alguma UC/zona de amortecimento
        # (MMA/CNUC + IEMA-ES) -- point-in-polygon pré-computado no repo de
        # ETL (unidades_conservacao_ingest.py), aqui é só um EXISTS.
        if not tem_uc:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            where.append("EXISTS (SELECT 1 FROM unidades_conservacao_empresas u WHERE u.cnpj_empresa = e.cnpj)")
    if com_ambiental_proximidade:
        # Empresa a até 500m de um ponto de fiscalização ambiental grave,
        # barragem ou outorga hídrica (essas fontes não trazem CNPJ/nome do
        # autuado/outorgado, só localização — é sinal de PROXIMIDADE, não
        # de identidade; ver ambiental_proximidade_ingest.py no repo de ETL).
        if not tem_ambiental_prox:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            tipos_amb = _lista_valores(ambiental_proximidade_tipo)
            if len(tipos_amb) > 1:
                # 2+ marcados = "E": precisa ter ponto de CADA tipo por perto.
                for t in tipos_amb:
                    where.append("EXISTS (SELECT 1 FROM ambiental_proximidade a WHERE a.cnpj_empresa = e.cnpj AND a.tipo = ?)")
                    params.append(t)
            else:
                cond_amb = "EXISTS (SELECT 1 FROM ambiental_proximidade a WHERE a.cnpj_empresa = e.cnpj"
                p = []
                if tipos_amb:
                    cond_amb += " AND a.tipo = ?"
                    p.append(tipos_amb[0])
                cond_amb += ")"
                where.append(cond_amb)
                params.extend(p)
    if com_risco_geologico:
        # Empresa geolocalizada CAI DENTRO de algum setor de risco geológico/
        # inundação mapeado (Defesa Civil/CPRM/PMRR Serra-Viana) --
        # point-in-polygon pré-computado no repo de ETL
        # (risco_geologico_ingest.py), aqui é só um EXISTS. Cobertura é
        # desigual entre municípios (reflete onde há setor mapeado, não a
        # ausência real de risco).
        if not tem_risco_geologico:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            graus = _lista_valores(risco_geologico_grau)
            if len(graus) > 1:
                # 2+ marcados = "E": exigiria setor de CADA grau marcado —
                # não faz sentido pra um campo de valor único por natureza
                # (o mesmo ponto não costuma estar em 2 graus diferentes ao
                # mesmo tempo), mas segue o mesmo padrão dos demais filtros
                # pra não ter comportamento especial surpreendente.
                for g in graus:
                    where.append("EXISTS (SELECT 1 FROM risco_geologico_empresas r WHERE r.cnpj_empresa = e.cnpj AND r.grau_risco = ?)")
                    params.append(g)
            else:
                cond_risco = "EXISTS (SELECT 1 FROM risco_geologico_empresas r WHERE r.cnpj_empresa = e.cnpj"
                p = []
                if graus:
                    cond_risco += " AND r.grau_risco = ?"
                    p.append(graus[0])
                cond_risco += ")"
                where.append(cond_risco)
                params.extend(p)
    if com_ocorrencia_socio:
        # Due diligence dos sócios (ocorrencias_socios, gerada no repo de ETL).
        # Várias fontes marcadas = "OU" (qualquer uma delas) — cada linha já
        # traz o critério do cruzamento; `ocorrencia_criterio_forte` deixa só
        # os cruzamentos por CNPJ, razão social ou CPF mascarado + nome
        # (descarta os feitos só por nome, sujeitos a homônimo).
        if not tem_dd:
            where.append("0")  # tabela ainda não existe nesta cópia do dataset → sem resultados
        else:
            cond_dd = "EXISTS (SELECT 1 FROM ocorrencias_socios o WHERE o.cnpj_empresa = e.cnpj"
            fontes_dd = _lista_valores(ocorrencia_fonte)
            if fontes_dd:
                cond_dd += f" AND o.fonte IN ({','.join('?' for _ in fontes_dd)})"
                params.extend(fontes_dd)
            if ocorrencia_criterio_forte:
                cond_dd += f" AND o.criterio IN ({','.join('?' for _ in CRITERIOS_FORTES_DD)})"
                params.extend(CRITERIOS_FORTES_DD)
            where.append(cond_dd + ")")
    if com_socio_estrangeiro or socio_estrangeiro_gafi:
        # Sócio residente no exterior (risco_pais_socios, por RAIZ de CNPJ —
        # gerado no ETL a partir do QSA da Receita). `socio_estrangeiro_gafi`
        # deixa só país da lista do GAFI com o país CONFIRMADO (código da RFB
        # ambíguo, ex. 187, fica de fora — não entra na nota também).
        if not _tem_tabela("risco_pais_socios"):
            where.append("0")
        else:
            cond = ("EXISTS (SELECT 1 FROM risco_pais_socios rp WHERE rp.cnpj_basico = substr(e.cnpj, 1, 8)")
            if socio_estrangeiro_gafi:
                cond += " AND rp.gafi IS NOT NULL AND COALESCE(rp.pais_confirmado, 1) != 0"
            where.append(cond + ")")
    relacoes = [r for r in _lista_valores(grupo_relacao) if r in RELACOES_GRUPO]
    if _lista_valores(grupo_relacao) and not relacoes:
        where.append("0")  # só valor desconhecido: nada bate (não ignora em silêncio)
    try:
        min_emp = int(grupo_min_empresas) if grupo_min_empresas else 0
    except (TypeError, ValueError):
        min_emp = 0
    if com_grupo_economico or relacoes or min_emp > 0:
        # Grupo econômico pela base NACIONAL de sócios da Receita (por RAIZ):
        # várias relações marcadas = OU. `grupo_min_empresas` = nº mínimo de
        # OUTRAS empresas distintas ligadas (nas relações marcadas, ou em
        # qualquer uma). Limite de 50 empresas por sócio no ETL — a contagem
        # é do que está gravado.
        if not _tem_tabela("grupo_economico"):
            where.append("0")
        else:
            filtro_rel = (f" AND g.relacao IN ({','.join('?' for _ in relacoes)})" if relacoes else "")
            if min_emp > 1:
                where.append("(SELECT COUNT(DISTINCT g.outra_raiz) FROM grupo_economico g "
                             "WHERE g.cnpj_basico = substr(e.cnpj, 1, 8)" + filtro_rel + ") >= ?")
                params.extend(relacoes)
                params.append(min_emp)
            else:
                where.append("EXISTS (SELECT 1 FROM grupo_economico g WHERE g.cnpj_basico = substr(e.cnpj, 1, 8)"
                             + filtro_rel + ")")
                params.extend(relacoes)
    niveis_integ = _lista_valores(nivel_integridade)
    if niveis_integ:
        # Pré-calculado por src/integridade_lote.py com a MESMA função do modal;
        # só vale se a versão da metodologia bater (ver _integridade_ok).
        if not integ_ok:
            where.append("0")
        else:
            where.append("EXISTS (SELECT 1 FROM integridade_empresas ie WHERE ie.cnpj = e.cnpj "
                         f"AND ie.nivel IN ({','.join('?' for _ in niveis_integ)}))")
            params.extend(niveis_integ)
    if com_devedor_contumaz:
        # Lista oficial da SEFAZ-ES (Lei 12.124/2024), por raiz de CNPJ.
        if not _tem_tabela("devedores_contumazes_es"):
            where.append("0")
        else:
            where.append("substr(e.cnpj, 1, 8) IN (SELECT cnpj_basico FROM devedores_contumazes_es)")
    # Bases do dados.es.gov.br (ETL dados_es_ingest.py), por CNPJ exato.
    for flag, tabela in ((com_par_es, "processos_responsabilizacao_es"),
                         (com_contrato_tcees, "contratos_tcees_es"),
                         (com_contrato_estadual_es, "contratos_estaduais_es")):
        if flag:
            where.append(f"EXISTS (SELECT 1 FROM {tabela} x WHERE x.cnpj_empresa = e.cnpj)"
                         if _tem_tabela(tabela) else "0")
    if com_insolvencia:
        where.append(_INSOLV_NOME)
    if com_rede_social or com_site or com_whatsapp:
        # Site/redes com prova de titularidade (ETL redes_sociais.py), por raiz.
        if not _tem_tabela("redes_sociais"):
            where.append("0")
        else:
            if com_site:
                where.append("EXISTS (SELECT 1 FROM redes_sociais rs "
                             "WHERE rs.cnpj_basico = substr(e.cnpj, 1, 8) AND rs.site IS NOT NULL)")
            if com_rede_social:
                where.append("EXISTS (SELECT 1 FROM redes_sociais rs "
                             f"WHERE rs.cnpj_basico = substr(e.cnpj, 1, 8) AND {_TEM_REDE})")
            if com_whatsapp:
                # WhatsApp publicado pela própria empresa no site confirmado
                # (desde 15/11/2026; antes era palpite pelo telefone, sem dados).
                if not _tem_coluna("redes_sociais", "whatsapp"):
                    where.append("0")
                else:
                    where.append("EXISTS (SELECT 1 FROM redes_sociais rs "
                                 "WHERE rs.cnpj_basico = substr(e.cnpj, 1, 8) AND rs.whatsapp IS NOT NULL)")
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    return where_sql, params


def estatisticas() -> dict:
    """Panorama geral do dataset — totais e distribuições."""
    with _conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM empresas").fetchone()[0]
        por_municipio = {r["municipio"]: r["n"] for r in conn.execute(
            "SELECT municipio, COUNT(*) n FROM empresas GROUP BY municipio ORDER BY n DESC")}
        por_porte = {(r["porte"] or "(n/d)"): r["n"] for r in conn.execute(
            "SELECT porte, COUNT(*) n FROM empresas GROUP BY porte ORDER BY n DESC")}
        por_regime = {(r["regime_tributario"] or "(n/d)"): r["n"] for r in conn.execute(
            "SELECT regime_tributario, COUNT(*) n FROM empresas GROUP BY regime_tributario ORDER BY n DESC")}
        com_telefone = conn.execute(
            f"SELECT COUNT(*) FROM empresas WHERE {_tel_valido('telefone')}").fetchone()[0]
        com_email = conn.execute(
            "SELECT COUNT(*) FROM empresas WHERE email IS NOT NULL AND email != ''").fetchone()[0]
        com_pendencia = conn.execute(
            f"SELECT COUNT(*) FROM empresas e WHERE {_pend()}").fetchone()[0]
        satelites = {}
        for tabela in ("processos_judiciais", "sancoes_administrativas",
                       "infracoes_ambientais", "dividas_ativas", "registros_jucees",
                       "socios", "enriquecimento_places"):
            satelites[tabela] = conn.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
        if _tabela_existe(conn, "vinculos_politicos"):
            satelites["vinculos_politicos"] = conn.execute(
                "SELECT COUNT(*) FROM vinculos_politicos").fetchone()[0]
        if _tabela_existe(conn, "contratos_governamentais"):
            satelites["contratos_governamentais"] = conn.execute(
                "SELECT COUNT(*) FROM contratos_governamentais").fetchone()[0]
        if _tabela_existe(conn, "beneficios_fiscais"):
            satelites["beneficios_fiscais"] = conn.execute(
                "SELECT COUNT(*) FROM beneficios_fiscais").fetchone()[0]
        if _tabela_existe(conn, "contratos_pncp"):
            satelites["contratos_pncp"] = conn.execute(
                "SELECT COUNT(*) FROM contratos_pncp").fetchone()[0]
        if _tabela_existe(conn, "marcas_inpi"):
            satelites["marcas_inpi"] = conn.execute(
                "SELECT COUNT(*) FROM marcas_inpi").fetchone()[0]
        # Empresas DISTINTAS com pelo menos 1 registro em cada tabela satélite —
        # é o número que bate com o resultado real do filtro (ex.: com_processos),
        # diferente de `registros_por_tabela` (que conta linhas, uma empresa pode
        # ter várias).
        empresas_por_flag = {}
        # Processo judicial só conta como pendência quando a empresa é ré
        # (ver _pend()) — sendo autora não é um risco/passivo.
        empresas_por_flag["processos_judiciais"] = conn.execute(
            "SELECT COUNT(DISTINCT cnpj_empresa) FROM processos_judiciais pj "
            "WHERE polo = 'Réu' AND match_confianca != 'socio'" + _nao_descartado("pj")).fetchone()[0]
        for chave, tabela in (
            ("sancoes_administrativas", "sancoes_administrativas"),
            ("infracoes_ambientais", "infracoes_ambientais"),
            ("dividas_ativas", "dividas_ativas"),
        ):
            empresas_por_flag[chave] = conn.execute(
                f"SELECT COUNT(DISTINCT cnpj_empresa) FROM {tabela}").fetchone()[0]
        # Subtipos de sanção administrativa (mesma tabela, coluna `tipo`).
        for chave, tipo in (
            ("trabalho_escravo", "TRABALHO_ESCRAVO"),
            ("cepim", "CEPIM"),
            ("leniencia", "LENIENCIA"),
        ):
            empresas_por_flag[chave] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM sancoes_administrativas WHERE tipo = ?",
                (tipo,)).fetchone()[0]
        if _tabela_existe(conn, "contratos_governamentais"):
            empresas_por_flag["contratos_governamentais"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM contratos_governamentais").fetchone()[0]
        if _tabela_existe(conn, "vinculos_politicos"):
            empresas_por_flag["vinculos_politicos"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM vinculos_politicos").fetchone()[0]
        if _tabela_existe(conn, "contratos_pncp"):
            empresas_por_flag["contratos_pncp"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM contratos_pncp").fetchone()[0]
        if _tabela_existe(conn, "marcas_inpi"):
            empresas_por_flag["marcas_inpi"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM marcas_inpi").fetchone()[0]
        if _tabela_existe(conn, "unidades_conservacao_empresas"):
            empresas_por_flag["unidade_conservacao"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM unidades_conservacao_empresas").fetchone()[0]
        if _tabela_existe(conn, "ambiental_proximidade"):
            empresas_por_flag["ambiental_proximidade"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM ambiental_proximidade").fetchone()[0]
        if _tabela_existe(conn, "risco_geologico_empresas"):
            empresas_por_flag["risco_geologico"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM risco_geologico_empresas").fetchone()[0]
        ocorrencias_por_fonte = {}
        if _tabela_existe(conn, "ocorrencias_socios"):
            empresas_por_flag["ocorrencias_socios"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM ocorrencias_socios").fetchone()[0]
            empresas_por_flag["ocorrencias_socios_forte"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM ocorrencias_socios WHERE criterio IN "
                f"({','.join('?' for _ in CRITERIOS_FORTES_DD)})", CRITERIOS_FORTES_DD).fetchone()[0]
            ocorrencias_por_fonte = dict(conn.execute(
                "SELECT fonte, COUNT(DISTINCT cnpj_empresa) FROM ocorrencias_socios GROUP BY fonte"))
        # Contagens dos filtros novos (empresas = CNPJs da base, como os demais).
        if _tabela_existe(conn, "risco_pais_socios"):
            empresas_por_flag["socio_estrangeiro"] = conn.execute(
                "SELECT COUNT(*) FROM empresas WHERE substr(cnpj, 1, 8) IN "
                "(SELECT cnpj_basico FROM risco_pais_socios)").fetchone()[0]
            empresas_por_flag["socio_estrangeiro_gafi"] = conn.execute(
                "SELECT COUNT(*) FROM empresas WHERE substr(cnpj, 1, 8) IN (SELECT cnpj_basico FROM "
                "risco_pais_socios WHERE gafi IS NOT NULL AND COALESCE(pais_confirmado, 1) != 0)").fetchone()[0]
        for chave, tabela in (("par_es", "processos_responsabilizacao_es"),
                              ("contrato_tcees", "contratos_tcees_es"),
                              ("contrato_estadual_es", "contratos_estaduais_es")):
            if _tabela_existe(conn, tabela):
                empresas_por_flag[chave] = conn.execute(
                    f"SELECT COUNT(DISTINCT cnpj_empresa) FROM {tabela}").fetchone()[0]
        empresas_por_flag["insolvencia"] = conn.execute(
            f"SELECT COUNT(*) FROM empresas e WHERE {_INSOLV_NOME}").fetchone()[0]
        if _tabela_existe(conn, "devedores_contumazes_es"):
            empresas_por_flag["devedor_contumaz_es"] = conn.execute(
                "SELECT COUNT(*) FROM empresas WHERE substr(cnpj, 1, 8) IN "
                "(SELECT cnpj_basico FROM devedores_contumazes_es)").fetchone()[0]
        grupo_por_relacao = {}
        if _tabela_existe(conn, "grupo_economico"):
            empresas_por_flag["grupo_economico"] = conn.execute(
                "SELECT COUNT(*) FROM empresas WHERE substr(cnpj, 1, 8) IN "
                "(SELECT cnpj_basico FROM grupo_economico)").fetchone()[0]
            for rel in RELACOES_GRUPO:
                grupo_por_relacao[rel] = conn.execute(
                    "SELECT COUNT(*) FROM empresas WHERE substr(cnpj, 1, 8) IN "
                    "(SELECT cnpj_basico FROM grupo_economico WHERE relacao = ?)", (rel,)).fetchone()[0]
        processos_por_validacao = {}
        if _tabela_existe(conn, "processos_djen_resumo"):
            # Mesma base do filtro padrão de processos (empresa ré, não descartado).
            processos_por_validacao = dict(conn.execute(
                "SELECT rv.validacao, COUNT(DISTINCT pj.cnpj_empresa) FROM processos_judiciais pj "
                "JOIN processos_djen_resumo rv ON rv.cnpj_empresa = pj.cnpj_empresa "
                "AND rv.numero_processo = pj.numero_processo "
                "WHERE pj.polo = 'Réu' AND pj.match_confianca != 'socio'" + _nao_descartado("pj")
                + f" AND rv.validacao IN ({','.join('?' for _ in VALIDACOES_PROCESSO)}) GROUP BY rv.validacao",
                VALIDACOES_PROCESSO))
        integridade = {"disponivel": False, "versao_metodologia": avaliacao_integridade.VERSAO}
        if _integridade_ok(conn):
            meta = conn.execute("SELECT gerado_em, qtd_empresas, qtd_avaliadas, amostra_conferida "
                                "FROM integridade_meta").fetchone()
            integridade.update(
                disponivel=True, gerado_em=meta[0], qtd_empresas=meta[1],
                qtd_com_algum_registro=meta[2], amostra_conferida=meta[3],
                por_nivel=dict(conn.execute(
                    "SELECT nivel, COUNT(*) FROM integridade_empresas GROUP BY nivel")))
        if _tabela_existe(conn, "beneficios_fiscais"):
            # Total consolidado (qualquer tipo) — usado pro checkbox único
            # "Com benefício fiscal" do dashboard (substituiu os 4 checkboxes
            # separados por subtipo, que ainda ficam disponíveis abaixo).
            empresas_por_flag["beneficio_fiscal"] = conn.execute(
                "SELECT COUNT(DISTINCT cnpj_empresa) FROM beneficios_fiscais").fetchone()[0]
            # Subtipos de benefício fiscal (mesma tabela, coluna `tipo`).
            for chave, tipo in (
                ("renuncia_fiscal", "RENUNCIA"),
                ("imune_isento", "IMUNE_ISENTO"),
                ("habilitado_beneficio", "HABILITADO"),
                ("incentivo_estadual", "COMPETE_ES"),
                ("incentivo_invest_es", "INVEST_ES"),
            ):
                empresas_por_flag[chave] = conn.execute(
                    "SELECT COUNT(DISTINCT cnpj_empresa) FROM beneficios_fiscais WHERE tipo = ?",
                    (tipo,)).fetchone()[0]
    return {
        "total_empresas": total,
        "por_municipio": por_municipio,
        "por_porte": por_porte,
        "por_regime_tributario": por_regime,
        "empresas_com_telefone": com_telefone,
        "empresas_com_email": com_email,
        "empresas_com_pendencia": com_pendencia,
        "registros_por_tabela": satelites,
        "empresas_por_flag": empresas_por_flag,
        "ocorrencias_socios_por_fonte": ocorrencias_por_fonte,
        "grupo_economico_por_relacao": grupo_por_relacao,
        "processos_por_validacao": processos_por_validacao,
        "integridade": integridade,
    }


def classes_processos(limite: int = 100) -> list:
    """Classes de processo judicial mais frequentes (com contagem de
    registros), pra popular o filtro de classe no submenu de "Em processo
    judicial" do dashboard — 418 classes distintas na base toda, mostra só
    as mais frequentes (limite) pra não virar uma lista gigante."""
    with _conn() as conn:
        if not _tabela_existe(conn, "processos_judiciais"):
            return []
        rows = conn.execute(
            "SELECT classe, COUNT(*) n FROM processos_judiciais pj "
            "WHERE classe IS NOT NULL AND classe != '' AND match_confianca != 'socio'" + _nao_descartado("pj")
            + " GROUP BY classe ORDER BY n DESC LIMIT ?", (limite,)
        ).fetchall()
    return [{"classe": r["classe"], "total": r["n"]} for r in rows]


def orgaos_sancionadores(limite: int = 100) -> list:
    """Órgãos sancionadores mais frequentes (com contagem), pra popular o
    filtro de órgão no submenu de "Com sanções administrativas" —
    169 órgãos distintos na base toda."""
    with _conn() as conn:
        if not _tabela_existe(conn, "sancoes_administrativas"):
            return []
        rows = conn.execute(
            "SELECT orgao_sancionador, COUNT(*) n FROM sancoes_administrativas "
            "WHERE orgao_sancionador IS NOT NULL AND orgao_sancionador != '' "
            "GROUP BY orgao_sancionador ORDER BY n DESC LIMIT ?", (limite,)
        ).fetchall()
    return [{"orgao": r["orgao_sancionador"], "total": r["n"]} for r in rows]


def segmentos() -> list:
    """Lista de segmentos (divisão CNAE) com a contagem de empresas em cada,
    para popular o filtro de segmento do dashboard."""
    with _conn() as conn:
        contagem = {r["div"]: r["n"] for r in conn.execute(
            "SELECT substr(cnae_principal,1,2) div, COUNT(*) n FROM empresas "
            "WHERE cnae_principal IS NOT NULL GROUP BY div")}
    itens = [{"prefixo": p, "nome": nome, "total": contagem.get(p, 0)}
             for p, nome in config.SEGMENTOS_CNAE.items()]
    return sorted(itens, key=lambda x: x["total"], reverse=True)


def buscar_empresas(municipio=None, cnae=None, cnae_prefix=None, porte=None,
                    regime_tributario=None, texto=None, tem_pendencia=None,
                    com_telefone=None, com_email=None, com_whatsapp=None,
                    com_rede_social=None, com_site=None, capital_min=None, capital_max=None,
                    com_processos=None, com_sancoes=None, com_ambiental=None,
                    com_divida=None, com_trabalho_escravo=None, com_cepim=None,
                    com_leniencia=None, com_contratos_governamentais=None,
                    com_renuncia_fiscal=None, com_imune_isento=None,
                    com_habilitado_beneficio=None, com_vinculo_politico=None,
                    com_contrato_pncp=None, com_marca_registrada=None,
                    com_incentivo_estadual=None, com_devedor_contumaz=None, com_insolvencia=None, com_par_es=None, com_contrato_tcees=None, com_contrato_estadual_es=None, processo_polo=None, processo_classe=None,
                    sancao_tipo=None, sancao_orgao=None,
                    com_beneficio_fiscal=None, beneficio_tipo=None,
                    vinculo_fonte=None, pncp_categoria=None,
                    com_unidade_conservacao=None,
                    com_ambiental_proximidade=None, ambiental_proximidade_tipo=None,
                    com_risco_geologico=None, risco_geologico_grau=None,
                    com_ocorrencia_socio=None, ocorrencia_fonte=None, ocorrencia_criterio_forte=None, nivel_integridade=None,
                    com_socio_estrangeiro=None, socio_estrangeiro_gafi=None,
                    com_grupo_economico=None, grupo_relacao=None, grupo_min_empresas=None,
                    processo_validacao=None,
                    socio=None, cnpj=None, ordenar_por="razao_social",
                    limite=50, offset=0) -> dict:
    """Busca empresas com filtros combináveis. Retorna {'total','itens',...}."""
    ordem = ordenar_por if ordenar_por in _ORDENAR_POR else "razao_social"
    limite = max(1, min(int(limite), 500))
    offset = max(0, int(offset))
    with _conn() as conn:
        tem_contato = _tabela_existe(conn, "enriquecimento_contato")
        tem_fts = _tabela_existe(conn, "empresas_fts")
        tem_contratos = _tabela_existe(conn, "contratos_governamentais")
        tem_beneficios = _tabela_existe(conn, "beneficios_fiscais")
        tem_vinculos = _tabela_existe(conn, "vinculos_politicos")
        tem_pncp = _tabela_existe(conn, "contratos_pncp")
        tem_marcas = _tabela_existe(conn, "marcas_inpi")
        tem_uc = _tabela_existe(conn, "unidades_conservacao_empresas")
        tem_ambiental_prox = _tabela_existe(conn, "ambiental_proximidade")
        tem_risco_geologico = _tabela_existe(conn, "risco_geologico_empresas")
        tem_dd = _tabela_existe(conn, "ocorrencias_socios")
        integ_ok = _integridade_ok(conn)
        where_sql, params = _filtros_sql(
            tem_contato=tem_contato, tem_fts=tem_fts, tem_contratos=tem_contratos,
            tem_beneficios=tem_beneficios, tem_vinculos=tem_vinculos,
            tem_pncp=tem_pncp, tem_marcas=tem_marcas, tem_uc=tem_uc,
            tem_ambiental_prox=tem_ambiental_prox, tem_risco_geologico=tem_risco_geologico, tem_dd=tem_dd, integ_ok=integ_ok,
            municipio=municipio, cnae=cnae,
            cnae_prefix=cnae_prefix, porte=porte, regime_tributario=regime_tributario,
            texto=texto, tem_pendencia=tem_pendencia, com_telefone=com_telefone,
            com_email=com_email, com_whatsapp=com_whatsapp,
            com_rede_social=com_rede_social, com_site=com_site, capital_min=capital_min, capital_max=capital_max,
            com_processos=com_processos, com_sancoes=com_sancoes,
            com_ambiental=com_ambiental, com_divida=com_divida,
            com_trabalho_escravo=com_trabalho_escravo, com_cepim=com_cepim,
            com_leniencia=com_leniencia, com_contratos_governamentais=com_contratos_governamentais,
            com_renuncia_fiscal=com_renuncia_fiscal, com_imune_isento=com_imune_isento,
            com_habilitado_beneficio=com_habilitado_beneficio,
            com_vinculo_politico=com_vinculo_politico,
            com_contrato_pncp=com_contrato_pncp, com_marca_registrada=com_marca_registrada,
            com_incentivo_estadual=com_incentivo_estadual, com_devedor_contumaz=com_devedor_contumaz,
            com_insolvencia=com_insolvencia, com_par_es=com_par_es, com_contrato_tcees=com_contrato_tcees,
            com_contrato_estadual_es=com_contrato_estadual_es,
            processo_polo=processo_polo, processo_classe=processo_classe,
            sancao_tipo=sancao_tipo, sancao_orgao=sancao_orgao,
            com_beneficio_fiscal=com_beneficio_fiscal, beneficio_tipo=beneficio_tipo,
            vinculo_fonte=vinculo_fonte, pncp_categoria=pncp_categoria,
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
            socio=socio, cnpj=cnpj)
        total = conn.execute(f"SELECT COUNT(*) FROM empresas e{where_sql}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT e.cnpj, e.razao_social, e.nome_fantasia, e.cnae_principal, e.porte, "
            f"e.capital_social, e.municipio, e.bairro, e.telefone, e.email, e.regime_tributario, "
            f"{_pend()} AS tem_pendencia "
            f"FROM empresas e{where_sql} ORDER BY e.{ordem} LIMIT ? OFFSET ?",
            params + [limite, offset]).fetchall()
    itens = []
    for r in rows:
        d = dict(r)
        d["cnae_desc"] = cnae_desc(d.get("cnae_principal"))
        itens.append(d)
    return {"total": total, "limite": limite, "offset": offset, "itens": itens}


# Cache em memória de /mapa, por combinação de filtros+limite — invalidado
# sozinho quando o arquivo do banco muda (refresh_dataset.py troca o arquivo
# a cada 2h via os.replace atômico; comparamos a mtime, não um TTL chutado).
# Existe porque a carga inicial do dashboard sempre pede TODOS os pontos sem
# filtro (~350 mil linhas) — sem cache, cada usuário paga de novo os ~11s/
# 43MB dessa mesma consulta idêntica. Tamanho limitado (LRU simples) pra não
# crescer sem limite com combinações de filtro raras/one-off.
_MAPA_CACHE = {}
_MAPA_CACHE_MAX = 30


def _mapa_cache_key(limite, filtros):
    return json.dumps({"limite": limite, **filtros}, sort_keys=True, default=str)


def pontos_mapa(limite=20000, **filtros):
    """Empresas geocodificadas (lat/long) que batem nos filtros — para o mapa
    do dashboard. Retorna {'total', 'limite', 'pontos':[{cnpj,nome,lat,lng,
    tem_pendencia}]}. `total` é quantas batem (pode passar do limite; o mapa
    mostra até `limite`). Só traz os campos que o mapa realmente desenha —
    payload menor, resposta mais rápida no filtro."""
    filtros.pop("ordenar_por", None)
    try:
        db_mtime = config.DB_PATH.stat().st_mtime
    except OSError:
        db_mtime = None
    chave = _mapa_cache_key(limite, filtros)
    cacheado = _MAPA_CACHE.get(chave)
    if cacheado and cacheado[0] == db_mtime:
        return cacheado[1]
    resultado = _pontos_mapa_sem_cache(limite, filtros)
    if len(_MAPA_CACHE) >= _MAPA_CACHE_MAX:
        _MAPA_CACHE.pop(next(iter(_MAPA_CACHE)))  # descarta a entrada mais antiga
    _MAPA_CACHE[chave] = (db_mtime, resultado)
    return resultado


def _pontos_mapa_sem_cache(limite, filtros):
    limite = max(1, min(int(limite), 400000))
    with _conn() as conn:
        tem_contato = _tabela_existe(conn, "enriquecimento_contato")
        tem_fts = _tabela_existe(conn, "empresas_fts")
        tem_contratos = _tabela_existe(conn, "contratos_governamentais")
        tem_beneficios = _tabela_existe(conn, "beneficios_fiscais")
        tem_vinculos = _tabela_existe(conn, "vinculos_politicos")
        tem_pncp = _tabela_existe(conn, "contratos_pncp")
        tem_marcas = _tabela_existe(conn, "marcas_inpi")
        tem_uc = _tabela_existe(conn, "unidades_conservacao_empresas")
        tem_ambiental_prox = _tabela_existe(conn, "ambiental_proximidade")
        tem_risco_geologico = _tabela_existe(conn, "risco_geologico_empresas")
        tem_dd = _tabela_existe(conn, "ocorrencias_socios")
        integ_ok = _integridade_ok(conn)
        where_sql, params = _filtros_sql(tem_contato=tem_contato, tem_fts=tem_fts,
                                          tem_contratos=tem_contratos,
                                          tem_beneficios=tem_beneficios,
                                          tem_vinculos=tem_vinculos, tem_pncp=tem_pncp,
                                          tem_marcas=tem_marcas, tem_uc=tem_uc,
                                          tem_ambiental_prox=tem_ambiental_prox, tem_risco_geologico=tem_risco_geologico, tem_dd=tem_dd, integ_ok=integ_ok, **filtros)
        cond = "ep.latitude IS NOT NULL"
        if where_sql:
            cond += " AND " + where_sql[len(" WHERE "):]
        base = ("FROM empresas e JOIN enriquecimento_places ep "
                "ON ep.cnpj_empresa = e.cnpj WHERE " + cond)
        total = conn.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT e.cnpj, "
            f"COALESCE(NULLIF(e.razao_social,''), NULLIF(e.nome_fantasia,''), e.cnpj) AS nome, "
            f"ep.latitude AS lat, ep.longitude AS lng, {_pend()} AS tem_pendencia "
            f"{base} LIMIT ?", params + [limite]).fetchall()
    return {"total": total, "limite": limite, "pontos": [dict(r) for r in rows]}


# Código IBGE dos 7 municípios — pra casar com reference/municipios_grande_vitoria.geojson
# (fronteiras de https://github.com/tbrugz/geodata-br, derivado da malha do IBGE;
# a API oficial de malhas do IBGE estava fora do ar quando isso foi feito).
_MUNICIPIOS_IBGE = {
    "VITORIA": "3205309", "VILA VELHA": "3205200", "SERRA": "3205002",
    "CARIACICA": "3201308", "VIANA": "3205101", "GUARAPARI": "3202405",
    "FUNDAO": "3202207",
}


def risco_por_municipio(**filtros) -> list:
    """Total de empresas e % com pendência jurídico-fiscal por município,
    respeitando os mesmos filtros do dashboard — usado pro choropleth do
    mapa (substituiu o heatmap por ponto, que saturava com 344 mil pontos
    e virava só uma mancha sólida, sem diferenciar nada)."""
    filtros.pop("ordenar_por", None)
    with _conn() as conn:
        tem_contato = _tabela_existe(conn, "enriquecimento_contato")
        tem_fts = _tabela_existe(conn, "empresas_fts")
        tem_contratos = _tabela_existe(conn, "contratos_governamentais")
        tem_beneficios = _tabela_existe(conn, "beneficios_fiscais")
        tem_vinculos = _tabela_existe(conn, "vinculos_politicos")
        tem_pncp = _tabela_existe(conn, "contratos_pncp")
        tem_marcas = _tabela_existe(conn, "marcas_inpi")
        tem_uc = _tabela_existe(conn, "unidades_conservacao_empresas")
        tem_ambiental_prox = _tabela_existe(conn, "ambiental_proximidade")
        tem_risco_geologico = _tabela_existe(conn, "risco_geologico_empresas")
        tem_dd = _tabela_existe(conn, "ocorrencias_socios")
        integ_ok = _integridade_ok(conn)
        where_sql, params = _filtros_sql(tem_contato=tem_contato, tem_fts=tem_fts,
                                          tem_contratos=tem_contratos,
                                          tem_beneficios=tem_beneficios,
                                          tem_vinculos=tem_vinculos, tem_pncp=tem_pncp,
                                          tem_marcas=tem_marcas, tem_uc=tem_uc,
                                          tem_ambiental_prox=tem_ambiental_prox, tem_risco_geologico=tem_risco_geologico, tem_dd=tem_dd, integ_ok=integ_ok, **filtros)
        cond = where_sql[len(" WHERE "):] if where_sql else "1=1"
        rows = conn.execute(
            f"SELECT e.municipio AS municipio, COUNT(*) AS total, "
            f"SUM(CASE WHEN {_pend()} THEN 1 ELSE 0 END) AS com_pendencia "
            f"FROM empresas e WHERE {cond} GROUP BY e.municipio", params
        ).fetchall()
    saida = []
    for r in rows:
        total = r["total"]
        pend = r["com_pendencia"] or 0
        saida.append({
            "municipio": r["municipio"],
            "ibge_id": _MUNICIPIOS_IBGE.get(r["municipio"]),
            "total": total,
            "com_pendencia": pend,
            "pct_pendencia": round(100 * pend / total, 2) if total else 0,
        })
    return saida


def buscar_por_raio(lat: float, lon: float, raio_km: float = 5, limite=50, offset=0, **filtros) -> dict:
    """Empresas geocodificadas dentro de um raio (km) de um ponto (lat, lon),
    ordenadas da mais próxima pra mais longe. Combina com os mesmos filtros
    de buscar_empresas (município, cnae, pendência, etc.) — passe como
    kwargs. Retorna {'total','centro','raio_km','limite','offset','itens':
    [... com distancia_km]}.

    Pra buscar perto de um ENDEREÇO (não coordenada), geocodifique primeiro
    (ver src/geocode.py) e use o lat/lon retornado aqui.
    """
    filtros.pop("ordenar_por", None)
    limite = max(1, min(int(limite), 500))
    offset = max(0, int(offset))
    raio_km = max(0.05, float(raio_km))
    lat, lon = float(lat), float(lon)
    # bounding box grosseiro (barato, comparação simples) antes do cálculo
    # exato de Haversine (roda em Python por linha) — evita rodar a função
    # pra tabela inteira quando o raio é pequeno frente ao total de empresas
    # geocodificadas.
    lat_delta = raio_km / 111.0
    lon_delta = raio_km / (111.0 * max(0.1, math.cos(math.radians(lat))))
    with _conn() as conn:
        tem_contato = _tabela_existe(conn, "enriquecimento_contato")
        tem_fts = _tabela_existe(conn, "empresas_fts")
        tem_contratos = _tabela_existe(conn, "contratos_governamentais")
        tem_beneficios = _tabela_existe(conn, "beneficios_fiscais")
        tem_vinculos = _tabela_existe(conn, "vinculos_politicos")
        tem_pncp = _tabela_existe(conn, "contratos_pncp")
        tem_marcas = _tabela_existe(conn, "marcas_inpi")
        tem_uc = _tabela_existe(conn, "unidades_conservacao_empresas")
        tem_ambiental_prox = _tabela_existe(conn, "ambiental_proximidade")
        tem_risco_geologico = _tabela_existe(conn, "risco_geologico_empresas")
        tem_dd = _tabela_existe(conn, "ocorrencias_socios")
        integ_ok = _integridade_ok(conn)
        where_sql, params = _filtros_sql(tem_contato=tem_contato, tem_fts=tem_fts,
                                          tem_contratos=tem_contratos,
                                          tem_beneficios=tem_beneficios,
                                          tem_vinculos=tem_vinculos, tem_pncp=tem_pncp,
                                          tem_marcas=tem_marcas, tem_uc=tem_uc,
                                          tem_ambiental_prox=tem_ambiental_prox, tem_risco_geologico=tem_risco_geologico, tem_dd=tem_dd, integ_ok=integ_ok, **filtros)
        cond = ("ep.latitude BETWEEN ? AND ? AND ep.longitude BETWEEN ? AND ? "
                "AND distancia_km(?, ?, ep.latitude, ep.longitude) <= ?")
        cond_params = [lat - lat_delta, lat + lat_delta, lon - lon_delta, lon + lon_delta,
                       lat, lon, raio_km]
        if where_sql:
            cond += " AND " + where_sql[len(" WHERE "):]
        base = ("FROM empresas e JOIN enriquecimento_places ep "
                "ON ep.cnpj_empresa = e.cnpj WHERE " + cond)
        total = conn.execute(f"SELECT COUNT(*) {base}", cond_params + params).fetchone()[0]
        rows = conn.execute(
            f"SELECT e.cnpj, e.razao_social, e.nome_fantasia, e.cnae_principal, e.porte, "
            f"e.municipio, e.bairro, e.telefone, e.email, ep.latitude AS lat, ep.longitude AS lng, "
            f"distancia_km(?, ?, ep.latitude, ep.longitude) AS distancia_km, "
            f"{_pend()} AS tem_pendencia "
            f"{base} ORDER BY distancia_km LIMIT ? OFFSET ?",
            [lat, lon] + cond_params + params + [limite, offset]).fetchall()
    itens = []
    for r in rows:
        d = dict(r)
        d["cnae_desc"] = cnae_desc(d.get("cnae_principal"))
        d["distancia_km"] = round(d["distancia_km"], 2)
        itens.append(d)
    return {"total": total, "limite": limite, "offset": offset,
            "centro": {"lat": lat, "lon": lon}, "raio_km": raio_km, "itens": itens}


def classificar_empresas(objetivo="generico", pref_telefone=None, pref_email=None,
                         pref_whatsapp=None, pref_rede=None, portes=None,
                         presenca="indiferente", fiscal="indiferente",
                         municipio=None, cnae_prefix=None, texto=None,
                         capital_min=None, capital_max=None, limite=50) -> dict:
    """Classifica/pontua empresas conforme um 'questionário' de prospecção.
    Cada critério ativo soma pontos; o score é normalizado 0-100 e recebe um
    rótulo (Quente/Morno/Frio). O peso é definido pelas respostas — o objetivo
    comercial ajusta o que conta como bom lead."""
    with _conn() as conn:
        tem_contato = _tabela_existe(conn, "enriquecimento_contato")
        tem_fts = _tabela_existe(conn, "empresas_fts")
        divida = "EXISTS (SELECT 1 FROM dividas_ativas d WHERE d.cnpj_empresa = e.cnpj)"
        tel = _tel_valido()
        eml = "(e.email IS NOT NULL AND e.email != '')"
        # Presença digital = site confirmado (tabela redes_sociais, por raiz).
        # "Sem site" quer dizer sem site CONFIRMADO: a coleta ainda não cobre
        # todas as empresas. WhatsApp = publicado pela empresa no próprio site.
        if _tabela_existe(conn, "redes_sociais"):
            site = ("EXISTS (SELECT 1 FROM redes_sociais rs WHERE rs.cnpj_basico = substr(e.cnpj, 1, 8) "
                    "AND rs.site IS NOT NULL)")
        else:
            site = "0"
        wpp = ("EXISTS (SELECT 1 FROM redes_sociais rs WHERE rs.cnpj_basico = substr(e.cnpj, 1, 8) "
               "AND rs.whatsapp IS NOT NULL)") if _tem_coluna("redes_sociais", "whatsapp") else "0"

        termos, score_params = [], []          # (expr, peso)
        if pref_telefone: termos.append((tel, 15))
        if pref_email: termos.append((eml, 15))
        if pref_whatsapp: termos.append((wpp, 15))
        if pref_rede: termos.append((site, 15))
        if portes:
            ph = ",".join("?" * len(portes))
            termos.append((f"e.porte IN ({ph})", 20)); score_params.extend(portes)
        if presenca == "com": termos.append((site, 20))
        elif presenca == "sem": termos.append((f"NOT {site}", 20))
        if fiscal == "limpas": termos.append((f"NOT {_pend()}", 25))
        elif fiscal == "com_pendencia": termos.append((divida, 25))
        # Presets por objetivo comercial:
        if objetivo == "regularizacao": termos.append((divida, 30))
        elif objetivo == "marketing":
            termos.append((f"NOT {site}", 25)); termos.append((tel, 10))
        elif objetivo == "credito": termos.append((f"NOT {_pend()}", 25))
        elif objetivo == "software":
            termos.append((site, 15)); termos.append(("e.capital_social >= 100000", 10))

        max_pts = sum(p for _, p in termos)
        score_sql = ("(" + " + ".join(f"CASE WHEN {e} THEN {p} ELSE 0 END" for e, p in termos) + ")") if termos else "0"

        where_sql, where_params = _filtros_sql(
            tem_contato=tem_contato, tem_fts=tem_fts, municipio=municipio, cnae_prefix=cnae_prefix,
            texto=texto, capital_min=capital_min, capital_max=capital_max)
        limite = max(1, min(int(limite), 500))
        rows = conn.execute(
            f"SELECT e.cnpj, e.razao_social, e.nome_fantasia, e.municipio, e.porte, "
            f"e.cnae_principal, e.capital_social, {_pend()} AS tem_pendencia, "
            f"{score_sql} AS score FROM empresas e{where_sql} "
            f"ORDER BY score DESC, e.razao_social LIMIT ?",
            score_params + where_params + [limite]).fetchall()

    def rotular(pct):
        if pct >= 70: return "🔥 Quente (A)"
        if pct >= 40: return "🙂 Morno (B)"
        return "❄️ Frio (C)"

    itens = []
    for r in rows:
        d = dict(r)
        d["cnae_desc"] = cnae_desc(d.get("cnae_principal"))
        d["score_pct"] = round(d["score"] / max_pts * 100) if max_pts else 0
        d["classificacao"] = rotular(d["score_pct"])
        itens.append(d)
    return {"total": len(itens), "pontos_maximos": max_pts,
            "criterios_ativos": len(termos), "itens": itens}


# Catálogo de colunas exportáveis (Excel/PDF) — chave: (rótulo, expressão SQL
# ou None se calculada em Python depois da query, largura relativa no PDF).
# A largura é só um peso relativo (não é mm/pt): colunas de texto longo
# (razão social, e-mail) pesam mais que colunas curtas (UF, pendência).
_COLUNAS_EXPORT_CATALOGO = {
    "cnpj": ("CNPJ", "e.cnpj", 2.0),
    "razao_social": ("Razão social", "e.razao_social", 5.0),
    "nome_fantasia": ("Nome fantasia", "e.nome_fantasia", 4.0),
    "municipio": ("Município", "e.municipio", 2.0),
    "bairro": ("Bairro", "e.bairro", 2.5),
    "logradouro": ("Logradouro", "e.logradouro", 4.0),
    "numero": ("Número", "e.numero", 1.0),
    "cep": ("CEP", "e.cep", 1.3),
    "uf": ("UF", "e.uf", 0.6),
    "cnae_principal": ("CNAE", "e.cnae_principal", 1.2),
    "cnae_desc": ("Atividade (CNAE)", None, 4.0),
    "porte": ("Porte", "e.porte", 1.0),
    "capital_social": ("Capital social", "e.capital_social", 1.8),
    "regime_tributario": ("Regime", "e.regime_tributario", 1.6),
    "situacao_cadastral": ("Situação cadastral", "e.situacao_cadastral", 1.5),
    "data_situacao": ("Data da situação", "e.data_situacao", 1.3),
    "telefone": ("Telefone", "e.telefone", 1.8),
    "email": ("E-mail", "e.email", 3.5),
    "whatsapp": ("WhatsApp", "ec.whatsapp", 2.8),
    "site": ("Site", "ec.site", 3.0),
    "instagram": ("Instagram", "ec.instagram", 2.5),
    "facebook": ("Facebook", "ec.facebook", 2.5),
    "linkedin": ("LinkedIn", "ec.linkedin", 2.5),
    "latitude": ("Latitude", "ep.latitude", 1.3),
    "longitude": ("Longitude", "ep.longitude", 1.3),
    "nire": ("NIRE", "j.nire", 1.5),
    "natureza_juridica": ("Natureza jurídica", "j.natureza_juridica", 3.0),
    "data_constituicao": ("Constituição (JUCEES)", "j.data_constituicao", 1.5),
    "tem_pendencia": ("Pendência", None, 0.8),
}
_COLS_CONTATO = {"whatsapp", "site", "instagram", "facebook", "linkedin"}
_COLS_GEO = {"latitude", "longitude"}
_COLS_JUCEES = {"nire", "natureza_juridica", "data_constituicao"}

# Seleção padrão — mesmas colunas exportadas antes de existir seleção.
COLUNAS_EXPORT_PADRAO = [
    "cnpj", "razao_social", "nome_fantasia", "municipio", "bairro",
    "cnae_principal", "cnae_desc", "porte", "capital_social", "regime_tributario",
    "telefone", "email", "whatsapp", "site", "instagram", "facebook", "linkedin",
    "tem_pendencia",
]


def colunas_export_disponiveis() -> dict:
    """{chave: rótulo} de todas as colunas que dá pra exportar — pro
    dashboard montar a lista de checkboxes antes de gerar Excel/PDF."""
    return {k: v[0] for k, v in _COLUNAS_EXPORT_CATALOGO.items()}


def colunas_export_valida(colunas) -> list:
    """Filtra `colunas` pras chaves conhecidas do catálogo — usa
    COLUNAS_EXPORT_PADRAO se vier vazio/tudo inválido."""
    return [c for c in (colunas or []) if c in _COLUNAS_EXPORT_CATALOGO] or list(COLUNAS_EXPORT_PADRAO)


def colunas_export_rotulo_peso(colunas) -> list:
    """[(rótulo, peso_pdf)] na mesma ordem de `colunas` — usada pro cálculo
    de largura das colunas no PDF de exportação."""
    return [(_COLUNAS_EXPORT_CATALOGO[c][0], _COLUNAS_EXPORT_CATALOGO[c][2]) for c in colunas]


def exportar_empresas(max_linhas=20000, colunas=None, **filtros) -> list:
    """Retorna as empresas que batem com os filtros (até max_linhas), só com
    as colunas pedidas em `colunas` (chaves de _COLUNAS_EXPORT_CATALOGO) —
    usa COLUNAS_EXPORT_PADRAO se `colunas` vier vazio/inválido."""
    filtros.pop("limite", None); filtros.pop("offset", None)
    ordem = filtros.pop("ordenar_por", "razao_social")
    ordem = ordem if ordem in _ORDENAR_POR else "razao_social"
    colunas = colunas_export_valida(colunas)

    with _conn() as conn:
        tem_contato = _tabela_existe(conn, "enriquecimento_contato")
        tem_fts = _tabela_existe(conn, "empresas_fts")
        tem_contratos = _tabela_existe(conn, "contratos_governamentais")
        tem_beneficios = _tabela_existe(conn, "beneficios_fiscais")
        tem_vinculos = _tabela_existe(conn, "vinculos_politicos")
        tem_pncp = _tabela_existe(conn, "contratos_pncp")
        tem_marcas = _tabela_existe(conn, "marcas_inpi")
        tem_uc = _tabela_existe(conn, "unidades_conservacao_empresas")
        tem_ambiental_prox = _tabela_existe(conn, "ambiental_proximidade")
        tem_risco_geologico = _tabela_existe(conn, "risco_geologico_empresas")
        tem_dd = _tabela_existe(conn, "ocorrencias_socios")
        integ_ok = _integridade_ok(conn)
        where_sql, params = _filtros_sql(tem_contato=tem_contato, tem_fts=tem_fts,
                                          tem_contratos=tem_contratos,
                                          tem_beneficios=tem_beneficios,
                                          tem_vinculos=tem_vinculos, tem_pncp=tem_pncp,
                                          tem_marcas=tem_marcas, tem_uc=tem_uc,
                                          tem_ambiental_prox=tem_ambiental_prox, tem_risco_geologico=tem_risco_geologico, tem_dd=tem_dd, integ_ok=integ_ok, **filtros)

        precisa_contato = bool(_COLS_CONTATO & set(colunas)) and tem_contato
        precisa_geo = bool(_COLS_GEO & set(colunas))
        precisa_jucees = bool(_COLS_JUCEES & set(colunas))
        joins = []
        if precisa_contato:
            joins.append("LEFT JOIN enriquecimento_contato ec ON ec.cnpj_empresa = e.cnpj")
        if precisa_geo:
            joins.append("LEFT JOIN enriquecimento_places ep ON ep.cnpj_empresa = e.cnpj")
        if precisa_jucees:
            joins.append("LEFT JOIN registros_jucees j ON j.cnpj_empresa = e.cnpj")

        selects = ["e.cnpj AS cnpj"]
        # cnae_desc é calculada em Python a partir de cnae_principal — busca
        # cnae_principal só internamente se não foi pedida explicitamente.
        if "cnae_desc" in colunas and "cnae_principal" not in colunas:
            selects.append("e.cnae_principal AS cnae_principal")
        for c in colunas:
            if c in ("cnpj", "cnae_desc"):
                continue
            if c == "tem_pendencia":
                selects.append(f"{_pend()} AS tem_pendencia")
                continue
            if c in _COLS_CONTATO and not precisa_contato:
                selects.append(f"NULL AS {c}")
                continue
            _, expr, _ = _COLUNAS_EXPORT_CATALOGO[c]
            selects.append(f"{expr} AS {c}")

        sql = (f"SELECT {', '.join(selects)} FROM empresas e "
               f"{' '.join(joins)}{where_sql} ORDER BY e.{ordem} LIMIT ?")
        rows = conn.execute(sql, params + [int(max_linhas)]).fetchall()

    saida = []
    for r in rows:
        d = dict(r)
        if "cnae_desc" in colunas:
            d["cnae_desc"] = cnae_desc(d.get("cnae_principal"))
        saida.append({c: d.get(c) for c in colunas})
    return saida


def obter_empresa(cnpj: str, processo_polo: str = None, processo_classe: str = None,
                   sancao_tipo: str = None, sancao_orgao: str = None,
                   beneficio_tipo: str = None, vinculo_fonte: str = None,
                   pncp_categoria: str = None,
                   ambiental_proximidade_tipo: str = None) -> dict:
    """Visão 360º de uma empresa pelo CNPJ (14 dígitos, só números).

    processo_polo/processo_classe, sancao_tipo/sancao_orgao, beneficio_tipo,
    vinculo_fonte e pncp_categoria filtram só as LISTAS exibidas (mesmo
    critério dos submenus de busca correspondentes) — o resumo (contagens e
    valores totais em R$, tem_pendencia_juridica_ou_fiscal etc.) sempre
    reflete o total real da empresa, sem esses filtros, pra não mascarar uma
    pendência/valor de verdade só porque o modal foi aberto com um filtro
    mais específico."""
    cnpj = "".join(c for c in str(cnpj) if c.isdigit())
    with _conn() as conn:
        empresa = conn.execute("SELECT * FROM empresas WHERE cnpj = ?", (cnpj,)).fetchone()
        if empresa is None:
            return None
        socios = []
        for r in conn.execute(
                "SELECT nome_socio, cpf_parcial, qualificacao, data_entrada, faixa_etaria "
                "FROM socios WHERE cnpj_empresa = ?", (cnpj,)):
            s = dict(r)
            s["qualificacao_desc"] = qualif_desc(s.get("qualificacao"))
            s["faixa_etaria_desc"] = faixa_desc(s.get("faixa_etaria"))
            # Rede de participações: outras empresas da base onde a MESMA
            # pessoa também é sócia. Exige CPF mascarado + NOME idênticos —
            # o CPF vem mascarado (só 6 dígitos do meio) e sozinho colide
            # entre pessoas diferentes; nome + CPF mascarado é discriminante.
            cpf = (s.get("cpf_parcial") or "").strip()
            nome = (s.get("nome_socio") or "").strip()
            outras = []
            if cpf and nome:
                outras = [dict(x) for x in conn.execute(
                    "SELECT DISTINCT s2.cnpj_empresa AS cnpj, e.razao_social "
                    "FROM socios s2 JOIN empresas e ON e.cnpj = s2.cnpj_empresa "
                    "WHERE s2.cpf_parcial = ? AND s2.nome_socio = ? "
                    "AND s2.cnpj_empresa != ? LIMIT 30",
                    (cpf, nome, cnpj))]
            s["outras_empresas"] = outras
            socios.append(s)
        jucees = conn.execute(
            "SELECT * FROM registros_jucees WHERE cnpj_empresa = ?", (cnpj,)).fetchone()
        filtro_proc = ""
        params_filtro_proc = []
        polos = _lista_valores(processo_polo)
        if polos:
            filtro_proc += f" AND polo IN ({','.join('?' for _ in polos)})"
            params_filtro_proc.extend(polos)
        classes = _lista_valores(processo_classe)
        if classes:
            filtro_proc += f" AND classe IN ({','.join('?' for _ in classes)})"
            params_filtro_proc.extend(classes)
        sql_proc_base = ("SELECT numero_processo, tribunal, classe, assunto, polo, status, "
                         "data_ultima_movimentacao, match_confianca, nome_socio_vinculado "
                         "FROM processos_judiciais WHERE cnpj_empresa = ?")
        # Processos da própria empresa (achados pela razão social).
        tem_desc = _tabela_existe(conn, "processos_descartados")
        processos = [dict(r) for r in conn.execute(
            sql_proc_base + " AND match_confianca != 'socio'"
            + (" AND numero_processo NOT IN (SELECT numero_processo FROM processos_descartados "
               "WHERE cnpj_empresa = processos_judiciais.cnpj_empresa)" if tem_desc else "")
            + filtro_proc
            + " ORDER BY data_ultima_movimentacao DESC LIMIT 100",
            [cnpj, *params_filtro_proc])]
        # Processos pessoais de sócios, só tribunais do ES (ver TRIBUNAIS_ES).
        processos_socios = [dict(r) for r in conn.execute(
            sql_proc_base + f" AND match_confianca = 'socio' AND tribunal IN ({_TRIBUNAIS_ES_SQL})"
            + filtro_proc + " ORDER BY data_ultima_movimentacao DESC LIMIT 50",
            [cnpj, *params_filtro_proc])]
        for p in processos + processos_socios:
            p["url_jusbrasil"] = url_jusbrasil(p.get("numero_processo"))
        # Arquivo completo do DJEN + DataJud em lote (coletados na máquina local,
        # ver grande_vitoria_empresas_extracao/src/djen_completo.py): resumo por
        # processo com a VALIDAÇÃO do vínculo empresa↔processo.
        _JSON_RESUMO = ("tipos_documento", "polo_ativo", "polo_passivo", "advogados", "assuntos", "graus")
        if _tabela_existe(conn, "processos_djen_resumo"):
            nums = [p["numero_processo"] for p in processos if p.get("numero_processo")]
            if nums:
                res = {r["numero_processo"]: dict(r) for r in conn.execute(
                    f"SELECT * FROM processos_djen_resumo WHERE cnpj_empresa = ? AND numero_processo IN "
                    f"({','.join('?' for _ in nums)})", [cnpj, *nums])}
                for p in processos:
                    r = res.get(p.get("numero_processo"))
                    if r:
                        for campo in _JSON_RESUMO:
                            if campo in r:
                                r[campo] = json.loads(r[campo] or "null")
                        r.pop("cnpj_empresa", None)
                        p["djen_resumo"] = r
        # Grupo econômico (base NACIONAL de sócios da Receita, gerado no ETL —
        # socios_brasil.gerar_grupo): outras empresas dos mesmos sócios no Brasil,
        # empresas sócias desta e participações desta em outras.
        grupo_economico = []
        if _tabela_existe(conn, "grupo_economico"):
            grupo_economico = [dict(r) for r in conn.execute(
                "SELECT relacao, via_socio, qualificacao, outra_raiz, outra_razao_social, outra_uf, "
                "outra_situacao, na_base_cnpj, qtd_total_via_socio FROM grupo_economico "
                "WHERE cnpj_basico = ? ORDER BY relacao, via_socio, outra_situacao != 'Ativa', outra_razao_social "
                "LIMIT 500", (cnpj[:8],))]
        # Risco-país dos sócios estrangeiros (GAFI + CPI), gerado no ETL (risco_pais.py).
        risco_pais_socios = []
        if _tabela_existe(conn, "risco_pais_socios"):
            risco_pais_socios = [dict(r) for r in conn.execute(
                "SELECT nome_socio, tipo, pais_nome, iso3, gafi, cpi_score, cpi_rank, pais_confirmado, observacao FROM risco_pais_socios "
                "WHERE cnpj_basico = ? ORDER BY gafi IS NULL, cpi_score", (cnpj[:8],))]
        # Bases do dados.es.gov.br: PAR (SECONT), contratos TCEES e do Estado.
        par_es = []
        if _tabela_existe(conn, "processos_responsabilizacao_es"):
            par_es = [dict(r) for r in conn.execute(
                "SELECT numero_processo, portaria, data_portaria, data_relatorio, data_decisao, valor_multa, "
                "publicacao_extraordinaria, pena_licitacao, periodo_pena, data_decisao_recurso, "
                "valor_multa_recurso, pena_licitacao_recurso, periodo_pena_recurso "
                "FROM processos_responsabilizacao_es WHERE cnpj_empresa = ?", (cnpj,))]
        def _contratos(tabela, cols, ordem):
            if not _tabela_existe(conn, tabela):
                return None
            itens = [dict(r) for r in conn.execute(
                # Datas com ano impossível na fonte (1753, 3024, 5024...) vão pro fim.
                f"SELECT {cols} FROM {tabela} WHERE cnpj_empresa = ? ORDER BY "
                f"CASE WHEN {ordem} BETWEEN '1990' AND strftime('%Y', 'now', '+2 years') THEN {ordem} END DESC "
                f"LIMIT 100", (cnpj,))]  # em DESC o SQLite já põe NULL por último
            # TCEES: ata de registro de preços é TETO de preço, não compra, e as
            # ordens de compra derivadas dela já estão na base — a ata entra na
            # lista, mas não na soma (senão conta o mesmo dinheiro duas vezes).
            tcees = tabela == "contratos_tcees_es"
            tot = conn.execute(
                f"SELECT COUNT(*), SUM(CASE WHEN {'tipo_instrumento IS NOT ' + chr(39) + 'Ata de Registro de Preços' + chr(39) if tcees else '1'} "
                f"THEN COALESCE({'valor_atual, valor_total' if tcees else 'valor_final, valor_inicial'}, 0) ELSE 0 END) "
                f"FROM {tabela} WHERE cnpj_empresa = ?", (cnpj,)).fetchone()
            return {"qtd": tot[0], "valor_total": tot[1] or 0, "itens": itens} if tot[0] else None
        contratos_tcees = _contratos(
            "contratos_tcees_es", "unidade_gestora, poder, esfera, numero_instrumento, ano_instrumento, "
            "tipo_instrumento, situacao, modalidade, objeto, data_assinatura, inicio_vigencia, fim_vigencia, "
            "valor_total, valor_atual, url_instrumento", "COALESCE(data_assinatura, ano_instrumento)")
        contratos_estaduais = _contratos(
            "contratos_estaduais_es", "orgao, numero_processo, modalidade, numero_documento, tipo_documento, "
            "objeto, tipo_aquisicao, situacao, data_celebracao, inicio_vigencia, fim_vigencia, valor_inicial, "
            "valor_final", "data_celebracao")
        # Recuperação judicial / falência: marcador da Receita na razão social +
        # processos dessas classes como informação neutra (papel não identificado).
        insolvencia = None
        rs_upper = (empresa["razao_social"] or "").upper()
        na_receita = any(t in rs_upper for t in ("RECUPERACAO JUDICIAL", "RECUPERAÇÃO JUDICIAL", "MASSA FALIDA", "EM FALENCIA"))
        procs_ins = []
        if _tabela_existe(conn, "processos_djen_resumo"):
            vals = ",".join(f"'{v}'" for v in VALIDACOES_PROCESSO)
            procs_ins = [dict(r) for r in conn.execute(
                f"SELECT numero_processo, tribunal, classe, polo_empresa, orgao, ultima_publicacao, validacao "
                f"FROM processos_djen_resumo WHERE cnpj_empresa = ? "
                f"AND validacao IN ({vals}) AND {_INSOLV_CLASSE} ORDER BY ultima_publicacao DESC LIMIT 50",
                (cnpj,))]
        if na_receita or procs_ins:
            insolvencia = {"na_razao_social": na_receita, "processos": procs_ins}
        # Devedor contumaz de ICMS (lista oficial da SEFAZ-ES), por raiz.
        devedor_contumaz_es = None
        if _tabela_existe(conn, "devedores_contumazes_es"):
            r = conn.execute("SELECT grupo_empresarial, lista_atualizada_em, fonte_url FROM "
                             "devedores_contumazes_es WHERE cnpj_basico = ?", (cnpj[:8],)).fetchone()
            devedor_contumaz_es = dict(r) if r else None
        # Site e redes sociais com prova de titularidade (ETL redes_sociais.py,
        # por RAIZ). Dado provável: o modal exibe com aviso.
        redes_sociais = None
        if _tabela_existe(conn, "redes_sociais"):
            wpp_col = ", whatsapp" if _tem_coluna("redes_sociais", "whatsapp") else ""
            r = conn.execute(
                "SELECT site, dominio, prova, titular_rdap, instagram, facebook, linkedin, youtube, "
                f"x, tiktok, atualizado_em{wpp_col} FROM redes_sociais WHERE cnpj_basico = ?", (cnpj[:8],)).fetchone()
            redes_sociais = dict(r) if r else None
        processos_descartados = []
        if tem_desc:
            processos_descartados = [dict(r) for r in conn.execute(
                "SELECT pd.numero_processo, pd.motivo, pd.detalhe, pj.tribunal, pj.classe, pj.polo "
                "FROM processos_descartados pd LEFT JOIN processos_judiciais pj ON pj.cnpj_empresa = "
                "pd.cnpj_empresa AND pj.numero_processo = pd.numero_processo AND pj.match_confianca != 'socio' "
                "WHERE pd.cnpj_empresa = ?", (cnpj,))]
        if processo_polo or processo_classe:
            # Resumo sempre com o total real, sem o filtro de exibição acima.
            processos_resumo = [dict(r) for r in conn.execute(
                "SELECT polo, match_confianca FROM processos_judiciais WHERE cnpj_empresa = ? "
                "AND match_confianca != 'socio' "
                + (" AND numero_processo NOT IN (SELECT numero_processo FROM processos_descartados "
                   "WHERE cnpj_empresa = processos_judiciais.cnpj_empresa) " if tem_desc else "") +
                "ORDER BY data_ultima_movimentacao DESC LIMIT 100", (cnpj,))]
        else:
            processos_resumo = processos
        # match_confianca='socio' -- processo achado pelo NOME DO SÓCIO (ação
        # pessoal dele, ex.: dívida particular, briga de vizinho), não da
        # empresa -- não deve contar como pendência jurídica DA EMPRESA,
        # mesmo com a empresa citada como ré. Só 'nome' (achado pela razão
        # social, via DJEN) é pendência de verdade da empresa.
        processos_re = [p for p in processos_resumo
                        if p.get("polo") == "Réu" and p.get("match_confianca") != "socio"]
        sql_sanc = ("SELECT tipo, motivo, orgao_sancionador, data_inicio, data_fim, valor_multa, "
                    "fundamentacao, numero_processo, ano_processo, numero_deliberacao, ano_deliberacao, "
                    "nome_socio_vinculado "
                    "FROM sancoes_administrativas WHERE cnpj_empresa = ?")
        params_sanc = [cnpj]
        tipos_sanc = _lista_valores(sancao_tipo)
        if tipos_sanc:
            ph = ",".join("?" for _ in tipos_sanc)
            sql_sanc += f" AND tipo IN ({ph})"
            params_sanc.extend(tipos_sanc)
        if sancao_orgao:
            sql_sanc += " AND orgao_sancionador = ?"
            params_sanc.append(sancao_orgao)
        sql_sanc += " ORDER BY data_inicio DESC LIMIT 100"
        sancoes = [dict(r) for r in conn.execute(sql_sanc, params_sanc)]
        if sancao_tipo or sancao_orgao:
            # Resumo sempre com o total real, sem o filtro de exibição acima.
            qtd_sancoes_real = conn.execute(
                "SELECT COUNT(*) FROM sancoes_administrativas WHERE cnpj_empresa = ?", (cnpj,)
            ).fetchone()[0]
        else:
            qtd_sancoes_real = len(sancoes)
        ambiental = [dict(r) for r in conn.execute(
            "SELECT tipo_infracao, status, data_auto, valor_multa, gravidade, tipo_multa, "
            "numero_auto, municipio_infracao, uf_infracao, enquadramento "
            "FROM infracoes_ambientais WHERE cnpj_empresa = ? ORDER BY valor_multa DESC LIMIT 100", (cnpj,))]
        dividas = [dict(r) for r in conn.execute(
            "SELECT valor, situacao, data_inscricao, tipo_tributo, numero_inscricao, "
            "ajuizada, tipo_devedor, unidade_responsavel FROM dividas_ativas "
            "WHERE cnpj_empresa = ? ORDER BY valor DESC LIMIT 100", (cnpj,))]
        vinculos_politicos = []
        vinculos_resumo = []
        if _tabela_existe(conn, "vinculos_politicos"):
            sql_vinc = ("SELECT nome_socio_vinculado, fonte, cargo_ou_funcao, orgao_ou_partido, "
                        "ano, situacao, detalhe, sq_candidato FROM vinculos_politicos WHERE cnpj_empresa = ?")
            params_vinc = [cnpj]
            fontes = _lista_valores(vinculo_fonte)
            if fontes:
                ph = ",".join("?" for _ in fontes)
                sql_vinc += f" AND fonte IN ({ph})"
                params_vinc.extend(fontes)
            sql_vinc += " LIMIT 100"
            vinculos_politicos = [dict(r) for r in conn.execute(sql_vinc, params_vinc)]
            for v in vinculos_politicos:
                v["valor_doacao"] = valor_doacao(v.get("detalhe"))
            _anexar_perfil_candidato(conn, vinculos_politicos)
            if vinculo_fonte:
                # Resumo sempre com o total real, sem o filtro de exibição acima
                # (senão o valor de doações somado abaixo ficaria mascarado
                # quando o filtro exclui justamente as linhas TSE_DOACAO).
                vinculos_resumo = [dict(r) for r in conn.execute(
                    "SELECT detalhe FROM vinculos_politicos WHERE cnpj_empresa = ? LIMIT 100", (cnpj,))]
                for v in vinculos_resumo:
                    v["valor_doacao"] = valor_doacao(v.get("detalhe"))
            else:
                vinculos_resumo = vinculos_politicos
        contratos_governamentais = []
        if _tabela_existe(conn, "contratos_governamentais"):
            contratos_governamentais = [dict(r) for r in conn.execute(
                "SELECT numero_contrato, objeto, orgao_superior, orgao, modalidade_compra, "
                "situacao_contrato, data_assinatura, data_inicio_vigencia, data_fim_vigencia, "
                "valor_inicial, valor_final, mes_referencia FROM contratos_governamentais "
                "WHERE cnpj_empresa = ? ORDER BY data_assinatura DESC LIMIT 100", (cnpj,))]
        beneficios_fiscais = []
        beneficios_resumo = []
        if _tabela_existe(conn, "beneficios_fiscais"):
            sql_ben = ("SELECT tipo, ano, valor, tipo_entidade, beneficio_fiscal, base_legal, "
                       "inicio_habilitacao, fim_habilitacao FROM beneficios_fiscais WHERE cnpj_empresa = ?")
            params_ben = [cnpj]
            tipos_ben = _lista_valores(beneficio_tipo)
            if tipos_ben:
                ph = ",".join("?" for _ in tipos_ben)
                sql_ben += f" AND tipo IN ({ph})"
                params_ben.extend(tipos_ben)
            sql_ben += " ORDER BY ano DESC LIMIT 100"
            beneficios_fiscais = [dict(r) for r in conn.execute(sql_ben, params_ben)]
            if beneficio_tipo:
                # Resumo sempre com o total real (senão o valor de renúncia
                # fiscal somado abaixo ficaria mascarado quando o filtro
                # exclui justamente as linhas tipo=RENUNCIA).
                beneficios_resumo = [dict(r) for r in conn.execute(
                    "SELECT tipo, valor FROM beneficios_fiscais WHERE cnpj_empresa = ? "
                    "ORDER BY ano DESC LIMIT 100", (cnpj,))]
            else:
                beneficios_resumo = beneficios_fiscais
        contratos_pncp = []
        contratos_pncp_resumo = []
        if _tabela_existe(conn, "contratos_pncp"):
            sql_pncp = ("SELECT numero_controle_pncp, orgao_nome, unidade_nome, municipio, uf, categoria, "
                        "objeto, data_assinatura, data_inicio_vigencia, data_fim_vigencia, "
                        "valor_inicial, valor_global FROM contratos_pncp WHERE cnpj_empresa = ?")
            params_pncp = [cnpj]
            categorias = _lista_valores(pncp_categoria)
            if categorias:
                ph = ",".join("?" for _ in categorias)
                sql_pncp += f" AND categoria IN ({ph})"
                params_pncp.extend(categorias)
            sql_pncp += " ORDER BY data_assinatura DESC LIMIT 100"
            contratos_pncp = [dict(r) for r in conn.execute(sql_pncp, params_pncp)]
            if pncp_categoria:
                # Resumo sempre com o total real (senão o valor total em
                # contratos PNCP somado abaixo ficaria mascarado quando o
                # filtro exclui contratos de outras categorias).
                contratos_pncp_resumo = [dict(r) for r in conn.execute(
                    "SELECT valor_global, valor_inicial FROM contratos_pncp WHERE cnpj_empresa = ? "
                    "ORDER BY data_assinatura DESC LIMIT 100", (cnpj,))]
            else:
                contratos_pncp_resumo = contratos_pncp
        marcas_inpi = []
        if _tabela_existe(conn, "marcas_inpi"):
            marcas_inpi = [dict(r) for r in conn.execute(
                "SELECT numero_inpi, nome_marca, situacao, data_deposito, data_concessao, "
                "data_vigencia FROM marcas_inpi WHERE cnpj_empresa = ? "
                "ORDER BY data_deposito DESC LIMIT 100", (cnpj,))]
        # Due diligence dos sócios (etapa due_diligence do pipeline): PGFN
        # pessoa física, servidor federal, CEAF, Bolsa Família e embargo do
        # IBAMA — "possível correspondência" por CPF mascarado + nome.
        ocorrencias_socios = []
        if _tabela_existe(conn, "ocorrencias_socios"):
            ocorrencias_socios = [dict(r) for r in conn.execute(
                "SELECT nome_socio_vinculado, cpf_parcial, fonte, descricao, orgao, valor, "
                "data_referencia, situacao, criterio FROM ocorrencias_socios "
                "WHERE cnpj_empresa = ? ORDER BY fonte, data_referencia DESC LIMIT 100", (cnpj,))]
        unidades_conservacao = []
        if _tabela_existe(conn, "unidades_conservacao_empresas"):
            unidades_conservacao = [dict(r) for r in conn.execute(
                "SELECT uc_nome, uc_categoria, uc_grupo, uc_esfera "
                "FROM unidades_conservacao_empresas WHERE cnpj_empresa = ?", (cnpj,))]
        risco_geologico = []
        if _tabela_existe(conn, "risco_geologico_empresas"):
            risco_geologico = [dict(r) for r in conn.execute(
                "SELECT fonte, municipio, local, tipo, grau_risco "
                "FROM risco_geologico_empresas WHERE cnpj_empresa = ?", (cnpj,))]
        ambiental_proximidade = []
        ambiental_proximidade_resumo = []
        if _tabela_existe(conn, "ambiental_proximidade"):
            sql_amb = ("SELECT tipo, referencia, detalhe, distancia_km, match_confianca "
                       "FROM ambiental_proximidade WHERE cnpj_empresa = ?")
            params_amb = [cnpj]
            tipos_amb = _lista_valores(ambiental_proximidade_tipo)
            if tipos_amb:
                ph = ",".join("?" for _ in tipos_amb)
                sql_amb += f" AND tipo IN ({ph})"
                params_amb.extend(tipos_amb)
            sql_amb += " ORDER BY distancia_km ASC LIMIT 100"
            ambiental_proximidade = [dict(r) for r in conn.execute(sql_amb, params_amb)]
            if ambiental_proximidade_tipo:
                # Resumo sempre com o total real, sem o filtro de exibição acima.
                ambiental_proximidade_resumo = [dict(r) for r in conn.execute(
                    "SELECT tipo FROM ambiental_proximidade WHERE cnpj_empresa = ? "
                    "ORDER BY distancia_km ASC LIMIT 100", (cnpj,))]
            else:
                ambiental_proximidade_resumo = ambiental_proximidade
        col_precisao = "precisao" if _coluna_existe(conn, "enriquecimento_places", "precisao") else "NULL AS precisao"
        geo = conn.execute(
            f"SELECT latitude, longitude, {col_precisao} FROM enriquecimento_places WHERE cnpj_empresa = ?",
            (cnpj,)).fetchone()
        contato = None
        if _tabela_existe(conn, "enriquecimento_contato"):
            contato = conn.execute(
                "SELECT whatsapp, site, instagram, facebook, linkedin "
                "FROM enriquecimento_contato WHERE cnpj_empresa = ?", (cnpj,)).fetchone()
    valor_divida = sum(d["valor"] for d in dividas if d.get("valor"))
    valor_sancoes = sum(s["valor_multa"] for s in sancoes if s.get("valor_multa"))
    valor_ambiental = sum(a["valor_multa"] for a in ambiental if a.get("valor_multa"))
    valor_contratos_gov = sum(
        (c.get("valor_final") or c.get("valor_inicial") or 0) for c in contratos_governamentais)
    valor_renuncia = sum(
        b["valor"] for b in beneficios_resumo if b.get("tipo") == "RENUNCIA" and b.get("valor"))
    valor_pncp = sum(
        (p.get("valor_global") or p.get("valor_inicial") or 0) for p in contratos_pncp_resumo)
    valor_doacoes = sum(v["valor_doacao"] for v in vinculos_resumo if v.get("valor_doacao"))
    emp = dict(empresa)
    emp["cnae_principal_desc"] = cnae_desc(emp.get("cnae_principal"))
    emp["situacao_cadastral_desc"] = situacao_desc(emp.get("situacao_cadastral"))
    resultado = {
        "empresa": emp,
        "socios": socios,
        "jucees": dict(jucees) if jucees else None,
        "geolocalizacao": dict(geo) if geo else None,
        "contato": dict(contato) if contato else None,
        "processos_judiciais": processos,
        "processos_socios": processos_socios,
        "processos_descartados": processos_descartados,
        "grupo_economico": grupo_economico,
        "risco_pais_socios": risco_pais_socios,
        "redes_sociais": redes_sociais,
        "devedor_contumaz_es": devedor_contumaz_es,
        "insolvencia": insolvencia,
        "par_es": par_es,
        "contratos_tcees": contratos_tcees,
        "contratos_estaduais_es": contratos_estaduais,
        "sancoes_administrativas": sancoes,
        "infracoes_ambientais": ambiental,
        "dividas_ativas": dividas,
        "vinculos_politicos": vinculos_politicos,
        "contratos_governamentais": contratos_governamentais,
        "beneficios_fiscais": beneficios_fiscais,
        "contratos_pncp": contratos_pncp,
        "marcas_inpi": marcas_inpi,
        "ocorrencias_socios": ocorrencias_socios,
        "unidades_conservacao": unidades_conservacao,
        "ambiental_proximidade": ambiental_proximidade,
        "risco_geologico": risco_geologico,
        "resumo": {
            "qtd_socios": len(socios),
            "qtd_processos": len(processos_resumo),
            "qtd_processos_re": len(processos_re),
            "qtd_processos_socios_es": len(processos_socios),
            "qtd_sancoes": qtd_sancoes_real,
            "qtd_infracoes_ambientais": len(ambiental),
            "qtd_dividas_ativas": len(dividas),
            "qtd_vinculos_politicos": len(vinculos_resumo),
            "qtd_contratos_governamentais": len(contratos_governamentais),
            "qtd_beneficios_fiscais": len(beneficios_resumo),
            "qtd_contratos_pncp": len(contratos_pncp_resumo),
            "qtd_marcas_inpi": len(marcas_inpi),
            "qtd_ocorrencias_socios": len(ocorrencias_socios),
            "qtd_unidades_conservacao": len(unidades_conservacao),
            "qtd_ambiental_proximidade": len(ambiental_proximidade_resumo),
            "qtd_risco_geologico": len(risco_geologico),
            "valor_total_divida_ativa": valor_divida,
            "valor_total_sancoes": valor_sancoes,
            "valor_total_infracoes_ambientais": valor_ambiental,
            "valor_total_contratos_governamentais": valor_contratos_gov,
            "valor_total_renuncia_fiscal": valor_renuncia,
            "valor_total_contratos_pncp": valor_pncp,
            "valor_total_doacoes": valor_doacoes,
            # Só conta como pendência quando a empresa é RÉ no processo — ser
            # autora (ex.: cobrando uma dívida) não é um passivo/risco.
            "tem_pendencia_juridica_ou_fiscal": bool(processos_re or qtd_sancoes_real or ambiental or dividas),
        },
    }
    # Nota de risco de integridade (regras explícitas, ver avaliacao_integridade.py).
    # Sempre sobre os dados SEM os filtros de exibição do modal (polo/classe/tipo):
    # a nota da empresa não pode mudar conforme o filtro da busca.
    filtrado = any((processo_polo, processo_classe, sancao_tipo, sancao_orgao, beneficio_tipo,
                    vinculo_fonte, pncp_categoria, ambiental_proximidade_tipo))
    base = obter_empresa(cnpj) if filtrado else resultado
    resultado["avaliacao_integridade"] = (base or {}).get("avaliacao_integridade") if filtrado \
        else avaliacao_integridade.avaliar(resultado)
    return resultado


# Candidato/cargo/município/UF do beneficiário -- comum às 3 fontes que
# têm essa cauda no texto de `detalhe` (só muda o prefixo/valor antes):
#   "Doou R$ X pra campanha de Y (cargo) em cidade/UF"                  (TSE_DOACAO)
#   "...fonte original de R$ X doados pra campanha de Y (cargo) em .../UF" (TSE_DOADOR_ORIGINARIO)
#   "Forneceu produto/serviço (R$ X, N despesa(s)) pra campanha de Y (cargo) em .../UF" (TSE_FORNECEDOR_CAMPANHA)
# O valor em si já é extraído à parte por `valor_doacao()` (cobre as 3).
_RE_CANDIDATO_CAMPANHA = re.compile(
    r"pra campanha de (.+?) \((.+?)\) em (.+?)/([A-Z]{2})"
)

# Achado real (26/09/2026): pelo menos 1 candidato (Prefeito de Vitória,
# 2024) vem com NM_CANDIDATO = CPF completo na fonte do próprio TSE (bug
# da fonte, não nosso -- só 1 caso em toda a base até agora). Sem nome de
# verdade não dá pra mostrar no ranking de candidatos -- ainda assim o
# vínculo da EMPRESA continua contando normalmente, só não vira uma linha
# de candidato com um CPF no lugar do nome.
_RE_NOME_MASCARADO_CPF = re.compile(r"^\d{3}\.\d{3}\.\d{3}-\d{2}$")

# Fontes TSE que representam algum tipo de APOIO FINANCEIRO a uma campanha
# (dinheiro ou produto/serviço) -- exclui TSE_CANDIDATURA (não é dinheiro,
# é o sócio sendo o próprio candidato) e PEP (não vem do TSE).
_FONTES_APOIO_FINANCEIRO = ("TSE_DOACAO", "TSE_DOADOR_ORIGINARIO", "TSE_FORNECEDOR_CAMPANHA")


def ranking_doacoes_eleitorais(limite: int | None = None, ano: str | None = "2026") -> dict:
    """Ranking de apoio financeiro eleitoral (TSE, via vinculos_politicos)
    — quais CANDIDATOS mais receberam e quais EMPRESAS mais apoiaram, por
    nº de vínculos e por valor total. Cobre os 3 tipos de vínculo que têm
    valor em R$ (26/09/2026 em diante, ver _FONTES_APOIO_FINANCEIRO):
    doação por sócio pessoa física, empresa como fonte original de doação
    (CNPJ direto) e empresa como fornecedora de campanha (CNPJ direto) --
    esse último é hoje o maior grupo (~1.284 vínculos no ES/2026, contra
    ~950 de doação por sócio).

    `ano` filtra pra uma eleição específica (padrão "2026", a atual) —
    None combina todos os anos disponíveis. Por quê o padrão não é "todos":
    um político de carreira (ex.: já foi candidato a Governador em anos
    anteriores) acumula MUITO mais doações históricas que qualquer
    candidato do ciclo atual, então sem esse filtro a candidatura atual
    dele ficava "escondida" atrás da agregação de anos antigos (achado
    real, 26/09/2026: JOSÉ RENATO CASAGRANDE tinha 18 vínculos reais como
    candidato a Senador em 2026, mas só aparecia no ranking combinado como
    "Governador" com 907 doações de ciclos passados).

    O valor/candidato/cargo/município não são colunas estruturadas na
    fonte — só existe o texto livre em `detalhe`, parseado aqui (valor via
    `valor_doacao()`, resto via `_RE_CANDIDATO_CAMPANHA` — ver os dois pra
    o formato exato de cada fonte).

    Cada candidato do ranking vem enriquecido com `perfil_candidato` (foto,
    redes sociais, bens declarados — ver `_buscar_perfis_candidatos`),
    quando o perfil já foi importado (só existe pra 2026 até agora).

    Com `ano=None` ("Todos os anos"), cada pessoa vira UMA linha só (agrupa
    só por nome, não por cargo/ano) — valor/qtd somados de TODAS as
    candidaturas dela, mas cargo/município/perfil_candidato (foto, redes,
    bens) exibidos são sempre da candidatura mais RECENTE. `candidaturas`
    lista cada cargo+ano que compõe a soma (com qtd/valor individuais),
    pra deixar claro que o total é histórico quando há mais de uma —
    achado real, 26/09/2026: sem isso, JOSÉ RENATO CASAGRANDE aparecia 3x
    (Governador/2018, Governador/2022, Senador/2026) em vez de uma linha
    consolidada.

    Atenção: o vínculo de doação por sócio é por SÓCIO, não por empresa —
    se a mesma pessoa é sócia de várias empresas, a doação aparece em
    todas elas (risco de duplicação ao ler "empresas que mais apoiaram"
    como vínculos distintos). Os dois vínculos por CNPJ direto não têm
    esse problema.
    """
    with _conn() as conn:
        if not _tabela_existe(conn, "vinculos_politicos"):
            return {"candidatos_por_quantidade": [], "candidatos_por_valor": [],
                     "empresas_por_quantidade": [], "empresas_por_valor": [], "anos_disponiveis": []}
        ph = ",".join("?" for _ in _FONTES_APOIO_FINANCEIRO)
        # Anos com vínculo financeiro de verdade (não necessariamente todo
        # ano em config.TSE_ANOS_ELEICAO -- alguns nunca completaram o
        # processamento) -- pro front montar os botões de filtro dinamicamente,
        # sem precisar saber de antemão quais anos existem.
        anos_disponiveis = [r["ano"] for r in conn.execute(
            f"SELECT DISTINCT ano FROM vinculos_politicos WHERE fonte IN ({ph}) ORDER BY ano DESC",
            _FONTES_APOIO_FINANCEIRO
        )]
        sql = (f"SELECT cnpj_empresa, nome_socio_vinculado, detalhe, fonte, sq_candidato, ano, orgao_ou_partido "
               f"FROM vinculos_politicos WHERE fonte IN ({ph})")
        params = list(_FONTES_APOIO_FINANCEIRO)
        if ano:
            sql += " AND ano = ?"
            params.append(ano)
        rows = conn.execute(sql, params).fetchall()
        razoes = {}
        cnpjs = list({r["cnpj_empresa"] for r in rows})
        for i in range(0, len(cnpjs), 900):  # SQLite limita ~999 params por IN
            lote = cnpjs[i:i + 900]
            qs = ",".join("?" * len(lote))
            for r in conn.execute(
                    f"SELECT cnpj, razao_social FROM empresas WHERE cnpj IN ({qs})", lote):
                razoes[r["cnpj"]] = r["razao_social"]

        candidatos, empresas = {}, {}
        for r in rows:
            valor = valor_doacao(r["detalhe"]) or 0.0
            m = _RE_CANDIDATO_CAMPANHA.search(r["detalhe"] or "")
            if not m:
                continue
            candidato, cargo, municipio, uf = m.groups()

            # Com `ano` filtrado (um ciclo eleitoral só), agrupa por
            # nome/cargo/município/ano — não tem ambiguidade (ninguém é
            # candidato a 2 cargos na mesma eleição). Com `ano=None` ("Todos
            # os anos"), agrupa só por NOME — um político de carreira (ex.:
            # já foi candidato a Governador em anos anteriores e é Senador
            # em 2026) vira UMA linha só, valor somado de todas as
            # candidaturas (achado real, 26/09/2026: JOSÉ RENATO CASAGRANDE
            # aparecia 3x no "Todos os anos" — Governador/2018,
            # Governador/2022, Senador/2026 — cada cargo/ano virando uma
            # linha separada, confuso). Nome normalizado sem acento porque o
            # mesmo candidato pode vir com/sem acento em anos diferentes do
            # TSE (ex.: "JOSÉ RENATO CASAGRANDE" vs "JOSE RENATO
            # CASAGRANDE"). Mantém a primeira grafia "bonita" vista (com
            # acento) pra exibir.
            if not _RE_NOME_MASCARADO_CPF.match(candidato):
                chave_cand = ((_sem_acento(candidato), _sem_acento(cargo), _sem_acento(municipio), uf, r["ano"])
                              if ano else (_sem_acento(candidato),))
                agg_c = candidatos.setdefault(
                    chave_cand, {"qtd": 0, "valor": 0.0, "candidato": candidato, "cargo": cargo,
                                 "municipio": municipio, "uf": uf, "sq_candidato": r["sq_candidato"],
                                 "ano": r["ano"], "fontes": set(), "candidaturas": {}, "doadores": {},
                                 "partido": r["orgao_ou_partido"]})
                agg_c["qtd"] += 1
                agg_c["valor"] += valor
                agg_c["fontes"].add(r["fonte"])
                # No "Todos os anos", os dados de EXIBIÇÃO (cargo, município,
                # partido, sq_candidato -> foto/redes/bens) vêm sempre da
                # candidatura mais RECENTE já vista pra essa pessoa -- o valor
                # somado é histórico, mas a foto/perfil mostrado é sempre o
                # mais atual (partido muda de legenda com frequência real).
                if not ano and r["ano"] and (not agg_c["ano"] or r["ano"] > agg_c["ano"]):
                    agg_c.update(cargo=cargo, municipio=municipio, uf=uf,
                                 sq_candidato=r["sq_candidato"], ano=r["ano"],
                                 partido=r["orgao_ou_partido"])
                elif ano and not agg_c["sq_candidato"] and r["sq_candidato"]:
                    agg_c["sq_candidato"] = r["sq_candidato"]
                # Cada candidatura distinta (cargo+ano) que compõe essa linha
                # -- transparência de onde vem o total somado (mostrado no
                # front quando há mais de uma, pra não parecer que tudo veio
                # de uma campanha só).
                info_candidatura = agg_c["candidaturas"].setdefault(
                    (cargo, r["ano"]), {"cargo": cargo, "ano": r["ano"], "qtd": 0, "valor": 0.0})
                info_candidatura["qtd"] += 1
                info_candidatura["valor"] += valor
                # Quem apoiou essa candidatura -- "Quem doou" no front,
                # transparência pedida (01/10/2026): clicar no valor do
                # candidato deve mostrar quem contribuiu e quanto, não só o
                # total. Agrupado por empresa (uma empresa pode ter 2+
                # vínculos com o mesmo candidato -- ex.: doou E forneceu).
                info_doador = agg_c["doadores"].setdefault(
                    r["cnpj_empresa"], {"valor": 0.0, "qtd": 0, "fontes": set(), "socios": set()})
                info_doador["valor"] += valor
                info_doador["qtd"] += 1
                info_doador["fontes"].add(r["fonte"])
                if r["nome_socio_vinculado"]:
                    info_doador["socios"].add(r["nome_socio_vinculado"])

            # A EMPRESA continua contando o vínculo mesmo quando o nome do
            # candidato veio corrompido na fonte (bug do TSE, ver acima) --
            # só a linha de candidato não é criada nesse caso.
            cnpj = r["cnpj_empresa"]
            agg_e = empresas.setdefault(cnpj, {"qtd": 0, "valor": 0.0, "socios": set(), "fontes": set()})
            agg_e["qtd"] += 1
            agg_e["valor"] += valor
            agg_e["fontes"].add(r["fonte"])
            if r["nome_socio_vinculado"]:
                agg_e["socios"].add(r["nome_socio_vinculado"])

        perfis = _buscar_perfis_candidatos(
            conn, {(v["sq_candidato"], v["ano"]) for v in candidatos.values() if v["sq_candidato"] and v["ano"]}
        )

    lista_candidatos = [
        {"candidato": v["candidato"], "cargo": v["cargo"], "municipio": v["municipio"], "uf": v["uf"],
         "ano": v["ano"], "partido": v["partido"], "qtd_doacoes": v["qtd"], "valor_total": round(v["valor"], 2),
         "fontes": sorted(v["fontes"]), "perfil_candidato": perfis.get((v["sq_candidato"], v["ano"])),
         "candidaturas": sorted(
             ({"cargo": c["cargo"], "ano": c["ano"], "qtd": c["qtd"], "valor_total": round(c["valor"], 2)}
              for c in v["candidaturas"].values()),
             key=lambda c: c["ano"] or "", reverse=True),
         "doadores": sorted(
             ({"cnpj": cnpj, "razao_social": razoes.get(cnpj), "valor_total": round(info["valor"], 2),
               "qtd": info["qtd"], "fontes": sorted(info["fontes"]), "socios": sorted(info["socios"])}
              for cnpj, info in v["doadores"].items()),
             key=lambda x: -x["valor_total"])}
        for v in candidatos.values()
    ]
    lista_empresas = [
        {"cnpj": cnpj, "razao_social": razoes.get(cnpj), "qtd_doacoes": v["qtd"],
         "valor_total": round(v["valor"], 2), "socios": sorted(v["socios"]), "fontes": sorted(v["fontes"])}
        for cnpj, v in empresas.items()
    ]

    # limite=None -- comportamento padrão desde 27/09/2026 -- devolve TODO
    # mundo com vínculo (não só um top N): a lista completa (não só 20) é
    # o que o usuário pediu pra poder rolar/ver tudo, e o gráfico de barras
    # do front já corta visualmente pros primeiros N por conta própria.
    fatia = slice(None) if limite is None else slice(0, limite)
    return {
        "candidatos_por_quantidade": sorted(lista_candidatos, key=lambda x: -x["qtd_doacoes"])[fatia],
        "candidatos_por_valor": sorted(lista_candidatos, key=lambda x: -x["valor_total"])[fatia],
        "empresas_por_quantidade": sorted(lista_empresas, key=lambda x: -x["qtd_doacoes"])[fatia],
        "empresas_por_valor": sorted(lista_empresas, key=lambda x: -x["valor_total"])[fatia],
        "anos_disponiveis": anos_disponiveis,
        "ano_selecionado": ano,
    }


def evolucao_apoio_financeiro_por_ano() -> list[dict]:
    """Total de apoio financeiro eleitoral (TSE) por ano -- pro gráfico de
    evolução no ranking (`ranking_doacoes_eleitorais`), independente do
    filtro de ano escolhido na tela (esse aqui sempre traz TODOS os anos
    disponíveis, é o que dá pra comparar 2018→2026). Soma valor e conta
    vínculos das 3 fontes financeiras (ver _FONTES_APOIO_FINANCEIRO),
    ano a ano. Endpoint separado (não embutido no ranking principal)
    porque não muda com `ano`/`limite` -- o front busca uma vez só."""
    with _conn() as conn:
        if not _tabela_existe(conn, "vinculos_politicos"):
            return []
        ph = ",".join("?" for _ in _FONTES_APOIO_FINANCEIRO)
        rows = conn.execute(
            f"SELECT ano, detalhe FROM vinculos_politicos WHERE fonte IN ({ph})",
            _FONTES_APOIO_FINANCEIRO
        ).fetchall()
    por_ano = {}
    for r in rows:
        valor = valor_doacao(r["detalhe"]) or 0.0
        d = por_ano.setdefault(r["ano"], {"ano": r["ano"], "qtd": 0, "valor": 0.0})
        d["qtd"] += 1
        d["valor"] += valor
    return sorted(
        ({"ano": v["ano"], "qtd": v["qtd"], "valor_total": round(v["valor"], 2)} for v in por_ano.values()),
        key=lambda x: x["ano"] or ""
    )
