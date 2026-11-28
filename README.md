# Guias SEFAZ → Contabilização

Lê guias de pagamento estaduais em PDF (DAE, DARE, GNRE, DAR) com **regex**, extrai os dados
e gera os **lançamentos contábeis** automaticamente, com interface **Tkinter**.

## Como executar

```powershell
pip install -r requirements.txt
python main.py
```

## Fluxo

1. **Guias** – adicione PDFs (ou uma pasta). Cada guia mostra tipo, UF, tributo, receita,
   referência, vencimento, principal, acréscimos e total. Linhas amarelas têm avisos
   (campo não encontrado, soma divergente…). Dê duplo clique para corrigir; "Ver texto
   extraído" mostra o texto bruto do PDF, útil para ajustar as regex.
2. **Contabilização** – escolha provisão e/ou pagamento e a data (vencimento ou fixa):
   - Provisão: D Despesa do tributo / C Tributo a recolher (principal)
   - Pagamento: D Tributo a recolher / C Banco (principal)
     e D Multa / Juros / Atualização / C Banco (acréscimos)
   Exporte em CSV (`;`, Excel BR) ou TXT (`EMPRESA|DATA|DEBITO|CREDITO|VALOR|HISTORICO|DOCUMENTO`).
3. **Plano de contas / Regras** – edite o `config.json`: contas, históricos e o mapa
   `receitas` (código da receita → tributo), que tem prioridade sobre a detecção por palavras-chave.

## Estrutura

| Arquivo | Função |
|---|---|
| `guias/extrator.py` | Extração do texto (pypdf) e regex por campo (`PADROES`, `TIPOS_GUIA`, `TRIBUTOS_PALAVRAS`) |
| `guias/contabil.py` | Regras de lançamento e exportação CSV/TXT |
| `guias/config.py` | Plano de contas padrão e leitura/gravação do `config.json` |
| `main.py` | Interface Tkinter |
| `tests/` | Testes (`python -m unittest`) com as guias de `exemplos/` |

## Adaptando a um novo layout de guia

Cada campo tem uma lista de regex em `PADROES` (primeiro que casar vence). Abra a guia, use
"Ver texto extraído" e acrescente um padrão para o rótulo usado pela sua SEFAZ. Se o valor não
for encontrado, o total é obtido da linha digitável/código de barras (arrecadação iniciada em 8).

**Limitação:** PDFs digitalizados (imagem) não têm texto — exigem OCR (ex.: Tesseract), não incluso.
