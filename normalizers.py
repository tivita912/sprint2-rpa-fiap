"""
normalizers.py — Normalização e validação.

Duas responsabilidades, ambas reaproveitando a lógica da Sprint 1:

  1. normalizar_placa(): converte os campos crus da placa (OCR — Sprint 2) em
     tipos limpos antes de gravar no cadastro. Evita input manual repetitivo.
  2. validar_leitura(): aplica os MESMOS ranges da Sprint 1 a uma medição de
     sensor, devolvendo (valido, observacao) — idêntico ao normalizador que já
     existia, agora reutilizado pelo seed/telemetria da Sprint 2.
"""

import re

# Ranges de operação válidos — TABELA DA SPRINT 1 (seção 3). Fora disso => valido=0.
RANGES_SENSORES = {
    "tensao":      (200.0, 250.0),
    "corrente":    (0.0, 20.0),
    "temperatura": (-10.0, 120.0),
    "rotacao":     (0, 3600),
    "vibracao":    (0.0, 20.0),
}


def _num(texto):
    """Extrai o primeiro número, tratando separador de milhar e vírgula decimal (pt-BR)."""
    if texto is None:
        return None
    m = re.search(r"[-+]?\d[\d.,\s]*\d|\d", str(texto))
    if not m:
        return None
    tok = m.group(0).replace(" ", "")
    if "," in tok and "." in tok:
        tok = tok.replace(".", "").replace(",", ".")
    elif "," in tok:
        tok = tok.replace(",", ".")
    elif tok.count(".") == 1:
        intp, frac = tok.split(".")
        if len(frac) == 3 and len(intp) <= 3:        # 1.780 -> 1780 (milhar)
            tok = intp + frac
    elif tok.count(".") > 1:
        tok = tok.replace(".", "")
    try:
        return float(tok)
    except ValueError:
        return None


# ---------------------------- 1) Placa (OCR) -------------------------------- #
def potencia_kw(texto):
    """'5 cv / 3,7 kW' -> 3.7 ; se só houver cv, converte (1 cv = 0,7355 kW)."""
    if not texto:
        return None
    m = re.search(r"([\d.,]+)\s*kw", str(texto), re.I)
    if m:
        return round(_num(m.group(1)), 2)
    m = re.search(r"([\d.,]+)\s*cv", str(texto), re.I)
    if m:
        return round(_num(m.group(1)) * 0.7355, 2)
    return _num(texto)


def potencia_cv(texto):
    m = re.search(r"([\d.,]+)\s*cv", str(texto or ""), re.I)
    return _num(m.group(1)) if m else None


def tensao(texto):
    """'220/380 V' -> 220.0 (menor; ligação padrão de operação, dentro do range)."""
    if not texto:
        return None
    nums = re.findall(r"\d{2,4}", str(texto).replace(".", ""))
    return float(min(map(int, nums))) if nums else None


def percentual(texto):
    v = _num(texto)
    if v is None:
        return None
    return round(v / 100, 4) if v > 1 else round(v, 4)


def inteiro(texto):
    v = _num(texto)
    return int(round(v)) if v is not None else None


def normalizar_placa(dados: dict) -> dict:
    """Dict cru do OCR -> campos prontos para o cadastro de ativos."""
    return {
        "fabricante":     (dados.get("fabricante") or "").strip().upper() or None,
        "modelo":         (dados.get("modelo") or "").strip() or None,
        "num_serie":      re.sub(r"\D", "", str(dados.get("num_serie", ""))) or None,
        "potencia_kw":    potencia_kw(dados.get("potencia")),
        "potencia_cv":    potencia_cv(dados.get("potencia")),
        "tensao_nominal": tensao(dados.get("tensao")),
        "corrente_nom":   _num(dados.get("corrente")),
        "rotacao_nom":    inteiro(dados.get("rotacao")),
        "frequencia":     inteiro(dados.get("frequencia")),
        "fator_potencia": _num(dados.get("fp")),
        "rendimento":     percentual(dados.get("rendimento")),
        "isolamento":     (dados.get("isolamento") or "").strip() or None,
        "grau_protecao":  (dados.get("protecao") or "").strip().upper() or None,
    }


# ---------------------------- 2) Leitura de sensor (Sprint 1) --------------- #
def validar_leitura(grandeza: str, valor) -> tuple[bool, str | None]:
    """Aplica os ranges da Sprint 1. Retorna (valido, observacao). Mesma regra do
    normalizador original: fora do range não é descartado, é marcado valido=0."""
    faixa = RANGES_SENSORES.get(grandeza)
    if faixa is None or valor is None:
        return True, None
    lo, hi = faixa
    if valor < lo or valor > hi:
        return False, f"{grandeza} fora do range: {valor}"
    return True, None


if __name__ == "__main__":
    exemplo = {"fabricante": "weg", "modelo": "W22 IR3 Premium", "num_serie": "108.923.457-1",
               "potencia": "5 cv / 3,7 kW", "tensao": "220/380 V", "corrente": "13,8 A",
               "rotacao": "1.730 rpm", "frequencia": "60 Hz", "fp": "0,82",
               "rendimento": "87,5 %", "isolamento": "Classe F", "protecao": "IP55"}
    from pprint import pprint
    pprint(normalizar_placa(exemplo))
    print(validar_leitura("tensao", 9999.99))
    print(validar_leitura("vibracao", 2.4))
