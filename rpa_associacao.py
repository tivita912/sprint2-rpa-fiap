"""
rpa_associacao.py — Automação central da Sprint 2 (continuação do bot da Sprint 1).

Enquanto a Sprint 1 automatizou a COLETA de medições, a Sprint 2 automatiza a
ASSOCIAÇÃO Ativo–TAG–Localização a partir da placa do motor. Para cada extração
de placa (JSON do OCR) o bot:
  1. normaliza os campos da plaqueta;
  2. faz UPSERT do ativo pela TAG (idempotente — não duplica);
  3. vincula o ativo à sua localização (área) na planta;
  4. registra a extração como processada e grava trilha de auditoria.

Mantém o estilo da Sprint 1: logging em logs/execucao.log (timestamp/nível),
agendamento com a biblioteca `schedule` e robustez (um ciclo que falha não
derruba o bot).

Uso:
    python rpa_associacao.py            # processa as placas em inbox_placas/
    python rpa_associacao.py --watch    # bot contínuo (agendado, como na Sprint 1)
"""

import argparse
import json
import logging
import time
from datetime import datetime
from pathlib import Path

import database as db
import normalizers as nz

BASE = Path(__file__).resolve().parent
INBOX = BASE / "inbox_placas"
PROCESSADOS = BASE / "processados"
LOG_DIR = BASE.parent / "logs"

LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.FileHandler(LOG_DIR / "execucao.log", encoding="utf-8"),
              logging.StreamHandler()],
)
log = logging.getLogger("rpa_associacao")


def upsert_ativo(conn, payload: dict) -> tuple[int, bool]:
    tag = payload["tag"].strip().upper()
    p = nz.normalizar_placa(payload.get("placa", {}))
    foi_criado = conn.execute("SELECT 1 FROM ativos WHERE tag=?", (tag,)).fetchone() is None

    conn.execute(
        """
        INSERT INTO ativos
            (tag, nome, tipo, area_id, fabricante, modelo, num_serie, potencia_kw,
             potencia_cv, tensao_nominal, corrente_nom, rotacao_nom, frequencia,
             fator_potencia, rendimento, isolamento, grau_protecao, origem_dados, atualizado_em)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'ocr_placa', datetime('now'))
        ON CONFLICT(tag) DO UPDATE SET
            nome=excluded.nome, tipo=excluded.tipo, area_id=excluded.area_id,
            fabricante=excluded.fabricante, modelo=excluded.modelo, num_serie=excluded.num_serie,
            potencia_kw=excluded.potencia_kw, potencia_cv=excluded.potencia_cv,
            tensao_nominal=excluded.tensao_nominal, corrente_nom=excluded.corrente_nom,
            rotacao_nom=excluded.rotacao_nom, frequencia=excluded.frequencia,
            fator_potencia=excluded.fator_potencia, rendimento=excluded.rendimento,
            isolamento=excluded.isolamento, grau_protecao=excluded.grau_protecao,
            atualizado_em=datetime('now')
        """,
        (tag, payload.get("nome"), payload.get("tipo"), payload.get("area_id"),
         p["fabricante"], p["modelo"], p["num_serie"], p["potencia_kw"], p["potencia_cv"],
         p["tensao_nominal"], p["corrente_nom"], p["rotacao_nom"], p["frequencia"],
         p["fator_potencia"], p["rendimento"], p["isolamento"], p["grau_protecao"]),
    )
    ativo_id = conn.execute("SELECT id FROM ativos WHERE tag=?", (tag,)).fetchone()["id"]
    db.registrar_auditoria(conn, "ativo.criado" if foi_criado else "ativo.atualizado",
                           "ativos", ativo_id, f"TAG {tag} <- placa OCR (conf={payload.get('confianca')})")
    if payload.get("area_id"):
        db.registrar_auditoria(conn, "tag.vinculada", "ativos", ativo_id,
                               f"{tag} vinculada à área {payload['area_id']}")
    return ativo_id, foi_criado


def processar_extracao(conn, arquivo: Path) -> dict:
    payload = json.loads(arquivo.read_text(encoding="utf-8"))
    tag = payload["tag"].strip().upper()
    conn.execute(
        "INSERT INTO placa_extracoes (tag, arquivo, confianca, dados_json, status) VALUES (?,?,?,?, 'pendente')",
        (tag, arquivo.name, payload.get("confianca"),
         json.dumps(payload.get("placa", {}), ensure_ascii=False)),
    )
    try:
        ativo_id, criado = upsert_ativo(conn, payload)
        conn.execute("UPDATE placa_extracoes SET status='processado', processado_em=? WHERE arquivo=?",
                     (datetime.now().isoformat(timespec="seconds"), arquivo.name))
        return {"tag": tag, "ativo_id": ativo_id, "criado": criado, "status": "processado"}
    except Exception as e:
        conn.execute("UPDATE placa_extracoes SET status='erro' WHERE arquivo=?", (arquivo.name,))
        db.registrar_auditoria(conn, "extracao.erro", "placa_extracoes", tag, str(e))
        return {"tag": tag, "status": "erro", "erro": str(e)}


def rodar_lote() -> list[dict]:
    """Um ciclo do bot: processa tudo que está na inbox. Captura erros (não derruba)."""
    try:
        db.inicializar()
        PROCESSADOS.mkdir(exist_ok=True)
        arquivos = sorted(INBOX.glob("*.json")) if INBOX.exists() else []
        if not arquivos:
            log.info("Nenhuma extração nova em inbox_placas/.")
            return []
        log.info("Iniciando ciclo de associação")
        resultados = []
        with db.conectar() as conn:
            for arq in arquivos:
                r = processar_extracao(conn, arq)
                resultados.append(r)
                if r["status"] == "processado":
                    estado = "criado" if r["criado"] else "atualizado"
                    log.info(f"{r['tag']}: ativo {estado} e vinculado à localização")
                    arq.replace(PROCESSADOS / arq.name)
                else:
                    log.error(f"{r['tag']}: falha na associação — {r.get('erro')}")
        log.info(f"Ciclo finalizado: {len(resultados)} extração(ões) processada(s)")
        return resultados
    except Exception as e:  # robustez (Sprint 1 §6.5): o bot não para
        log.error(f"Ciclo falhou, bot segue ativo: {e}")
        return []


def rodar_watch(intervalo=10):
    """Bot contínuo. Usa `schedule` (estilo Sprint 1) se instalado; senão, polling."""
    INBOX.mkdir(exist_ok=True)
    log.info(f"Bot de associação ativo. Observando {INBOX}/ a cada {intervalo}s. Ctrl+C para parar.")
    try:
        import schedule  # mesma lib da Sprint 1 (requirements.txt)
        schedule.every(intervalo).seconds.do(rodar_lote)
        while True:
            schedule.run_pending()
            time.sleep(1)
    except ImportError:
        while True:
            rodar_lote()
            time.sleep(intervalo)
    except KeyboardInterrupt:
        log.info("Bot encerrado.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="RPA de associação Ativo–TAG–Localização (Sprint 2)")
    ap.add_argument("--watch", action="store_true", help="modo contínuo (agendado)")
    args = ap.parse_args()
    rodar_watch() if args.watch else rodar_lote()
