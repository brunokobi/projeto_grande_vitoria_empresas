"""
Análise das páginas de cidade + atividade (SEO): bairros, porte, capital,
filiais, atividades combinadas e comparação entre as cidades.

Só agregados do cadastro da Receita, nunca dado de uma empresa específica.
Não há "aberturas por ano" porque o banco não tem a data de início de
atividade: `data_situacao` é a data da situação cadastral (há milhares de
empresas em 03/11/2005, por exemplo) e não serve para isso.
"""
from collections import Counter
from html import escape
from statistics import median

from src import dataset_queries
from src.seo_paginas import (CIDADES, MIN_EMPRESAS_ATIVIDADE, MIN_EMPRESAS_BAIRRO, _agregados_cidade, _n, cnae_desc,
                              p_atividade, p_bairro, slugify, titulo)

MIN_CAPITAIS = 10
MAX_BAIRROS = 8
MAX_COMBINADAS = 5

CSS = """
.analise td,.analise th{display:table-cell!important}
.barra{display:grid;grid-template-columns:minmax(110px,190px) 1fr 92px;gap:10px;align-items:center;padding:4px 0;font-size:14px}
.barra i{display:block;height:10px;border-radius:4px;background:var(--green-dim)}
.barra span:last-child{text-align:right;color:var(--muted);font-size:12.5px}
@media(max-width:640px){.barra{grid-template-columns:120px 1fr 78px;gap:8px}}
.analise tr.aqui td{background:rgba(0,255,136,.07);font-weight:600}
"""

T = {
    "pt": {
        "h2": "O setor em {c}: números e comparação",
        "peso": "{c} tem {n} das {gv} empresas ativas desta atividade na Grande Vitória ({p}). É a {pos}ª atividade principal mais comum da cidade.",
        "bairro": "O bairro com mais empresas é {b}, com {n} ({p}). Os {k} primeiros bairros somam {ps} do total.",
        "mei": "Os microempreendedores individuais (MEI) são {p} do setor, contra {pc} no conjunto das empresas de {c}.",
        "capital": "Entre as empresas que não são MEI e declararam capital social, a mediana é de R$ {v}: metade declarou menos e metade, mais.",
        "filial": "{n} dos registros são filiais ({p}); os demais são matrizes.",
        "h3_bairros": "Bairros com mais empresas", "h3_cidades": "Comparação entre as cidades", "h3_comb": "Atividades secundárias mais registradas por essas empresas",
        "th": ("Cidade", "Empresas", "A cada mil empresas da cidade"),
        "nota": "Contagem das empresas ativas pelo CNAE principal e pelo endereço no cadastro da Receita Federal. O capital social é o valor declarado, não o faturamento.",
    },
    "en": {
        "h2": "The sector in {c}: figures and comparison",
        "peso": "{c} has {n} of the {gv} active companies with this activity in Greater Vitória ({p}). It ranks no. {pos} among the city's main activities.",
        "bairro": "The neighborhood with the most companies is {b}, with {n} ({p}). The top {k} neighborhoods account for {ps} of the total.",
        "mei": "Individual microentrepreneurs (MEI) make up {p} of the sector, against {pc} of all companies in {c}.",
        "capital": "Among non-MEI companies that declared share capital, the median is R$ {v}: half declared less and half declared more.",
        "filial": "{n} of the records are branches ({p}); the others are head offices.",
        "h3_bairros": "Neighborhoods with the most companies", "h3_cidades": "Comparison between cities", "h3_comb": "Secondary activities these companies register most",
        "th": ("City", "Companies", "Per thousand companies in the city"),
        "nota": "Active companies counted by main CNAE code and address in the Federal Revenue registry. Share capital is the declared amount, not revenue.",
    },
    "es": {
        "h2": "El sector en {c}: cifras y comparación",
        "peso": "{c} tiene {n} de las {gv} empresas activas de esta actividad en la Gran Vitória ({p}). Ocupa el puesto {pos} entre las actividades principales de la ciudad.",
        "bairro": "El barrio con más empresas es {b}, con {n} ({p}). Los {k} primeros barrios suman el {ps} del total.",
        "mei": "Los microemprendedores individuales (MEI) son el {p} del sector, frente al {pc} del conjunto de empresas de {c}.",
        "capital": "Entre las empresas que no son MEI y declararon capital social, la mediana es de R$ {v}: la mitad declaró menos y la otra mitad, más.",
        "filial": "{n} de los registros son filiales ({p}); los demás son casas matrices.",
        "h3_bairros": "Barrios con más empresas", "h3_cidades": "Comparación entre ciudades", "h3_comb": "Actividades secundarias más registradas por estas empresas",
        "th": ("Ciudad", "Empresas", "Por cada mil empresas de la ciudad"),
        "nota": "Empresas activas contadas por el CNAE principal y la dirección en el registro de la Receita Federal. El capital social es el valor declarado, no la facturación.",
    },
}


def _dec(x: float, lang: str) -> str:
    s = f"{x:.1f}"
    return s if lang == "en" else s.replace(".", ",")


def _pct(parte: int, todo: int, lang: str) -> str:
    return _dec(100 * parte / todo, lang) + "%"


