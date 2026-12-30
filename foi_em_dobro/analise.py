"""Consultas locais e interpretação conservadora de um par de débitos."""
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Literal

SQL = Path(__file__).with_name("extrato.sql").read_text(encoding="utf-8")
FORMATO_LOCAL = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?", re.ASCII)


def _normalizar(instante: str) -> str | None:
    """NULL faz a restrição NOT NULL rejeitar instantes inválidos no SQLite."""
    if not isinstance(instante, str) or not FORMATO_LOCAL.fullmatch(instante):
        return None
    formato = "%Y-%m-%d %H:%M:%S" + (".%f" if "." in instante else "")
    try:
        valor = datetime.strptime(instante.replace("T", " "), formato)
    except ValueError:
        return None
    return valor.isoformat(sep=" ", timespec="microseconds")


def _preenchido(texto: object) -> bool:
    return isinstance(texto, str) and bool(texto.strip())


class EstadoParecer(str, Enum):
    POSSIVEL_DUPLICIDADE = "possivel_duplicidade"
    PENDENCIA = "pendencia"
    ESTORNO = "estorno"
    INCONCLUSIVO = "inconclusivo"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Debito:
    id: str
    estado: str | None
    devolvido_centavos: int
    situacao_estorno: Literal["ausente", "parcial", "integral", "incompativel"]
    tipo: Literal["debito"] = field(default="debito", init=False)


@dataclass(frozen=True)
class Estorno:
    id: str
    debito_id: str
    anterior: bool
    tipo: Literal["estorno"] = field(default="estorno", init=False)


@dataclass(frozen=True)
class Parecer:
    estado: EstadoParecer
    liquido_centavos: int | None
    evidencias_tipadas: tuple[Debito | Estorno, ...]
    nota: str

    def __post_init__(self):
        object.__setattr__(self, "estado", EstadoParecer(self.estado))
        if self.estado == EstadoParecer.INCONCLUSIVO:
            if self.liquido_centavos is not None:
                raise ValueError("Parecer inconclusivo exige total desconhecido")
        elif type(self.liquido_centavos) is not int or self.liquido_centavos < 0:
            raise ValueError("O total deve ser um inteiro não negativo em centavos")

    @property
    def evidencias(self) -> tuple[str, ...]:
        """Compatibilidade com a F01. IDs isolados podem se repetir entre tipos."""
        return tuple(e.id for e in self.evidencias_tipadas)


def abrir_banco() -> sqlite3.Connection:
    """Cria um extrato vazio em memória. Horários locais ISO, em um mesmo fuso."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.create_function("normalizar", 1, _normalizar, deterministic=True)
    db.create_function("preenchido", 1, _preenchido, deterministic=True)
    db.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE debito (
            conta TEXT NOT NULL, id TEXT NOT NULL CHECK(preenchido(id) AND instr(id, ',') = 0),
            loja TEXT NOT NULL, instante TEXT NOT NULL,
            instante_local TEXT AS (normalizar(instante)) STORED NOT NULL,
            valor_centavos INTEGER NOT NULL CHECK(
                typeof(valor_centavos) = 'integer' AND valor_centavos > 0
            ),
            estado TEXT CHECK(estado IN ('liquidado', 'pendente')),
            PRIMARY KEY (conta, id)
        );
        CREATE TABLE estorno (
            conta TEXT NOT NULL, id TEXT NOT NULL CHECK(preenchido(id) AND instr(id, ',') = 0),
            debito_id TEXT, instante TEXT NOT NULL,
            instante_local TEXT AS (normalizar(instante)) STORED NOT NULL,
            valor_centavos INTEGER NOT NULL CHECK(
                typeof(valor_centavos) = 'integer' AND valor_centavos > 0
            ),
            estado TEXT NOT NULL CHECK(estado IN ('efetivado', 'pendente')),
            PRIMARY KEY (conta, id),
            FOREIGN KEY (conta, debito_id) REFERENCES debito(conta, id)
        );
    """)
    return db


def _parametros(conta, loja, valor_centavos, inicio, fim, corte):
    for nome, texto in (("conta", conta), ("loja", loja)):
        if not _preenchido(texto):
            raise ValueError(f"{nome} deve ser um texto preenchido")
    if type(valor_centavos) is not int or valor_centavos <= 0:
        raise ValueError("valor_centavos deve ser um inteiro positivo")
    params = dict(conta=conta, loja=loja, valor_centavos=valor_centavos)
    for nome, valor in (("inicio", inicio), ("fim", fim), ("corte", corte)):
        instante = _normalizar(valor)
        if instante is None:
            raise ValueError(f"Instante inválido em {nome}")
        params[nome] = instante
    if params["inicio"] >= params["fim"] or params["corte"] < params["inicio"]:
        raise ValueError("É necessário inicio < fim e corte >= inicio")
    return params


