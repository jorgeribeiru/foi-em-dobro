"""Quatro extratos fictícios para desenvolvimento. Nenhum dado de avaliação."""
from contextlib import closing

from .analise import Parecer, abrir_banco, analisar

MENSAGEM = ("Comprei uma vez na Livraria Aurora e apareceram duas cobranças "
            "de R$ 89,90. O que aconteceu?")
RECORTE = dict(conta="demo", loja="Livraria Aurora", valor_centavos=8990,
               inicio="2026-12-15 14:30:00", fim="2026-12-15 14:40:00",
               corte="2026-12-16 18:00:00")
CENARIOS = {"A": ("liquidado", False), "B": ("pendente", False),
            "C": ("liquidado", True), "D": (None, False)}


def preencher(db, caso):
    status, credito = CENARIOS[caso]
    db.executemany("INSERT INTO debito VALUES (?, ?, ?, ?, ?, ?)", [
        ("demo", "T01", "Livraria Aurora", "2026-12-15 14:32:00", 8990, "liquidado"),
        ("demo", "T02", "Livraria Aurora", "2026-12-15 14:33:00", 8990, status),
        ("outra", "T02", "Livraria Aurora", "2026-12-15 14:33:00", 8990, "liquidado"),
    ])
    if credito:
        db.execute("INSERT INTO estorno VALUES (?, ?, ?, ?, ?, ?)",
                   ("demo", "E03", "T02", "2026-12-16 08:00:00", 8990, "efetivado"))


def reais(centavos):
    if centavos is None:
        return "indeterminado"
    inteiro, resto = divmod(centavos, 100)
    parte_inteira = f"{inteiro:,}".replace(",", ".")
    return f"R$ {parte_inteira},{resto:02d}"


def formatar_evidencias(parecer: Parecer) -> str:
    return ", ".join(
        f"débito {e.id}" if e.tipo == "debito" else f"estorno {e.id} de {e.debito_id}"
        for e in parecer.evidencias_tipadas
    )


def main():
    print("FOI EM DOBRO? • Demonstração SQL com dados sintéticos")
    print(MENSAGEM)
    for caso in CENARIOS:
        with closing(abrir_banco()) as db:
            preencher(db, caso)
            parecer = analisar(db, **RECORTE)
        print(f"\n{caso} | Débito líquido {reais(parecer.liquido_centavos)}"
              f" | Evidências {formatar_evidencias(parecer)}")
        print(parecer.nota)
