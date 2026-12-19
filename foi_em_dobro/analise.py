"""Consultas locais e interpretação conservadora de um par de débitos."""
import sqlite3
from dataclasses import dataclass
from pathlib import Path

SQL = Path(__file__).with_name("extrato.sql").read_text(encoding="utf-8")


@dataclass(frozen=True)
class Parecer:
    estado: str
    liquido_centavos: int | None
    evidencias: tuple[str, ...]
    nota: str


def abrir_banco() -> sqlite3.Connection:
    """Cria um extrato vazio em memória. Horários locais ISO, em um mesmo fuso."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE debito (
            conta TEXT NOT NULL, id TEXT NOT NULL CHECK(length(id) > 0 AND instr(id, ',') = 0),
            loja TEXT NOT NULL, instante TEXT NOT NULL,
            valor_centavos INTEGER NOT NULL CHECK(
                typeof(valor_centavos) = 'integer' AND valor_centavos > 0
            ),
            estado TEXT CHECK(estado IN ('liquidado', 'pendente')),
            PRIMARY KEY (conta, id)
        );
        CREATE TABLE estorno (
            conta TEXT NOT NULL, id TEXT NOT NULL CHECK(length(id) > 0 AND instr(id, ',') = 0),
            debito_id TEXT, instante TEXT NOT NULL,
            valor_centavos INTEGER NOT NULL CHECK(
                typeof(valor_centavos) = 'integer' AND valor_centavos > 0
            ),
            estado TEXT NOT NULL CHECK(estado IN ('efetivado', 'pendente')),
            PRIMARY KEY (conta, id),
            FOREIGN KEY (conta, debito_id) REFERENCES debito(conta, id)
        );
    """)
    return db


def analisar(db, *, conta, loja, valor_centavos, inicio, fim, corte) -> Parecer:
    """Avalia dois candidatos no recorte. A conta é definida pela aplicação."""
    params = dict(conta=conta, loja=loja, valor_centavos=valor_centavos,
                  inicio=inicio, fim=fim, corte=corte)
    compras = db.execute(SQL, params).fetchall()
    ids = tuple(d["id"] for d in compras)
    estornos = tuple(sorted(
        codigo
        for d in compras
        for codigo in (d["estornos"] or "").split(",")
        if codigo
    ))
    evidencias = ids + estornos

    def revisar(nota):
        return Parecer("inconclusivo", None, evidencias, nota)

    if len(compras) != 2:
        return revisar(f"Candidatos encontrados — {len(compras)}. Identificar o par antes de concluir.")

    for d in compras:
        if d["devolvido"] > d["valor_centavos"] or (
            d["estado"] == "pendente" and d["devolvido"]
        ):
            return revisar("Créditos incompatíveis com o débito. Conferir os vínculos.")

    # Explicar cada registro inclusive quando o total não pode ser fechado.
    detalhes = []
    for d in compras:
        codigo = d["id"]
        if d["estado"] is None:
            detalhes.append(f"Obter o estado de {codigo} antes de fechar o valor.")
        elif d["estado"] == "pendente":
            detalhes.append(f"{codigo} está pendente. Acompanhar a confirmação.")
        elif d["devolvido"]:
            tipo = "integral" if d["liquido"] == 0 else "parcial"
            creditos = ", ".join(sorted(d["estornos"].split(",")))
            detalhes.append(f"Estorno {tipo} de {codigo} por {creditos}.")
        else:
            detalhes.append(f"{codigo} foi liquidado e permanece como débito.")

    nota = " ".join(detalhes)
    if any(d["estado"] is None for d in compras):
        return revisar(nota)

    total = sum(d["liquido"] for d in compras)
    if any(d["estado"] == "pendente" for d in compras):
        estado = "pendencia"
    elif estornos:
        estado = "estorno"
    else:
        estado = "possivel_duplicidade"
        nota = (f"{ids[0]} e {ids[1]} foram liquidados. Possível duplicidade. "
                "Conferir com a loja se houve dois pedidos.")
    return Parecer(estado, total, evidencias, nota)
