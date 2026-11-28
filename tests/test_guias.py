import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from guias import config, gerar_lancamentos, ler_guia, interpretar_texto

EX = Path(__file__).resolve().parent.parent / "exemplos"
CFG = config.CONFIG_PADRAO


class TestExtrator(unittest.TestCase):
    def test_dae(self):
        g = ler_guia(EX / "dae_icms_exemplo.txt", CFG["receitas"])
        self.assertEqual(g.tipo, "DAE")
        self.assertEqual(g.tributo, "ICMS")
        self.assertEqual(g.cnpj, "12.345.678/0001-90")
        self.assertEqual(g.codigo_receita, "1112-0")
        self.assertEqual(g.periodo_referencia, "10/2026")
        self.assertEqual(g.vencimento, date(2026, 11, 20))
        self.assertEqual(g.numero_documento, "2026.000123456")
        self.assertEqual(g.valor_principal, Decimal("10500.00"))
        self.assertEqual(g.multa, Decimal("210.00"))
        self.assertEqual(g.juros, Decimal("52.50"))
        self.assertEqual(g.valor_total, Decimal("10762.50"))
        self.assertEqual(g.avisos, [])

    def test_gnre_receita_mapeada(self):
        g = ler_guia(EX / "gnre_st_exemplo.txt", CFG["receitas"])
        self.assertEqual(g.tipo, "GNRE")
        self.assertEqual(g.uf, "BA")
        self.assertEqual(g.tributo, "ICMS_ST")
        self.assertEqual(g.razao_social, "COMERCIO EXEMPLO LTDA")
        self.assertEqual(g.valor_total, Decimal("3250.75"))
        self.assertEqual(g.avisos, [])

    def test_total_pelo_codigo_de_barras(self):
        # código de barras de arrecadação: 8 + segmento 6 + valor 00000123456 (1.234,56)
        barras = "8" + "1" + "6" + "0" + "00000123456" + "0" * 29
        g = interpretar_texto(f"DARE ICMS\nVENCIMENTO 10/12/2026\n{barras}")
        self.assertEqual(g.valor_total, Decimal("1234.56"))


class TestContabil(unittest.TestCase):
    def test_lancamentos(self):
        g = ler_guia(EX / "dae_icms_exemplo.txt", CFG["receitas"])
        lancs, erros = gerar_lancamentos([g], CFG)
        self.assertEqual(erros, [])
        self.assertEqual(len(lancs), 4)  # provisão + principal + multa + juros
        prov = lancs[0]
        self.assertEqual((prov.debito, prov.credito), ("3.1.2.01.001", "2.1.3.01.001"))
        self.assertIn("PROVISAO ICMS REF 10/2026 CONF DAE 2026.000123456", prov.historico)
        pagos = sum(l.valor for l in lancs if l.credito == CFG["contas_gerais"]["banco"])
        self.assertEqual(pagos, g.valor_total)


if __name__ == "__main__":
    unittest.main()