def _evidencias(compras: list[sqlite3.Row]) -> tuple[list[Debito], list[Estorno]]:
    debitos, estornos = [], []
    for d in compras:
        anteriores = set(d["anteriores"].split(",")) if d["anteriores"] else set()
        if d["estornos"]:
            for codigo in d["estornos"].split(","):
                estornos.append(Estorno(codigo, d["id"], codigo in anteriores))

        valor = d["devolvido"]
        if anteriores or valor > d["valor_centavos"] or (valor and d["estado"] == "pendente"):
            situacao = "incompativel"
        elif not valor:
            situacao = "ausente"
        elif valor == d["valor_centavos"]:
            situacao = "integral"
        else:
            situacao = "parcial"
        debitos.append(Debito(d["id"], d["estado"], valor, situacao))
    estornos.sort(key=lambda e: e.id)
    return debitos, estornos


def _explicar(d: Debito, estornos: list[Estorno], valor_centavos: int) -> str:
    vinculados = [e for e in estornos if e.debito_id == d.id]
    anteriores = [e.id for e in vinculados if e.anterior]
    creditos = ", ".join(f"estorno {e.id}" for e in vinculados if not e.anterior)
    notas = []
    if d.estado is None:
        notas.append(f"Obter o estado de {d.id} (débito) antes de fechar o valor.")
    elif d.estado == "pendente":
        ressalva = ", mas já há crédito efetivado" if vinculados else ""
        notas.append(f"O débito {d.id} está pendente{ressalva}.")
    elif not vinculados:
        notas.append(f"O débito {d.id} foi liquidado e segue sem estorno.")

    if len(anteriores) == 1:
        notas.append(f"O estorno {anteriores[0]} é anterior ao débito {d.id}.")
    elif anteriores:
        notas.append(f"Os estornos {', '.join(anteriores)} são anteriores ao débito {d.id}.")

    if d.devolvido_centavos > valor_centavos:
        notas.append(f"O total dos créditos ({creditos}) excede o valor do débito {d.id}.")
    elif creditos:
        if d.estado == "liquidado" and not anteriores:
            notas.append(f"Devolução {d.situacao_estorno} do débito {d.id} por {creditos}.")
        else:
            notas.append(f"Créditos vinculados ao débito {d.id} ({creditos}).")
    return " ".join(notas)


def analisar(db, *, conta, loja, valor_centavos, inicio, fim, corte) -> Parecer:
    """Avalia dois candidatos no recorte. A conta é definida pela aplicação."""
    params = _parametros(conta, loja, valor_centavos, inicio, fim, corte)
    compras = db.execute(SQL, params).fetchall()
    debitos, estornos = _evidencias(compras)
    evidencias = (*debitos, *estornos)

    def revisar(nota):
        return Parecer(EstadoParecer.INCONCLUSIVO, None, evidencias, nota)

    if len(compras) != 2:
        return revisar(f"Candidatos encontrados — {len(compras)}. Identificar o par antes de concluir.")

    # A consulta seleciona apenas débitos com o valor exato do recorte.
    nota = " ".join(_explicar(d, estornos, valor_centavos) for d in debitos)
    pendencia = any(d.estado == "pendente" for d in debitos)
    inconsistencia = any(d.situacao_estorno == "incompativel" for d in debitos)
    if pendencia:
        nota += " Acompanhar a confirmação."
    if inconsistencia:
        nota += " Conferir os vínculos."
    if inconsistencia or any(d.estado is None for d in debitos):
        return revisar(nota)

    total = sum(d["liquido"] for d in compras)
    if pendencia:
        estado = EstadoParecer.PENDENCIA
    elif estornos:
        estado = EstadoParecer.ESTORNO
    else:
        estado = EstadoParecer.POSSIVEL_DUPLICIDADE
        nota = (f"{debitos[0].id} e {debitos[1].id} foram liquidados. Possível duplicidade. "
                "Conferir com a loja se houve dois pedidos.")
    return Parecer(estado, total, evidencias, nota)
