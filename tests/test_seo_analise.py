import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import seo_analise


def emp(i, bairro="CENTRO", regime="Normal", capital=1000, sec="", ordem="0001"):
    return {"cnpj": f"{i:08d}{ordem}00", "bairro": bairro, "regime_tributario": regime,
            "capital_social": capital, "cnae_secundarios": sec}


class Calcular(unittest.TestCase):
    def test_junta_grafias_do_mesmo_bairro(self):
        d = seo_analise.calcular([emp(1, "ENSEADA DO SUA"), emp(2, "ENSEADA DO SUÁ"), emp(3, "CENTRO"), emp(4, None)], "1")
        self.assertEqual([(s, n) for s, _, n in d["bairros"]], [("enseada-do-sua", 2), ("centro", 1)])

    def test_mediana_ignora_mei_e_capital_zero(self):
        linhas = [emp(i, capital=100 * i) for i in range(1, 12)] + [emp(90, regime="MEI", capital=9e9), emp(91, capital=0)]
        self.assertEqual(seo_analise.calcular(linhas, "1")["capital_mediano"], 600)

    def test_poucos_capitais_nao_tem_mediana(self):
        self.assertIsNone(seo_analise.calcular([emp(1)], "1")["capital_mediano"])

    def test_filiais_e_combinadas(self):
        d = seo_analise.calcular([emp(1, sec="22, 33,22"), emp(1, sec="22,1", ordem="0002")], "1")
        self.assertEqual(d["filiais"], 1)
        self.assertEqual(d["combinadas"], [("22", 2), ("33", 1)])


if __name__ == "__main__":
    unittest.main()