def calcular(linhas: list, cod: str) -> dict:
    """Agrega as empresas de uma atividade em uma cidade."""
    bairros, nomes, combinadas = Counter(), {}, Counter()
    for r in linhas:
        b = (r["bairro"] or "").strip()
        if b:
            s = slugify(b)
            bairros[s] += 1
            nomes.setdefault(s, Counter())[b] += 1
        combinadas.update({x.strip() for x in (r["cnae_secundarios"] or "").split(",")} - {"", cod})
    capitais = [float(r["capital_social"]) for r in linhas
                if r["regime_tributario"] != "MEI" and float(r["capital_social"] or 0) > 0]
    return {
        "total": len(linhas),
        "mei": sum(r["regime_tributario"] == "MEI" for r in linhas),
        "filiais": sum(r["cnpj"][8:12] != "0001" for r in linhas),
        "capital_mediano": median(capitais) if len(capitais) >= MIN_CAPITAIS else None,
        "bairros": [(s, nomes[s].most_common(1)[0][0], n) for s, n in bairros.most_common(MAX_BAIRROS)],
        "combinadas": combinadas.most_common(MAX_COMBINADAS),
    }


def html_atividade(lang: str, cidade: str, cod: str) -> str:
    """Bloco de análise; vazio quando há poucas empresas para tirar conclusão."""
    municipio, nome = CIDADES[cidade]
    with dataset_queries._conn() as c:
        linhas = c.execute("SELECT cnpj, bairro, regime_tributario, capital_social, cnae_secundarios FROM empresas "
                           "WHERE municipio = ? AND cnae_principal = ?", (municipio, cod)).fetchall()
    if len(linhas) < MIN_EMPRESAS_ATIVIDADE:
        return ""
    t = T[lang]
    d = calcular(linhas, cod)
    total = d["total"]
    agregados = {s: _agregados_cidade(m) for s, (m, _) in CIDADES.items()}
    por_cidade = {s: dict(a["atividades"]).get(cod, 0) for s, a in agregados.items()}
    aqui = agregados[cidade]
    pos = 1 + sum(n > total for _, n in aqui["atividades"])
    gv = sum(por_cidade.values())

    frases = [t["peso"].format(c=nome, n=_n(total, lang), gv=_n(gv, lang), p=_pct(total, gv, lang), pos=pos)]
    if len(d["bairros"]) >= 3:
        _, b, n = d["bairros"][0]
        frases.append(t["bairro"].format(b=titulo(b), n=_n(n, lang), p=_pct(n, total, lang), k=3,
                                         ps=_pct(sum(x[2] for x in d["bairros"][:3]), total, lang)))
    frases.append(t["mei"].format(p=_pct(d["mei"], total, lang), pc=_pct(aqui["mei"], aqui["total"], lang), c=nome))
    if d["capital_mediano"] is not None:
        frases.append(t["capital"].format(v=_n(d["capital_mediano"], lang)))
    if d["filiais"]:
        frases.append(t["filial"].format(n=_n(d["filiais"], lang), p=_pct(d["filiais"], total, lang)))

    barras = ""
    if d["bairros"]:
        maior = d["bairros"][0][2]
        for s, b, n in d["bairros"]:
            rotulo = escape(titulo(b))
            # o bairro só tem página indexável a partir de MIN_EMPRESAS_BAIRRO empresas
            if aqui["bairro_por_slug"].get(s, (0, 0))[1] >= MIN_EMPRESAS_BAIRRO:
                rotulo = f'<a href="{p_bairro(lang, cidade, s)}">{rotulo}</a>'
            barras += (f'<div class="barra"><span>{rotulo}</span><i style="width:{100 * n / maior:.0f}%"></i>'
                       f'<span>{_n(n, lang)} ({_pct(n, total, lang)})</span></div>')
        barras = f'<h2>{t["h3_bairros"]}</h2><div class="card">{barras}</div>'

    corpo_tab = ""
    for s, n in sorted(por_cidade.items(), key=lambda x: -x[1]):
        rotulo = escape(CIDADES[s][1])
        if n and s != cidade:
            rotulo = f'<a href="{p_atividade(lang, s, cod)}">{rotulo}</a>'
        mil = _dec(1000 * n / agregados[s]["total"], lang) if agregados[s]["total"] else "—"
        corpo_tab += f'<tr{" class=aqui" if s == cidade else ""}><td>{rotulo}</td><td>{_n(n, lang)}</td><td>{mil}</td></tr>'
    tabela = (f'<h2>{t["h3_cidades"]}</h2><table class="analise"><tr>' + "".join(f"<th>{x}</th>" for x in t["th"])
              + f"</tr>{corpo_tab}</table>")

    comb = "".join(f'<li>{escape(cnae_desc(x, lang))} <span class="n">{_n(n, lang)} ({_pct(n, total, lang)})</span></li>'
                   for x, n in d["combinadas"] if cnae_desc(x, lang))
    comb = f'<h2>{t["h3_comb"]}</h2><div class="card"><ul class="lista">{comb}</ul></div>' if comb else ""

    return (f'<style>{CSS}</style><h2>{escape(t["h2"].format(c=nome))}</h2>'
            f'<div class="card">{"".join(f"<p>{escape(f)}</p>" for f in frases)}</div>'
            f'{barras}{tabela}{comb}<p class="nota">{t["nota"]}</p>')
