import sqlite3
import unittest

from foi_em_dobro.analise import abrir_banco, analisar
from foi_em_dobro.demo import RECORTE, preencher, reais


class TestExtrato(unittest.TestCase):
    def banco(self, caso="A"):
        db = abrir_banco()
        self.addCleanup(db.close)
        preencher(db, caso)
        return db

    def credito(self, db, codigo, valor, *, debito="T02", conta="demo",
                estado="efetivado", hora="2026-12-16 10:00:00"):
        db.execute("INSERT INTO estorno VALUES (?, ?, ?, ?, ?, ?)",
                   (conta, codigo, debito, hora, valor, estado))

    def test_duas_liquidacoes_sao_indicio(self):
        p = analisar(self.banco(), **RECORTE)
        self.assertEqual((p.estado, p.liquido_centavos, p.evidencias),
                         ("possivel_duplicidade", 17980, ("T01", "T02")))
        self.assertIn("Conferir", p.nota)

    def test_pendencia_fora_do_total(self):
        p = analisar(self.banco("B"), **RECORTE)
        self.assertEqual((p.estado, p.liquido_centavos, p.evidencias),
                         ("pendencia", 8990, ("T01", "T02")))

    def test_estorno_posterior_a_compra(self):
        p = analisar(self.banco("C"), **RECORTE)
        self.assertEqual((p.estado, p.liquido_centavos, p.evidencias),
                         ("estorno", 8990, ("T01", "T02", "E03")))

    def test_estado_desconhecido_impede_total(self):
        p = analisar(self.banco("D"), **RECORTE)
        self.assertEqual((p.estado, p.liquido_centavos, p.evidencias),
                         ("inconclusivo", None, ("T01", "T02")))
        self.assertIn("T02", p.nota)

    def test_nota_indica_a_compra_confirmada(self):
        for caso in ["B", "C", "D"]:
            with self.subTest(caso=caso):
                p = analisar(self.banco(caso), **RECORTE)
                self.assertIn("T01 foi liquidado", p.nota)
                self.assertIn("T02", p.nota)

    def test_nota_nao_atribui_estado_pelo_id(self):
        db = self.banco()
        db.execute("UPDATE debito SET estado = NULL WHERE id = 'T01'")
        p = analisar(db, **RECORTE)
        self.assertIsNone(p.liquido_centavos)
        self.assertIn("T02 foi liquidado", p.nota)
        self.assertIn("estado de T01", p.nota)

    def test_contas_distintas_com_mesmo_id(self):
        db = self.banco()
        self.credito(db, "fora", 8990, conta="outra")
        p = analisar(db, **RECORTE)
        self.assertEqual(p.liquido_centavos, 17980)
        self.assertEqual(p.evidencias, ("T01", "T02"))

    def test_filtros_inclusive_limite_superior_exclusivo(self):
        db = self.banco()
        for i, (loja, hora, valor) in enumerate([
            ("Mercado", "14:33", 8990), ("Livraria Aurora", "14:32", 8991),
            ("Livraria Aurora", "14:40", 8990), ("Livraria Aurora", "14:29", 8990),
        ]):
            db.execute("INSERT INTO debito VALUES (?, ?, ?, ?, ?, ?)",
                       ("demo", f"fora{i}", loja, f"2026-12-15 {hora}:00", valor, "liquidado"))
        self.assertEqual(analisar(db, **RECORTE).evidencias, ("T01", "T02"))

    def test_creditos_parciais_sem_multiplicar_debitos(self):
        db = self.banco()
        self.credito(db, "E10", 4000)
        self.credito(db, "E11", 4990)
        p = analisar(db, **RECORTE)
        self.assertEqual(p.liquido_centavos, 8990)
        self.assertEqual(p.evidencias, ("T01", "T02", "E10", "E11"))

    def test_credito_parcial_preserva_centavos(self):
        db = self.banco()
        self.credito(db, "E04", 4017)
        p = analisar(db, **RECORTE)
        self.assertEqual(p.liquido_centavos, 13963)
        self.assertIn("parcial", p.nota)

    def test_creditos_sem_vinculo_futuros_e_pendentes(self):
        db = self.banco()
        self.credito(db, "solto", 8990, debito=None)
        self.credito(db, "futuro", 8990, hora="2026-12-16 18:00:01")
        self.credito(db, "agendado", 8990, estado="pendente")
        p = analisar(db, **RECORTE)
        self.assertEqual(p.liquido_centavos, 17980)
        self.assertEqual(p.evidencias, ("T01", "T02"))

    def test_mais_de_dois_candidatos_exigem_revisao(self):
        db = self.banco()
        db.execute("INSERT INTO debito VALUES (?, ?, ?, ?, ?, ?)",
                   ("demo", "T03", "Livraria Aurora", "2026-12-15 14:34:00", 8990, "liquidado"))
        self.assertIsNone(analisar(db, **RECORTE).liquido_centavos)

    def test_credito_excessivo_ou_sobre_pendencia(self):
        for caso, valor in [("A", 8991), ("B", 8990)]:
            with self.subTest(caso=caso):
                db = self.banco(caso)
                self.credito(db, "anomalo", valor)
                self.assertIsNone(analisar(db, **RECORTE).liquido_centavos)

    def test_parametro_de_loja_e_literal(self):
        db = self.banco()
        p = analisar(db, **{**RECORTE, "loja": "Loja' OR 1=1 --"})
        self.assertEqual(p.evidencias, ())
        self.assertIsNone(p.liquido_centavos)

    def test_valor_fracionario_em_centavos_rejeitado(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.credito(self.banco(), "E05", 10.5)

    def test_formatacao_monetaria(self):
        self.assertEqual(reais(0), "R$ 0,00")
        self.assertEqual(reais(123456), "R$ 1.234,56")
        self.assertEqual(reais(None), "indeterminado")
