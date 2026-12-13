"""Remoção de empresas a pedido do titular (LGPD, art. 18).

A lista fica em `data/remocoes.txt` (um CNPJ por linha, só os dígitos contam;
linhas com `#` são comentário). `data/` não vai para o git, então a lista não
fica pública. Diferente de `data/seo_remocoes.txt`, que só tira a página de
SEO: aqui a empresa sai do banco inteiro (busca, mapa, relatório, API, MCP).

Onde é aplicada:
- `refresh_dataset.py`, no banco novo, antes da troca (o banco do site é
  substituído pelo Release todo dia, então apagar uma vez só não basta);
- `python -m src.remocoes data/grande_vitoria.db`, para aplicar já no banco
  atual sem esperar a próxima atualização;
- o ETL (`scripts/vps-publicar-2h.sh`, repo de extração) copia este arquivo e
  a lista do app do site para o container `geo` e aplica antes de publicar,
  para o Release público também sair sem a empresa.

Apaga, em toda tabela, as linhas com `cnpj`/`cnpj_empresa` igual ao CNPJ, e as
com `cnpj_basico` igual à raiz quando não sobra outro estabelecimento da mesma
raiz na tabela `empresas`.
"""
import re
import sqlite3
import sys
from pathlib import Path

LISTA = Path(__file__).resolve().parent.parent / "data" / "remocoes.txt"
_COLUNAS_CNPJ = ("cnpj", "cnpj_empresa")
_COLUNAS_RAIZ = ("cnpj_basico",)


def ler(caminho: Path = None) -> set:
    try:
        linhas = (caminho or LISTA).read_text().splitlines()
    except FileNotFoundError:
        return set()
    cnpjs = set()
    for linha in linhas:
        digitos = re.sub(r"\D", "", linha.split("#", 1)[0])
        if len(digitos) == 14:
            cnpjs.add(digitos)
    return cnpjs


def aplicar(db_path, cnpjs=None, log=print) -> int:
    """Apaga os CNPJs do banco. Devolve o total de linhas apagadas."""
    cnpjs = ler() if cnpjs is None else set(cnpjs)
    if not cnpjs:
        return 0
    total = 0
    with sqlite3.connect(str(db_path), timeout=120) as c:
        tabelas = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE '%\\_fts\\_%' ESCAPE '\\'")]
        colunas = {t: {r[1] for r in c.execute(f'PRAGMA table_info("{t}")')} for t in tabelas}
        for cnpj in sorted(cnpjs):
            for t in tabelas:
                for col in _COLUNAS_CNPJ:
                    if col in colunas[t]:
                        n = c.execute(f'DELETE FROM "{t}" WHERE "{col}" = ?', (cnpj,)).rowcount
                        if n:
                            log(f"[remocoes] {cnpj}: {n} linha(s) de {t}")
                            total += n
            raiz = cnpj[:8]
            sobra = "empresas" in colunas and c.execute(
                "SELECT 1 FROM empresas WHERE substr(cnpj, 1, 8) = ? LIMIT 1", (raiz,)).fetchone()
            if not sobra:
                for t in tabelas:
                    for col in _COLUNAS_RAIZ:
                        if col in colunas[t]:
                            n = c.execute(f'DELETE FROM "{t}" WHERE "{col}" = ?', (raiz,)).rowcount
                            if n:
                                log(f"[remocoes] {cnpj}: {n} linha(s) de {t} (raiz)")
                                total += n
    return total


if __name__ == "__main__":
    # Só biblioteca padrão: o ETL copia este arquivo para o container e roda
    # `python3 remocoes.py BANCO LISTA`.
    if len(sys.argv) not in (2, 3):
        sys.exit("uso: python -m src.remocoes CAMINHO_DO_BANCO [CAMINHO_DA_LISTA]")
    lista = ler(Path(sys.argv[2])) if len(sys.argv) == 3 else ler()
    n = aplicar(sys.argv[1], lista)
    print(f"[remocoes] {len(lista)} CNPJ(s) na lista, {n} linha(s) apagada(s)")
