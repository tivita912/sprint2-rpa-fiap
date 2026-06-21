"""
exportar_dados.py — Exporta o que a RPA gravou no banco para a interface.

Lê data/monitor.db (cadastro Ativo-TAG-Localização + medições com a flag valido)
e gera interface-web/dados.js no formato window.DADOS = {...}. A interface
(INTERFACE-FORZY.html) carrega esse arquivo e passa a exibir DADOS REAIS — os
mesmos que o bot de associação e o coletor produziram. Sem servidor: a interface
só lê o arquivo .js ao lado dela.

Fluxo do vídeo:
    python rpa_associacao.py   ->  cria o cadastro (RPA)
    python seed_medicoes.py    ->  popula as medições
    python exportar_dados.py   ->  gera dados.js a partir do banco
    abrir INTERFACE-FORZY.html ->  interface mostra os dados reais
"""

import json
from pathlib import Path

import database as db

# xy só para posicionar no mapa da planta (sem efeito nos dados)
XY = {"MOTOR-001": [0.30, 0.45], "MOTOR-002": [0.55, 0.35], "MOTOR-003": [0.45, 0.70]}
SAIDA = Path(__file__).resolve().parent.parent / "interface-web" / "dados.js"
N_LEITURAS = 48


def placa_display(raw: dict) -> dict:
    raw = raw or {}
    return {
        "fabricante": (raw.get("fabricante") or "").upper() or None,
        "modelo": raw.get("modelo"),
        "serie": raw.get("num_serie"),
        "potencia": raw.get("potencia"),
        "tensao": raw.get("tensao"),
        "corrente": raw.get("corrente"),
        "rotacao": raw.get("rotacao"),
        "frequencia": raw.get("frequencia"),
        "fp": raw.get("fp"),
        "rendimento": raw.get("rendimento"),
        "isolamento": raw.get("isolamento"),
        "protecao": (raw.get("protecao") or "").upper() or None,
    }


def exportar():
    with db.conectar() as c:
        planta = dict(c.execute("SELECT id, nome, uf FROM plantas LIMIT 1").fetchone())
        areas = [dict(r) for r in c.execute("SELECT id, nome, sigla FROM areas").fetchall()]

        ativos = []
        for a in c.execute("SELECT * FROM ativos ORDER BY tag").fetchall():
            a = dict(a)
            raw = c.execute(
                "SELECT dados_json FROM placa_extracoes WHERE tag=? AND status='processado' "
                "ORDER BY id DESC LIMIT 1", (a["tag"],)
            ).fetchone()
            raw = json.loads(raw["dados_json"]) if raw and raw["dados_json"] else {}

            leituras = [dict(r) for r in c.execute(
                "SELECT ts, tensao, corrente, temperatura, rotacao, vibracao, valido, observacao "
                "FROM medicoes WHERE ativo_id=? ORDER BY ts DESC LIMIT ?",
                (a["id"], N_LEITURAS)
            ).fetchall()][::-1]  # volta para ordem cronológica

            ativos.append({
                "tag": a["tag"], "nome": a["nome"], "tipo": a["tipo"], "areaId": a["area_id"],
                "sprint1": a["tag"] == "MOTOR-001",
                "xy": XY.get(a["tag"], [0.4, 0.4]),
                "placa": placa_display(raw),
                "nominal": {"tensao": a["tensao_nominal"], "corrente": a["corrente_nom"],
                            "temperatura": 70, "rotacao": a["rotacao_nom"], "vibracao": 2.2},
                "leituras": leituras,
            })

    dados = {"planta": planta, "areas": areas, "ativos": ativos}
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text("window.DADOS = " + json.dumps(dados, ensure_ascii=False) + ";",
                     encoding="utf-8")
    invalidas = sum(1 for at in ativos for r in at["leituras"] if r["valido"] == 0)
    print(f"Exportado: {len(ativos)} ativos, "
          f"{sum(len(at['leituras']) for at in ativos)} leituras "
          f"({invalidas} anomalias) -> {SAIDA}")


if __name__ == "__main__":
    exportar()
