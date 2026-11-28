"""Leitura de guias de pagamento da SEFAZ (DAE, DARE, GNRE, DAR...) via regex.

O texto é extraído do PDF com pypdf e os campos são localizados por uma
lista de padrões por campo — o primeiro padrão que casar vence. Para adaptar
a um novo layout de guia, basta acrescentar padrões em ``PADROES``.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

# ---------------------------------------------------------------------------
# Blocos de regex reutilizáveis
# ---------------------------------------------------------------------------
VALOR = r"(?:R\$\s*)?(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})"
DATA = r"(\d{2}/\d{2}/\d{4})"
PERIODO = r"(\d{2}/\d{4}|\d{2}/\d{2}/\d{4})"
CNPJ = r"(\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2})"
CPF = r"(\d{3}\.?\d{3}\.?\d{3}-?\d{2})"
SEP = r"(?:[\s:.\-=]|\(R\$\))*"  # separador rótulo/valor (inclui quebra de linha e "(R$)")

PADROES: dict[str, list[str]] = {
    "cnpj": [
        rf"CNPJ(?:/CPF)?{SEP}{CNPJ}",
        rf"\b{CNPJ}\b",
    ],
    "cpf": [rf"CPF{SEP}{CPF}"],
    "inscricao_estadual": [
        r"INSCRI[CÇ][AÃ]O\s+ESTADUAL[\s:.\-]*([\d.\-/]{5,20})",
        r"\bI\.?E\.?[\s:.\-]+([\d.\-/]{5,20})",
        r"\bCAD(?:ASTRO)?\.?\s*ICMS[\s:.\-]*([\d.\-/]{5,20})",
    ],
    "razao_social": [
        r"(?:RAZ[AÃ]O\s+SOCIAL|NOME\s*/\s*RAZ[AÃ]O\s+SOCIAL|CONTRIBUINTE|NOME)[\s:]*\n?\s*([A-Z0-9][^\n]{3,80})",
    ],
    "codigo_receita": [
        r"C[OÓ]D(?:IGO)?\.?\s*(?:DA\s+)?RECEITA[\s:.\-]*(\d{3,7}(?:-\d)?)",
        r"RECEITA[\s:.\-]*(\d{3,7}(?:-\d)?)",
    ],
    "periodo_referencia": [
        rf"PER[IÍ]ODO\s+(?:DE\s+)?REFER[EÊ]NCIA{SEP}{PERIODO}",
        rf"REFER[EÊ]NCIA{SEP}{PERIODO}",
        rf"M[EÊ]S\s*/\s*ANO(?:\s+DE\s+REFER[EÊ]NCIA)?{SEP}{PERIODO}",
        rf"COMPET[EÊ]NCIA{SEP}{PERIODO}",
        rf"PER[IÍ]ODO\s+DE\s+APURA[CÇ][AÃ]O{SEP}{PERIODO}",
    ],
    "vencimento": [
        rf"(?:DATA\s+DE\s+)?VENCIMENTO{SEP}{DATA}",
        rf"VENC(?:TO)?\.?{SEP}{DATA}",
        rf"PAG[AÁ]VEL\s+AT[EÉ]{SEP}{DATA}",
        rf"VALIDADE(?:\s+DO\s+C[AÁ]LCULO)?{SEP}{DATA}",
    ],
    "numero_documento": [
        r"N(?:[UÚ]MERO|[º°O]|\.)\s*(?:DO\s+)?(?:DOCUMENTO|DAE|DARE|GUIA|CONTROLE)[\s:.\-]*([\d./\-]{4,30})",
        r"(?:NOSSO\s+N[UÚ]MERO|N[UÚ]MERO\s+DE\s+CONTROLE)[\s:.\-]*([\d./\-]{4,30})",
        r"DOCUMENTO\s+DE\s+ORIGEM[\s:.\-]*([\d./\-]{4,30})",
    ],
    "valor_principal": [
        rf"(?:VALOR\s+)?PRINCIPAL{SEP}{VALOR}",
        rf"VALOR\s+(?:DO\s+)?(?:ICMS|IMPOSTO|TRIBUTO){SEP}{VALOR}",
        rf"VALOR\s+ORIGINAL{SEP}{VALOR}",
    ],
    "multa": [
        rf"(?:VALOR\s+(?:DA\s+)?)?MULTA(?:\s+DE\s+MORA)?{SEP}{VALOR}",
    ],
    "juros": [
        rf"(?:VALOR\s+(?:DOS\s+)?)?JUROS(?:\s+DE\s+MORA)?{SEP}{VALOR}",
    ],
    "atualizacao": [
        rf"(?:ATUALIZA[CÇ][AÃ]O\s+MONET[AÁ]RIA|CORRE[CÇ][AÃ]O\s+MONET[AÁ]RIA|ACR[EÉ]SCIMOS?){SEP}{VALOR}",
    ],
    "valor_total": [
        rf"(?:VALOR\s+)?TOTAL(?:\s+A\s+(?:RECOLHER|PAGAR))?{SEP}{VALOR}",
        rf"VALOR\s+(?:A\s+)?(?:RECOLHER|PAGAR|COBRADO){SEP}{VALOR}",
        rf"TOTAL\s+A\s+RECOLHER{SEP}{VALOR}",
    ],
    "linha_digitavel": [
        r"(8\d{10}[\s.\-]?\d[\s.\-]+\d{11}[\s.\-]?\d[\s.\-]+\d{11}[\s.\-]?\d[\s.\-]+\d{11}[\s.\-]?\d)",
        r"\b(8\d{43})\b",
    ],
}

# Ordem importa: o primeiro que casar define o tipo.
TIPOS_GUIA = [
    ("GNRE", r"\bGNRE\b|GUIA\s+NACIONAL\s+DE\s+RECOLHIMENTO"),
    ("DARE", r"\bDARE\b|DOCUMENTO\s+DE\s+ARRECADA[CÇ][AÃ]O\s+DE\s+RECEITAS\s+ESTADUAIS"),
    ("DARF", r"\bDARF\b"),
    ("DAE", r"\bDAE\b|DOCUMENTO\s+DE\s+ARRECADA[CÇ][AÃ]O\s+ESTADUAL"),
    ("DAR", r"\bDAR\b|DOCUMENTO\s+DE\s+ARRECADA[CÇ][AÃ]O"),
]

# Palavras-chave -> chave de tributo (usadas quando o código da receita não
# estiver mapeado na configuração). Ordem importa.
TRIBUTOS_PALAVRAS = [
    ("ICMS_ST", r"SUBSTITUI[CÇ][AÃ]O\s+TRIBUT[AÁ]RIA|ICMS[\s\-]*ST\b"),
    ("ICMS_DIFAL", r"DIFAL|DIFERENCIAL\s+DE\s+AL[IÍ]QUOTA|EC\s*87"),
    ("ICMS_ANTECIPACAO", r"ANTECIPA[CÇ][AÃ]O"),
    ("ICMS_IMPORTACAO", r"ICMS\s+IMPORTA[CÇ][AÃ]O|IMPORTA[CÇ][AÃ]O"),
    ("IPVA", r"\bIPVA\b"),
    ("ITCMD", r"\bITCM?D\b"),
    ("TAXA", r"\bTAXA\b"),
    ("ICMS", r"\bICMS\b"),
]

UFS = ("AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO").split()


# ---------------------------------------------------------------------------
# Modelo
# ---------------------------------------------------------------------------
@dataclass
class Guia:
    arquivo: str = ""
    tipo: str = ""
    uf: str = ""
    tributo: str = ""
    cnpj: str = ""
    cpf: str = ""
    inscricao_estadual: str = ""
    razao_social: str = ""
    codigo_receita: str = ""
    periodo_referencia: str = ""
    vencimento: date | None = None
    numero_documento: str = ""
    valor_principal: Decimal = Decimal("0")
    multa: Decimal = Decimal("0")
    juros: Decimal = Decimal("0")
    atualizacao: Decimal = Decimal("0")
    valor_total: Decimal = Decimal("0")
    linha_digitavel: str = ""
    avisos: list[str] = field(default_factory=list)
    texto: str = field(default="", repr=False)

    @property
    def acrescimos(self) -> Decimal:
        return self.multa + self.juros + self.atualizacao

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("texto", None)
        return d


# ---------------------------------------------------------------------------
# Utilitários
# ---------------------------------------------------------------------------
def para_decimal(valor: str | None) -> Decimal:
    if not valor:
        return Decimal("0")
    try:
        return Decimal(valor.replace("R$", "").strip().replace(".", "").replace(",", "."))
    except InvalidOperation:
        return Decimal("0")


def para_data(valor: str | None) -> date | None:
    if not valor:
        return None
    try:
        return datetime.strptime(valor.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def formatar_moeda(valor: Decimal) -> str:
    s = f"{valor:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _normalizar(texto: str) -> str:
    """Maiúsculas, espaços colapsados por linha, sem caracteres de controle."""
    texto = unicodedata.normalize("NFKC", texto).upper()
    linhas = [re.sub(r"[ \t\xa0]+", " ", ln).strip() for ln in texto.splitlines()]
    return "\n".join(ln for ln in linhas if ln)


def buscar(campo: str, texto: str) -> str:
    for padrao in PADROES.get(campo, []):
        m = re.search(padrao, texto)
        if m:
            return m.group(1).strip()
    return ""


def extrair_texto_pdf(caminho: str | Path) -> str:
    from pypdf import PdfReader  # import tardio: só é necessário para PDFs

    leitor = PdfReader(str(caminho))
    if leitor.is_encrypted:
        try:
            leitor.decrypt("")
        except Exception:  # noqa: BLE001
            pass
    return "\n".join((p.extract_text() or "") for p in leitor.pages)


# ---------------------------------------------------------------------------
# Interpretação
# ---------------------------------------------------------------------------
def interpretar_texto(texto: str, arquivo: str = "", mapa_receitas: dict | None = None) -> Guia:
    """Aplica as regex ao texto de uma guia e devolve um objeto ``Guia``."""
    t = _normalizar(texto)
    g = Guia(arquivo=arquivo, texto=texto)

    for tipo, padrao in TIPOS_GUIA:
        if re.search(padrao, t):
            g.tipo = tipo
            break

    m = re.search(r"(?:UF\s+FAVORECIDA|ESTADO\s+D[EOA]|UF)[\s:]*\b(" + "|".join(UFS) + r")\b", t)
    if m:
        g.uf = m.group(1)

    g.cnpj = buscar("cnpj", t)
    g.cpf = "" if g.cnpj else buscar("cpf", t)
    g.inscricao_estadual = buscar("inscricao_estadual", t)
    g.razao_social = buscar("razao_social", t)
    g.codigo_receita = buscar("codigo_receita", t)
    g.periodo_referencia = buscar("periodo_referencia", t)
    g.vencimento = para_data(buscar("vencimento", t))
    g.numero_documento = buscar("numero_documento", t)
    g.valor_principal = para_decimal(buscar("valor_principal", t))
    g.multa = para_decimal(buscar("multa", t))
    g.juros = para_decimal(buscar("juros", t))
    g.atualizacao = para_decimal(buscar("atualizacao", t))
    g.valor_total = para_decimal(buscar("valor_total", t))
    g.linha_digitavel = re.sub(r"\D", "", buscar("linha_digitavel", t))

    # Tributo: primeiro pelo código da receita configurado, depois por palavras-chave
    mapa = mapa_receitas or {}
    cod = re.sub(r"\D", "", g.codigo_receita)
    if cod and cod in mapa:
        g.tributo = mapa[cod]
    else:
        for chave, padrao in TRIBUTOS_PALAVRAS:
            if re.search(padrao, t):
                g.tributo = chave
                break

    _completar_e_validar(g)
    return g


def _valor_da_linha_digitavel(linha: str) -> Decimal:
    """Na arrecadação (código iniciado por 8) o valor fica nas posições 5-15
    do código de barras quando o 3º dígito é 6, 7 (valor efetivo em reais)."""
    if len(linha) == 48:  # linha digitável -> remove DVs de cada bloco
        barras = "".join(linha[i * 12: i * 12 + 11] for i in range(4))
    elif len(linha) == 44:
        barras = linha
    else:
        return Decimal("0")
    if barras[0] != "8" or barras[2] not in "67":
        return Decimal("0")
    return Decimal(int(barras[4:15])) / 100


def _completar_e_validar(g: Guia) -> None:
    valor_cb = _valor_da_linha_digitavel(g.linha_digitavel) if g.linha_digitavel else Decimal("0")

    if not g.valor_total:
        if valor_cb:
            g.valor_total = valor_cb
            g.avisos.append("Valor total obtido do código de barras.")
        elif g.valor_principal:
            g.valor_total = g.valor_principal + g.acrescimos

    if not g.valor_principal and g.valor_total:
        g.valor_principal = g.valor_total - g.acrescimos
        g.avisos.append("Valor principal calculado (total - acréscimos).")

    soma = g.valor_principal + g.acrescimos
    if g.valor_total and abs(soma - g.valor_total) > Decimal("0.01"):
        g.avisos.append(
            f"Principal + acréscimos ({formatar_moeda(soma)}) difere do total "
            f"({formatar_moeda(g.valor_total)})."
        )
    if valor_cb and g.valor_total and valor_cb != g.valor_total:
        g.avisos.append(f"Total difere do código de barras ({formatar_moeda(valor_cb)}).")

    for campo, rotulo in (("tipo", "tipo de guia"), ("vencimento", "vencimento"),
                          ("valor_total", "valor total"), ("tributo", "tributo")):
        if not getattr(g, campo):
            g.avisos.append(f"Não foi possível identificar {rotulo}.")


def ler_guia(caminho: str | Path, mapa_receitas: dict | None = None) -> Guia:
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".txt":
        texto = caminho.read_text(encoding="utf-8", errors="ignore")
    else:
        texto = extrair_texto_pdf(caminho)
    g = interpretar_texto(texto, arquivo=caminho.name, mapa_receitas=mapa_receitas)
    if not texto.strip():
        g.avisos.insert(0, "PDF sem texto (provavelmente digitalizado/imagem). Necessário OCR.")
    return g
