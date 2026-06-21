"""
seed_medicoes.py — Popula a tabela `medicoes` (a mesma da Sprint 1) com 24 h de
histórico para os ativos cadastrados, para alimentar os dashboards temporais.

Reproduz dois comportamentos da Sprint 1:
  • a cada 20 leituras, injeta um valor anômalo de propósito (ex.: tensão 9999.99);
  • cada leitura passa por normalizers.validar_leitura() e é gravada com a flag
    `valido` (0/1) e `observacao` — anomalias NÃO são descartadas, ficam no histórico.

No ambiente real esta tabela é alimentada pelo bot coletor da Sprint 1.
"""

import random
from datetime import datetime, timedelta

import database as db
import normalizers as nz

# Perfis nominais (dentro dos ranges da Sprint 1; todos 220 V, corrente < 20 A)
PERFIS = {
    "MOTOR-001": dict(tensao=220, corrente=13.8, temperatura=70, rotacao=1730, vibracao=2.2, drift=0),
    "MOTOR-002": dict(tensao=221, corrente=11.2, temperatura=66, rotacao=1735, vibracao=2.0, drift=0),
    "MOTOR-003": dict(tensao=219, corrente=8.8,  temperatura=68, rotacao=1740, vibracao=2.4, drift=1),
}
N_PONTOS, PASSO_MIN = 48, 30
ANOMALIAS = [("tensao", 9999.99), ("temperatura", -50.0), ("vibracao", 98.7), ("corrente", 31.5)]


def _leitura(p, t):
    drift = p["drift"] * t
    return {
        "tensao": round(p["tensao"] + random.uniform(-4, 4), 1),
        "corrente": round(p["corrente"] + random.uniform(-1.2, 1.2) + drift * 2, 1),
        "temperatura": round(p["temperatura"] - 4 + drift * 26 + random.uniform(0, 4), 1),
        "rotacao": int(p["rotacao"] + random.uniform(-6, 6)),
        "vibracao": round(max(0.4, p["vibracao"] - 0.4 + drift * 5.2 + random.uniform(0, 0.6)), 2),
    }


def gerar():
    db.inicializar()
    with db.conectar() as conn:
        ativos = {r["tag"]: r["id"] for r in conn.execute("SELECT tag, id FROM ativos").fetchall()}
        if not ativos:
            print("Nenhum ativo cadastrado — rode rpa_associacao.py primeiro.")
            return
        total, invalidas = 0, 0
        for tag, ativo_id in ativos.items():
            p = PERFIS.get(tag)
            if not p:
                continue
            conn.execute("DELETE FROM medicoes WHERE ativo_id=?", (ativo_id,))
            for i in range(N_PONTOS):
                t = i / (N_PONTOS - 1)
                ts = (datetime.now() - timedelta(minutes=(N_PONTOS - 1 - i) * PASSO_MIN)).isoformat(timespec="seconds")
                leitura = _leitura(p, t)
                # a cada 20 leituras, injeta anomalia (igual ao simulador da Sprint 1)
                if (i + 1) % 20 == 0:
                    g, v = ANOMALIAS[(i // 20) % len(ANOMALIAS)]
                    leitura[g] = v
                # valida cada grandeza contra os ranges da Sprint 1
                valido, obs = True, None
                for g, v in leitura.items():
                    ok, o = nz.validar_leitura(g, v)
                    if not ok:
                        valido, obs = False, o
                        break
                invalidas += 0 if valido else 1
                conn.execute(
                    "INSERT INTO medicoes (ativo_id, tag, ts, tensao, corrente, temperatura, rotacao, "
                    "vibracao, valido, observacao, processado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (ativo_id, tag, ts, leitura["tensao"], leitura["corrente"], leitura["temperatura"],
                     leitura["rotacao"], leitura["vibracao"], 1 if valido else 0, obs,
                     datetime.now().isoformat(timespec="seconds")),
                )
                total += 1
        print(f"{total} medições geradas para {len(ativos)} ativos "
              f"({invalidas} marcadas como inválidas / anomalias).")


if __name__ == "__main__":
    gerar()
