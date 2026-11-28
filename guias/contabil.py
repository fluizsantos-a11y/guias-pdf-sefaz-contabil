"""Geração dos lançamentos contábeis a partir das guias lidas."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from .extrator import Guia, formatar_moeda


@dataclass
class Lancamento:
    data: date | None
    debito: str
    credito: str
    valor: Decimal
    historico: str
    documento: str = ""
    arquivo: str = ""


class _Formato(dict):
    def __missing__(self, chave):  # placeholders desconhecidos ficam vazios
        return ""


def _historico(modelo: str, g: Guia, desc: str) -> str:
    texto = modelo.format_map(_Formato(
        tributo=g.tributo, tributo_desc=desc, periodo=g.periodo_referencia,
        tipo=g.tipo, documento=g.numero_documento, receita=g.codigo_receita,
        cnpj=g.cnpj, uf=g.uf,
        vencimento=g.vencimento.strftime("%d/%m/%Y") if g.vencimento else "",
    ))
    return " ".join(texto.split())


def gerar_lancamentos(
    guias: list[Guia],
    cfg: dict,
    provisao: bool = True,
    pagamento: bool = True,
    data_pagamento: date | None = None,
) -> tuple[list[Lancamento], list[str]]:
    """Devolve (lançamentos, erros).

    Provisão: D Despesa do tributo / C Tributo a recolher (valor principal)
    Pagamento: D Tributo a recolher / C Banco (principal)
               D Multa / Juros / Atualização / C Banco (acréscimos)
    ``data_pagamento`` None => usa o vencimento da guia.
    """
    contas = cfg["contas_gerais"]
    hist = cfg["historicos"]
    lancs: list[Lancamento] = []
    erros: list[str] = []

    for g in guias:
        regra = cfg["tributos"].get(g.tributo)
        if not regra:
            erros.append(f"{g.arquivo}: tributo '{g.tributo or '?'}' sem regra na configuração.")
            continue
        if not g.valor_total:
            erros.append(f"{g.arquivo}: valor total zerado.")
            continue
        desc = regra.get("descricao", g.tributo)
        doc = g.numero_documento

        if provisao and g.valor_principal:
            lancs.append(Lancamento(g.vencimento, regra["despesa"], regra["a_recolher"],
                                    g.valor_principal, _historico(hist["provisao"], g, desc), doc, g.arquivo))
        if pagamento:
            data = data_pagamento or g.vencimento
            if g.valor_principal:
                lancs.append(Lancamento(data, regra["a_recolher"], contas["banco"], g.valor_principal,
                                        _historico(hist["pagamento"], g, desc), doc, g.arquivo))
            for campo in ("multa", "juros", "atualizacao"):
                valor: Decimal = getattr(g, campo)
                if valor:
                    lancs.append(Lancamento(data, contas[campo], contas["banco"], valor,
                                            _historico(hist[campo], g, desc), doc, g.arquivo))
    return lancs, erros


def exportar_csv(lancs: list[Lancamento], caminho: str | Path) -> None:
    """CSV separado por ';', valores com vírgula decimal (padrão Excel BR)."""
    with open(caminho, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Data", "Debito", "Credito", "Valor", "Historico", "Documento", "Arquivo"])
        for l in lancs:
            w.writerow([l.data.strftime("%d/%m/%Y") if l.data else "", l.debito, l.credito,
                        formatar_moeda(l.valor), l.historico, l.documento, l.arquivo])


def exportar_txt(lancs: list[Lancamento], caminho: str | Path, cod_empresa: str = "1") -> None:
    """Layout texto genérico de importação (campos separados por '|'):
    EMPRESA|DATA|DEBITO|CREDITO|VALOR|HISTORICO|DOCUMENTO
    Adapte esta função ao layout exigido pelo seu sistema contábil."""
    with open(caminho, "w", encoding="cp1252", errors="replace") as f:
        for l in lancs:
            f.write("|".join([
                cod_empresa,
                l.data.strftime("%d/%m/%Y") if l.data else "",
                l.debito.replace(".", ""), l.credito.replace(".", ""),
                f"{l.valor:.2f}".replace(".", ","),
                l.historico[:200], l.documento,
            ]) + "\n")
