"""Configuração do plano de contas e regras de contabilização (config.json)."""
from __future__ import annotations

import json
from pathlib import Path

CAMINHO_PADRAO = Path(__file__).resolve().parent.parent / "config.json"

CONFIG_PADRAO: dict = {
    "empresa": {"codigo": "1", "nome": ""},
    "contas_gerais": {
        "banco": "1.1.1.02.001",
        "multa": "3.2.1.01.010",
        "juros": "3.2.1.01.011",
        "atualizacao": "3.2.1.01.012",
    },
    "historicos": {
        "provisao": "PROVISAO {tributo_desc} REF {periodo} CONF {tipo} {documento}",
        "pagamento": "PAGTO {tributo_desc} REF {periodo} CONF {tipo} {documento}",
        "multa": "MULTA S/ {tributo_desc} REF {periodo} CONF {tipo} {documento}",
        "juros": "JUROS S/ {tributo_desc} REF {periodo} CONF {tipo} {documento}",
        "atualizacao": "ATUALIZ. S/ {tributo_desc} REF {periodo} CONF {tipo} {documento}",
    },
    "tributos": {
        "ICMS": {"descricao": "ICMS", "despesa": "3.1.2.01.001", "a_recolher": "2.1.3.01.001"},
        "ICMS_ST": {"descricao": "ICMS ST", "despesa": "3.1.2.01.002", "a_recolher": "2.1.3.01.002"},
        "ICMS_DIFAL": {"descricao": "ICMS DIFAL", "despesa": "3.1.2.01.003", "a_recolher": "2.1.3.01.003"},
        "ICMS_ANTECIPACAO": {"descricao": "ICMS ANTECIPACAO", "despesa": "3.1.2.01.004", "a_recolher": "2.1.3.01.004"},
        "ICMS_IMPORTACAO": {"descricao": "ICMS IMPORTACAO", "despesa": "1.1.4.01.001", "a_recolher": "2.1.3.01.005"},
        "IPVA": {"descricao": "IPVA", "despesa": "3.2.2.01.001", "a_recolher": "2.1.3.02.001"},
        "ITCMD": {"descricao": "ITCMD", "despesa": "3.2.2.01.002", "a_recolher": "2.1.3.02.002"},
        "TAXA": {"descricao": "TAXAS ESTADUAIS", "despesa": "3.2.2.01.003", "a_recolher": "2.1.3.02.003"},
    },
    # Código de receita (somente dígitos) -> chave em "tributos".
    # Tem prioridade sobre a detecção por palavras-chave. Ajuste à sua UF.
    "receitas": {
        "100099": "ICMS_ST",
        "100129": "ICMS_ST",
        "100102": "ICMS_DIFAL",
        "100110": "ICMS_IMPORTACAO",
    },
}


def _mesclar(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in extra.items():
        out[k] = _mesclar(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def carregar(caminho: Path = CAMINHO_PADRAO) -> dict:
    if not caminho.exists():
        salvar(CONFIG_PADRAO, caminho)
        return json.loads(json.dumps(CONFIG_PADRAO))
    with open(caminho, encoding="utf-8") as f:
        return _mesclar(CONFIG_PADRAO, json.load(f))


def salvar(cfg: dict, caminho: Path = CAMINHO_PADRAO) -> None:
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
