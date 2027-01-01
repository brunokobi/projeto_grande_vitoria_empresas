import sqlite3
import unittest

from src import dataset_queries as dq
from src import seo_paginas


class MascaraCpfNome(unittest.TestCase):
    def test_mascara_cpf_no_fim(self):
        self.assertEqual(dq.mascarar_cpf_nome("FULANO DE TAL 12345678909"),
                         "FULANO DE TAL ***.456.789-**")

    def test_nao_mexe_no_resto(self):
        for nome in ("EMPRESA LTDA", "61.688.357 FULANO DE TAL", "LOJA 123", None, ""):
            self.assertEqual(dq.mascarar_cpf_nome(nome), nome)

    def test_row_factory(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = dq._linha
        r = c.execute("SELECT 'FULANO 12345678909' AS razao_social, '12345678909' AS outro").fetchone()
        self.assertEqual(r["razao_social"], "FULANO ***.456.789-**")
        self.assertEqual(r["outro"], "12345678909")
        self.assertEqual(dict(r)["razao_social"], "FULANO ***.456.789-**")

    def test_slug_sem_cpf(self):
        self.assertEqual(seo_paginas._nome_slug("FULANO DE TAL ***.456.789-**", None), "fulano-de-tal")
        self.assertEqual(seo_paginas._nome_slug("FULANO DE TAL 12345678909", None), "fulano-de-tal")


if __name__ == "__main__":
    unittest.main()
