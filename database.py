"""
database.py — Esquema e acesso ao banco do Gêmeo Digital Forzy.

Dá continuidade direta à Sprint 1: mantém o mesmo banco (data/monitor.db), as
tabelas `ativos` e `medicoes` e a flag de validade (valido/observacao) que o
normalizador da Sprint 1 já preenchia. A Sprint 2 ACRESCENTA, sem refatorar:

  • campos de placa em `ativos` (preenchidos pelo OCR — novidade da Sprint 2);
  • `plantas` e `areas` para a navegação por planta baixa;
  • `placa_extracoes` (origem dos dados técnicos) e `log_auditoria`
    (rastreabilidade — a Sprint 1 já previa colunas de auditoria na §6.4).

Modelo:
    plantas 1─< areas 1─< ativos (TAG única, +placa, +area_id)
                                  1─< medicoes (valido/observacao, série temporal)
                                  1─< placa_extracoes
    log_auditoria
"""

import sqlite3
from pathlib import Path
from contextlib import contextmanager

# mesmo caminho da Sprint 1: <repo>/data/monitor.db
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "monitor.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS plantas (
    id   TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    uf   TEXT
);

CREATE TABLE IF NOT EXISTS areas (
    id        TEXT PRIMARY KEY,
    planta_id TEXT NOT NULL REFERENCES plantas(id),
    nome      TEXT NOT NULL,
    sigla     TEXT
);

-- `ativos` vem da Sprint 1; a Sprint 2 enriquece com os campos de placa e area_id
CREATE TABLE IF NOT EXISTS ativos (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    tag            TEXT UNIQUE NOT NULL,           -- identidade (ex.: MOTOR-001)
    nome           TEXT,
    tipo           TEXT,
    area_id        TEXT REFERENCES areas(id),      -- localização na planta (Sprint 2)
    -- dados técnicos extraídos da placa (OCR — Sprint 2):
    fabricante     TEXT, modelo TEXT, num_serie TEXT,
    potencia_kw    REAL, potencia_cv REAL,
    tensao_nominal REAL, corrente_nom REAL, rotacao_nom INTEGER,
    frequencia     INTEGER, fator_potencia REAL, rendimento REAL,
    isolamento     TEXT, grau_protecao TEXT,
    origem_dados   TEXT DEFAULT 'ocr_placa',
    criado_em      TEXT DEFAULT (datetime('now')),
    atualizado_em  TEXT DEFAULT (datetime('now'))
);

-- `medicoes` é a tabela da Sprint 1 (mantida igual): histórico + flag de validade
CREATE TABLE IF NOT EXISTS medicoes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ativo_id     INTEGER NOT NULL REFERENCES ativos(id),
    tag          TEXT NOT NULL,
    ts           TEXT NOT NULL,                    -- ISO 8601 (Sprint 1)
    tensao       REAL, corrente REAL, temperatura REAL,
    rotacao      INTEGER, vibracao REAL,
    valido       INTEGER DEFAULT 1,                -- 1 = dentro do range, 0 = anomalia
    observacao   TEXT,                             -- ex.: "tensao fora do range: 9999.99"
    processado_em TEXT
);
CREATE INDEX IF NOT EXISTS idx_medicoes_ativo_ts ON medicoes(ativo_id, ts);

-- novidade da Sprint 2: registro das extrações de placa recebidas do OCR
CREATE TABLE IF NOT EXISTS placa_extracoes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tag           TEXT NOT NULL,
    arquivo       TEXT, confianca REAL,
    dados_json    TEXT, status TEXT DEFAULT 'pendente',
    processado_em TEXT
);

-- rastreabilidade (RNF Sprint 2; antecipada na §6.4 da Sprint 1)
CREATE TABLE IF NOT EXISTS log_auditoria (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT DEFAULT (datetime('now')),
    usuario     TEXT DEFAULT 'rpa_associacao',
    acao        TEXT NOT NULL,
    entidade    TEXT, entidade_id TEXT, detalhes TEXT
);
"""

# Planta/áreas onde os ativos ficam (Sprint 2 define a localização; ajuste os nomes)
PLANTA = ("PL-FORZY", "Planta Industrial Forzy", "SP")
AREAS = [
    ("BMB", "Bombeamento", "BMB"),
    ("ARC", "Ar Comprimido", "ARC"),
    ("VNT", "Ventilação", "VNT"),
]


@contextmanager
def conectar():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def inicializar():
    """Cria o esquema e popula planta/áreas de referência (idempotente)."""
    with conectar() as c:
        c.executescript(SCHEMA)
        c.execute("INSERT OR IGNORE INTO plantas (id, nome, uf) VALUES (?,?,?)", PLANTA)
        for aid, nome, sigla in AREAS:
            c.execute("INSERT OR IGNORE INTO areas (id, planta_id, nome, sigla) VALUES (?,?,?,?)",
                      (aid, PLANTA[0], nome, sigla))


def registrar_auditoria(conn, acao, entidade, entidade_id, detalhes=""):
    conn.execute(
        "INSERT INTO log_auditoria (acao, entidade, entidade_id, detalhes) VALUES (?,?,?,?)",
        (acao, entidade, str(entidade_id), detalhes),
    )


if __name__ == "__main__":
    inicializar()
    print(f"Banco inicializado em {DB_PATH}")
