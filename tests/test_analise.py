import re
import sqlite3
import unittest
from contextlib import redirect_stdout
from io import StringIO

from foi_em_dobro import analise, demo
from foi_em_dobro.analise import Parecer, abrir_banco, analisar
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

    def test_anterior_com_credito_valido_independe_do_separador(self):
        for sep in (" ", "T"):
            with self.subTest(sep=sep):
                db = self.banco()
                self.credito(db, "E00", 4000, hora=f"2026-12-15{sep}13:00:00")
                self.credito(db, "E03", 4990, hora="2026-12-16 08:00:00")
                p = analisar(db, **RECORTE)
                self.assertEqual((p.estado, p.liquido_centavos), ("inconclusivo", None))
                self.assertEqual(p.evidencias, ("T01", "T02", "E00", "E03"))
                self.assertRegex(p.nota, "E00.*anterior.*T02")
                self.assertIn("E03", p.nota)
                _, t02, e00, e03 = p.evidencias_tipadas
                self.assertEqual((t02.situacao_estorno, t02.devolvido_centavos),
                                 ("incompativel", 4990))
                self.assertEqual((e00.debito_id, e00.anterior), ("T02", True))
                self.assertEqual((e03.debito_id, e03.anterior), ("T02", False))

    def test_anterior_isolado_exige_revisao(self):
        db = self.banco()
        self.credito(db, "antes", 8990, hora="2026-12-15 14:32:59.999999")
        p = analisar(db, **RECORTE)
        self.assertEqual((p.estado, p.liquido_centavos), ("inconclusivo", None))
        self.assertIn("antes", p.evidencias)
        self.assertIn("Conferir", p.nota)

    def test_anterior_preserva_estado_e_acao_do_debito(self):
        for caso, orientacao in [("D", r"Obter.*estado de T02"), ("B", r"T02.*pendente.*Acompanhar")]:
            with self.subTest(caso=caso):
                db = self.banco(caso)
                self.credito(db, "E00", 4000, hora="2026-12-15 13:00:00")
                p = analisar(db, **RECORTE)
                self.assertEqual((p.estado, p.liquido_centavos), ("inconclusivo", None))
                self.assertRegex(p.nota, "E00.*anterior.*T02")
                self.assertRegex(p.nota, orientacao)
                self.assertIn("Conferir", p.nota)

    def test_anterior_e_excesso_na_mesma_compra(self):
        for caso in ("A", "B", "D"):
            with self.subTest(caso=caso):
                db = self.banco(caso)
                self.credito(db, "E00", 4000, hora="2026-12-15 13:00:00")
                self.credito(db, "E03", 8991)
                p = analisar(db, **RECORTE)
                self.assertEqual((p.estado, p.liquido_centavos), ("inconclusivo", None))
                self.assertEqual(p.evidencias, ("T01", "T02", "E00", "E03"))
                self.assertEqual(p.evidencias_tipadas[1].devolvido_centavos, 8991)
                self.assertRegex(p.nota, "E00.*anterior.*T02")
                self.assertRegex(p.nota, "E03.*excede.*T02")
                self.assertEqual(p.nota.count("Conferir"), 1)
                if caso == "B":
                    self.assertRegex(p.nota, "T02.*pendente.*Acompanhar")
                if caso == "D":
                    self.assertRegex(p.nota, "Obter.*estado de T02")

    def test_excesso_considera_so_a_soma_dos_estornos_nao_anteriores(self):
        db = self.banco()
        self.credito(db, "E00", 1, hora="2026-12-15 13:00:00")
        self.credito(db, "E03", 8990)
        self.assertNotIn("excede", analisar(db, **RECORTE).nota)
        self.credito(db, "E04", 1)
        self.assertRegex(analisar(db, **RECORTE).nota, "E03.*E04.*excede.*T02")

    def test_inconsistencias_nos_dois_debitos_sem_repetir_orientacao(self):
        db = self.banco()
        self.credito(db, "E01", 1, debito="T01", hora="2026-12-15 13:00:00")
        self.credito(db, "E02", 1, hora="2026-12-15 13:00:00")
        p = analisar(db, **RECORTE)
        self.assertRegex(p.nota, "E01.*anterior.*T01")
        self.assertRegex(p.nota, "E02.*anterior.*T02")
        self.assertEqual(p.nota.count("Conferir"), 1)
        self.assertNotIn("sem estorno", p.nota)

    def test_estorno_no_instante_da_compra(self):
        db = self.banco()
        db.execute("UPDATE debito SET instante='2026-12-15T14:33:00.1' WHERE id='T02'")
        self.credito(db, "E01", 8990, hora="2026-12-15 14:33:00.100000")
        p = analisar(db, **RECORTE)
        self.assertEqual((p.estado, p.liquido_centavos), ("estorno", 8990))

    def test_formatos_equivalentes_no_cenario_c(self):
        for sep, outro in [("T", " "), (" ", "T")]:
            with self.subTest(sep=sep):
                db = self.banco("C")
                db.execute("UPDATE estorno SET instante=?", (f"2026-12-16{sep}08:00:00.00",))
                db.execute("UPDATE debito SET instante=? WHERE id='T02'",
                           (f"2026-12-15{sep}14:33:00.12345",))
                p = analisar(db, **{**RECORTE, "inicio": f"2026-12-15{outro}14:32:00",
                                    "fim": f"2026-12-15{outro}14:33:00.123451",
                                    "corte": f"2026-12-16{outro}08:00:00"})
                self.assertEqual((p.estado, p.liquido_centavos), ("estorno", 8990))

    def test_limites_da_janela_e_corte_interno(self):
        db = self.banco()
        janela = {**RECORTE, "inicio": "2026-12-15T14:32:00.0000",
                  "fim": "2026-12-15T14:33:00", "corte": "2026-12-15 14:33:00"}
        self.assertEqual(analisar(db, **janela).evidencias, ("T01",))
        janela["fim"] = RECORTE["fim"]
        self.assertEqual(analisar(db, **janela).liquido_centavos, 17980)
        janela["corte"] = janela["inicio"]
        self.assertEqual(analisar(db, **janela).evidencias, ("T01",))

    def test_corte_inclusivo_com_microssegundos(self):
        db = self.banco()
        self.credito(db, "limite", 8990, hora="2026-12-16T18:00:00.000")
        self.credito(db, "depois", 1, hora="2026-12-16 18:00:00.000001")
        p = analisar(db, **RECORTE)
        self.assertEqual(p.liquido_centavos, 8990)
        self.assertEqual(p.evidencias, ("T01", "T02", "limite"))

    def test_parametros_invalidos(self):
        db = self.banco()
        for campo, valores in {
            "conta": [" ", None], "loja": ["", "\t"],
            "valor_centavos": [0, -1, True, False, 8990.0, "8990", None],
            "inicio": [RECORTE["fim"], RECORTE["corte"], "2026-12-15"],
            "fim": ["2026-12-15 14:40:77", None],
            "corte": ["zzz", "2026-12-15 14:29:59.999999"],
        }.items():
            for valor in valores:
                with self.subTest(campo=campo, valor=valor), self.assertRaises(ValueError):
                    analisar(db, **{**RECORTE, campo: valor})

    def test_instantes_invalidos_em_consulta_insert_e_update(self):
        for hora in ("2026-02-29 10:00:00", "2026-12-15 14:33:77", "2026-12-15T14:33",
                     "2026-12-15 14:33:00.1234567", "2026-12-15T14:33:00Z",
                     "2026-12-15 14:33:00-03:00", "2026-12-15 14:33:00."):
            db = self.banco("C")
            with self.subTest(hora=hora), self.assertRaises(ValueError):
                analisar(db, **{**RECORTE, "corte": hora})
            for sql in (
                "INSERT INTO debito VALUES ('demo','X','Loja',?,1,'liquidado')",
                "INSERT INTO estorno VALUES ('demo','Y','T01',?,1,'efetivado')",
                "UPDATE debito SET instante=?",
                "UPDATE estorno SET instante=?",
            ):
                with self.subTest(hora=hora, sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql, (hora,))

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
                p = analisar(db, **RECORTE)
                self.assertIsNone(p.liquido_centavos)
                self.assertEqual(p.estado, "inconclusivo")
                self.assertEqual(p.evidencias_tipadas[1].situacao_estorno, "incompativel")

    def test_colisao_de_ids_e_ordem_de_insercao(self):
        resultados = []
        for ordem in [("T01", "outro"), ("outro", "T01")]:
            db = self.banco()
            for codigo in ordem:
                self.credito(db, codigo, 100)
            self.credito(db, "T01", 8990, conta="outra", hora="2026-12-15 13:00:00")
            resultados.append(analisar(db, **RECORTE))
        p, inverso = resultados
        self.assertEqual(p, inverso)
        self.assertEqual((p.estado, p.liquido_centavos), ("estorno", 17780))
        self.assertIn("débito T01", p.nota)
        self.assertIn("estorno T01", p.nota)
        self.assertEqual([(e.tipo, e.id) for e in p.evidencias_tipadas],
                         [("debito", "T01"), ("debito", "T02"),
                          ("estorno", "T01"), ("estorno", "outro")])
        self.assertEqual(p.evidencias_tipadas[2].debito_id, "T02")
        self.assertEqual(p.evidencias, ("T01", "T02", "T01", "outro"))
        texto = demo.formatar_evidencias(p)
        self.assertIn("débito T01", texto)
        self.assertIn("estorno T01 de T02", texto)

    def test_ids_invalidos_em_ambas_as_tabelas(self):
        for codigo in ("", "   ", "\t", "A,B"):
            db = self.banco("C")
            for sql in ("UPDATE debito SET id=? WHERE id='T01'", "UPDATE estorno SET id=?"):
                with self.subTest(sql=sql, codigo=codigo), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql, (codigo,))

    def test_colisao_em_credito_incompativel(self):
        db = self.banco()
        self.credito(db, "T01", 8991)
        p = analisar(db, **RECORTE)
        self.assertEqual(p.estado, "inconclusivo")
        self.assertIn("débito T01", p.nota)
        self.assertIn("estorno T01", p.nota)
        self.assertIn("débito T02", p.nota)

    def test_construcao_do_parecer(self):
        for estado, total in [("desconhecido", None), ("inconclusivo", 0), ("estorno", None)]:
            with self.subTest(estado=estado), self.assertRaises(ValueError):
                Parecer(estado, total, (), "teste")
        for caso, estado in zip("ABCD", ("possivel_duplicidade", "pendencia", "estorno",
                                         "inconclusivo")):
            p = analisar(self.banco(caso), **RECORTE)
            self.assertIsInstance(p.estado, analise.EstadoParecer)
            self.assertEqual(str(p.estado), estado)

    def test_situacao_por_debito_apos_agregar(self):
        for valores, situacao, total in [
            ([1], "parcial", 17979), ([4017], "parcial", 13963),
            ([4017, 4973], "integral", 8990),
        ]:
            with self.subTest(valores=valores):
                db = self.banco()
                for i, valor in enumerate(valores):
                    self.credito(db, str(i), valor)
                p = analisar(db, **RECORTE)
                t01, t02 = p.evidencias_tipadas[:2]
                self.assertEqual((p.estado, p.liquido_centavos), ("estorno", total))
                self.assertEqual(t01.situacao_estorno, "ausente")
                self.assertEqual(t02.situacao_estorno, situacao)
                self.assertIn(situacao, p.nota)

    def test_integral_e_parcial_em_debitos_distintos(self):
        db = self.banco("C")
        self.credito(db, "E04", 4017, debito="T01")
        p = analisar(db, **RECORTE)
        self.assertEqual((p.estado, p.liquido_centavos), ("estorno", 4973))
        t01, t02, e03, e04 = p.evidencias_tipadas
        self.assertEqual((t01.situacao_estorno, t02.situacao_estorno), ("parcial", "integral"))
        self.assertEqual((e03.debito_id, e04.debito_id), ("T02", "T01"))

    def test_pendencia_ou_desconhecido_com_estorno_parcial(self):
        for caso, estado, total, acao in [
            ("B", "pendencia", 4973, "Acompanhar"), ("D", "inconclusivo", None, "Obter"),
        ]:
            with self.subTest(caso=caso):
                db = self.banco(caso)
                self.credito(db, "E04", 4017, debito="T01")
                p = analisar(db, **RECORTE)
                self.assertEqual((p.estado, p.liquido_centavos), (estado, total))
                self.assertEqual(p.evidencias_tipadas[0].situacao_estorno, "parcial")
                self.assertIn(acao, p.nota)
                self.assertIn("parcial", p.nota)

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

    def test_demonstracao_dos_quatro_extratos(self):
        saida = StringIO()
        with redirect_stdout(saida):
            demo.main()
        abertura, *blocos = re.split(r"(?m)^(?=[A-Z]\b.*Débito líquido)", saida.getvalue())
        self.assertRegex(abertura, r"Comprei uma vez na Livraria Aurora.*duas cobranças "
                                   r"de R\$ 89,90\W+O que aconteceu")

        par = ["débito", "t01", "débito", "t02"]
        esperados = [
            ("A", "R$ 179,80", par, ("possível duplicidade", "conferir", "loja", "pedidos")),
            ("B", "R$ 89,90", par, ("pendente", "acompanhar", "confirmação")),
            ("C", "R$ 89,90", par + ["estorno", "e03", "t02"], ("integral", "e03")),
            ("D", "indeterminado", par, ("obter", "estado")),
        ]
        self.assertEqual(len(blocos), len(esperados))
        for bloco, (caso, valor, evidencias, termos) in zip(blocos, esperados):
            with self.subTest(caso=caso):
                cabecalho, _, nota = bloco.partition("\n")
                self.assertEqual(cabecalho[0], caso)
                self.assertEqual(re.findall(r"R\$ \d+,\d{2}\b|indeterminado", cabecalho), [valor])
                registros = cabecalho.partition("Evidências")[2].casefold()
                itens = [item for item in re.findall(r"\w+", registros) if item != "de"]
                self.assertEqual(itens, evidencias)
                self.assertTrue(nota.strip(), f"Falta a nota do cenário {caso}")
                self.assertRegex(nota.casefold(), r"\bliquidados?\b")
                for termo in ("t01", "t02", *termos):
                    self.assertIn(termo, nota.casefold())
