"""Interface Tkinter: leitura de guias SEFAZ em PDF e contabilização automática."""
from __future__ import annotations

import json
import threading
import tkinter as tk
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from guias import config
from guias.contabil import exportar_csv, exportar_txt, gerar_lancamentos
from guias.extrator import Guia, formatar_moeda, ler_guia, para_data, para_decimal

COLUNAS_GUIA = [
    ("arquivo", "Arquivo", 180), ("tipo", "Tipo", 55), ("uf", "UF", 35),
    ("tributo", "Tributo", 110), ("codigo_receita", "Receita", 70),
    ("periodo_referencia", "Referência", 80), ("vencimento", "Vencimento", 85),
    ("valor_principal", "Principal", 90), ("acrescimos", "Acréscimos", 85),
    ("valor_total", "Total", 95), ("avisos", "Avisos", 260),
]
COLUNAS_LANC = [
    ("data", "Data", 85), ("debito", "Débito", 110), ("credito", "Crédito", 110),
    ("valor", "Valor", 95), ("historico", "Histórico", 420), ("documento", "Documento", 120),
]
CAMPOS_EDITAVEIS = [
    ("tipo", "Tipo de guia"), ("uf", "UF"), ("tributo", "Tributo (chave da config)"),
    ("cnpj", "CNPJ"), ("inscricao_estadual", "Inscrição estadual"), ("razao_social", "Razão social"),
    ("codigo_receita", "Código da receita"), ("periodo_referencia", "Período de referência"),
    ("vencimento", "Vencimento (dd/mm/aaaa)"), ("numero_documento", "Nº documento"),
    ("valor_principal", "Valor principal"), ("multa", "Multa"), ("juros", "Juros"),
    ("atualizacao", "Atualização monetária"), ("valor_total", "Valor total"),
]
CAMPOS_VALOR = {"valor_principal", "multa", "juros", "atualizacao", "valor_total"}


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Guias SEFAZ → Contabilização")
        self.geometry("1280x720")
        self.minsize(900, 500)
        self.cfg = config.carregar()
        self.guias: list[Guia] = []
        self.lancamentos = []

        ttk.Style(self).theme_use("clam" if "clam" in ttk.Style().theme_names() else None)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=6, pady=6)
        self._aba_guias()
        self._aba_lancamentos()
        self._aba_config()

        self.status = tk.StringVar(value="Adicione guias em PDF para começar.")
        ttk.Label(self, textvariable=self.status, anchor="w", relief="sunken").pack(fill="x", side="bottom")

    # ------------------------------------------------------------------ Guias
    def _aba_guias(self) -> None:
        aba = ttk.Frame(self.nb)
        self.nb.add(aba, text="1. Guias")
        barra = ttk.Frame(aba)
        barra.pack(fill="x", pady=4)
        ttk.Button(barra, text="Adicionar PDFs…", command=self.adicionar_arquivos).pack(side="left", padx=2)
        ttk.Button(barra, text="Adicionar pasta…", command=self.adicionar_pasta).pack(side="left", padx=2)
        ttk.Button(barra, text="Editar selecionada", command=self.editar_guia).pack(side="left", padx=2)
        ttk.Button(barra, text="Ver texto extraído", command=self.ver_texto).pack(side="left", padx=2)
        ttk.Button(barra, text="Remover", command=self.remover_guias).pack(side="left", padx=2)
        ttk.Button(barra, text="Limpar", command=self.limpar_guias).pack(side="left", padx=2)
        ttk.Button(barra, text="Gerar contabilização ▶", command=self.gerar).pack(side="right", padx=2)

        self.tv_guias = self._treeview(aba, COLUNAS_GUIA)
        self.tv_guias.bind("<Double-1>", lambda e: self.editar_guia())
        self.tv_guias.tag_configure("aviso", background="#fff4ce")

        self.lbl_total_guias = tk.StringVar()
        ttk.Label(aba, textvariable=self.lbl_total_guias, anchor="e").pack(fill="x")

    def _treeview(self, pai, colunas) -> ttk.Treeview:
        quadro = ttk.Frame(pai)
        quadro.pack(fill="both", expand=True)
        tv = ttk.Treeview(quadro, columns=[c[0] for c in colunas], show="headings", selectmode="extended")
        for chave, titulo, largura in colunas:
            tv.heading(chave, text=titulo)
            num = chave in ("valor", "valor_principal", "acrescimos", "valor_total")
            tv.column(chave, width=largura, anchor="e" if num else "w", stretch=chave in ("avisos", "historico"))
        sy = ttk.Scrollbar(quadro, orient="vertical", command=tv.yview)
        sx = ttk.Scrollbar(quadro, orient="horizontal", command=tv.xview)
        tv.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        tv.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        quadro.rowconfigure(0, weight=1)
        quadro.columnconfigure(0, weight=1)
        return tv

    def adicionar_arquivos(self) -> None:
        arqs = filedialog.askopenfilenames(title="Selecione as guias",
                                           filetypes=[("Guias", "*.pdf *.txt"), ("Todos", "*.*")])
        if arqs:
            self._processar([Path(a) for a in arqs])

    def adicionar_pasta(self) -> None:
        pasta = filedialog.askdirectory(title="Pasta com guias em PDF")
        if pasta:
            arqs = sorted(p for p in Path(pasta).rglob("*") if p.suffix.lower() == ".pdf")
            if not arqs:
                messagebox.showinfo("Guias", "Nenhum PDF encontrado na pasta.")
                return
            self._processar(arqs)

    def _processar(self, arquivos: list[Path]) -> None:
        mapa = self.cfg.get("receitas", {})

        def tarefa():
            for i, arq in enumerate(arquivos, 1):
                self.after(0, self.status.set, f"Lendo {i}/{len(arquivos)}: {arq.name}")
                try:
                    g = ler_guia(arq, mapa)
                except Exception as exc:  # noqa: BLE001
                    g = Guia(arquivo=arq.name, avisos=[f"Erro ao ler: {exc}"])
                self.after(0, self._incluir_guia, g)
            self.after(0, self.status.set, f"{len(arquivos)} arquivo(s) processado(s).")

        threading.Thread(target=tarefa, daemon=True).start()

    def _incluir_guia(self, g: Guia) -> None:
        self.guias.append(g)
        self._atualizar_guias()

    def _linha_guia(self, g: Guia) -> list:
        return [g.arquivo, g.tipo, g.uf, g.tributo, g.codigo_receita, g.periodo_referencia,
                g.vencimento.strftime("%d/%m/%Y") if g.vencimento else "",
                formatar_moeda(g.valor_principal), formatar_moeda(g.acrescimos),
                formatar_moeda(g.valor_total), " | ".join(g.avisos)]

    def _atualizar_guias(self) -> None:
        self.tv_guias.delete(*self.tv_guias.get_children())
        for i, g in enumerate(self.guias):
            self.tv_guias.insert("", "end", iid=str(i), values=self._linha_guia(g),
                                 tags=("aviso",) if g.avisos else ())
        total = sum((g.valor_total for g in self.guias), Decimal("0"))
        self.lbl_total_guias.set(f"{len(self.guias)} guia(s)  —  Total: R$ {formatar_moeda(total)}")

    def _selecionada(self) -> Guia | None:
        sel = self.tv_guias.selection()
        if not sel:
            messagebox.showinfo("Guias", "Selecione uma guia.")
            return None
        return self.guias[int(sel[0])]

    def remover_guias(self) -> None:
        for iid in sorted((int(i) for i in self.tv_guias.selection()), reverse=True):
            del self.guias[iid]
        self._atualizar_guias()

    def limpar_guias(self) -> None:
        if self.guias and messagebox.askyesno("Guias", "Remover todas as guias da lista?"):
            self.guias.clear()
            self._atualizar_guias()

    def ver_texto(self) -> None:
        g = self._selecionada()
        if not g:
            return
        win = tk.Toplevel(self)
        win.title(f"Texto extraído — {g.arquivo}")
        win.geometry("700x600")
        txt = tk.Text(win, wrap="none", font=("Consolas", 9))
        txt.insert("1.0", g.texto or "(sem texto)")
        txt.pack(fill="both", expand=True)

    def editar_guia(self) -> None:
        g = self._selecionada()
        if not g:
            return
        win = tk.Toplevel(self)
        win.title(f"Editar — {g.arquivo}")
        win.transient(self)
        win.grab_set()
        frm = ttk.Frame(win, padding=10)
        frm.pack(fill="both", expand=True)
        vars_: dict[str, tk.StringVar] = {}
        for r, (campo, rotulo) in enumerate(CAMPOS_EDITAVEIS):
            ttk.Label(frm, text=rotulo).grid(row=r, column=0, sticky="w", pady=2)
            v = getattr(g, campo)
            if campo in CAMPOS_VALOR:
                v = formatar_moeda(v)
            elif campo == "vencimento":
                v = v.strftime("%d/%m/%Y") if v else ""
            vars_[campo] = tk.StringVar(value=v)
            if campo == "tributo":
                w = ttk.Combobox(frm, textvariable=vars_[campo], values=list(self.cfg["tributos"]), width=40)
            else:
                w = ttk.Entry(frm, textvariable=vars_[campo], width=43)
            w.grid(row=r, column=1, sticky="ew", pady=2)

        def salvar():
            for campo, var in vars_.items():
                v = var.get().strip()
                if campo in CAMPOS_VALOR:
                    setattr(g, campo, para_decimal(v))
                elif campo == "vencimento":
                    if v and not para_data(v):
                        messagebox.showerror("Editar", "Vencimento inválido (use dd/mm/aaaa).", parent=win)
                        return
                    g.vencimento = para_data(v)
                else:
                    setattr(g, campo, v)
            g.avisos = [a for a in g.avisos if a.startswith("PDF sem texto")]
            soma = g.valor_principal + g.acrescimos
            if abs(soma - g.valor_total) > Decimal("0.01"):
                g.avisos.append(f"Principal + acréscimos ({formatar_moeda(soma)}) difere do total.")
            self._atualizar_guias()
            win.destroy()

        bts = ttk.Frame(frm)
        bts.grid(row=len(CAMPOS_EDITAVEIS), column=0, columnspan=2, pady=(10, 0))
        ttk.Button(bts, text="Salvar", command=salvar).pack(side="left", padx=4)
        ttk.Button(bts, text="Cancelar", command=win.destroy).pack(side="left", padx=4)

    # ------------------------------------------------------------ Lançamentos
    def _aba_lancamentos(self) -> None:
        aba = ttk.Frame(self.nb)
        self.nb.add(aba, text="2. Contabilização")
        opc = ttk.LabelFrame(aba, text="Opções", padding=6)
        opc.pack(fill="x", pady=4)
        self.var_prov = tk.BooleanVar(value=True)
        self.var_pag = tk.BooleanVar(value=True)
        self.var_data_venc = tk.BooleanVar(value=True)
        self.var_data_pag = tk.StringVar(value=datetime.now().strftime("%d/%m/%Y"))
        ttk.Checkbutton(opc, text="Provisão (Despesa × A recolher)", variable=self.var_prov).pack(side="left", padx=4)
        ttk.Checkbutton(opc, text="Pagamento (A recolher × Banco)", variable=self.var_pag).pack(side="left", padx=4)
        ttk.Checkbutton(opc, text="Pagar no vencimento", variable=self.var_data_venc,
                        command=self._toggle_data).pack(side="left", padx=(16, 4))
        ttk.Label(opc, text="ou data:").pack(side="left")
        self.ent_data = ttk.Entry(opc, textvariable=self.var_data_pag, width=12, state="disabled")
        self.ent_data.pack(side="left", padx=4)
        ttk.Button(opc, text="Gerar", command=self.gerar).pack(side="left", padx=12)

        self.tv_lanc = self._treeview(aba, COLUNAS_LANC)

        rod = ttk.Frame(aba)
        rod.pack(fill="x", pady=4)
        self.lbl_total_lanc = tk.StringVar()
        ttk.Label(rod, textvariable=self.lbl_total_lanc).pack(side="left")
        ttk.Button(rod, text="Exportar TXT…", command=lambda: self.exportar("txt")).pack(side="right", padx=2)
        ttk.Button(rod, text="Exportar CSV…", command=lambda: self.exportar("csv")).pack(side="right", padx=2)

    def _toggle_data(self) -> None:
        self.ent_data.configure(state="disabled" if self.var_data_venc.get() else "normal")

    def gerar(self) -> None:
        if not self.guias:
            messagebox.showinfo("Contabilização", "Nenhuma guia carregada.")
            return
        data_pag = None
        if not self.var_data_venc.get():
            data_pag = para_data(self.var_data_pag.get())
            if not data_pag:
                messagebox.showerror("Contabilização", "Data de pagamento inválida (dd/mm/aaaa).")
                return
        self.lancamentos, erros = gerar_lancamentos(
            self.guias, self.cfg, self.var_prov.get(), self.var_pag.get(), data_pag)
        self.tv_lanc.delete(*self.tv_lanc.get_children())
        for l in self.lancamentos:
            self.tv_lanc.insert("", "end", values=[
                l.data.strftime("%d/%m/%Y") if l.data else "", l.debito, l.credito,
                formatar_moeda(l.valor), l.historico, l.documento])
        total = sum((l.valor for l in self.lancamentos), Decimal("0"))
        self.lbl_total_lanc.set(f"{len(self.lancamentos)} lançamento(s) — Total: R$ {formatar_moeda(total)}")
        self.nb.select(1)
        if erros:
            messagebox.showwarning("Contabilização", "Guias ignoradas:\n\n" + "\n".join(erros))
        self.status.set("Contabilização gerada.")

    def exportar(self, formato: str) -> None:
        if not self.lancamentos:
            messagebox.showinfo("Exportar", "Gere a contabilização primeiro.")
            return
        caminho = filedialog.asksaveasfilename(
            defaultextension=f".{formato}", initialfile=f"lancamentos.{formato}",
            filetypes=[(formato.upper(), f"*.{formato}")])
        if not caminho:
            return
        try:
            if formato == "csv":
                exportar_csv(self.lancamentos, caminho)
            else:
                exportar_txt(self.lancamentos, caminho, str(self.cfg["empresa"].get("codigo", "1")))
        except OSError as exc:
            messagebox.showerror("Exportar", str(exc))
            return
        self.status.set(f"Exportado: {caminho}")

    # ---------------------------------------------------------- Configuração
    def _aba_config(self) -> None:
        aba = ttk.Frame(self.nb)
        self.nb.add(aba, text="3. Plano de contas / Regras")
        ttk.Label(aba, justify="left", text=(
            "Edite contas, históricos e o mapa 'receitas' (código da receita → tributo). "
            "Placeholders do histórico: {tributo_desc} {periodo} {tipo} {documento} {receita} {vencimento} {uf} {cnpj}"
        )).pack(fill="x", pady=4)
        self.txt_cfg = tk.Text(aba, font=("Consolas", 10), undo=True)
        self.txt_cfg.pack(fill="both", expand=True)
        bts = ttk.Frame(aba)
        bts.pack(fill="x", pady=4)
        ttk.Button(bts, text="Salvar configuração", command=self.salvar_config).pack(side="right", padx=2)
        ttk.Button(bts, text="Recarregar", command=self._mostrar_config).pack(side="right", padx=2)
        ttk.Label(bts, text=f"Arquivo: {config.CAMINHO_PADRAO}").pack(side="left")
        self._mostrar_config()

    def _mostrar_config(self) -> None:
        self.cfg = config.carregar()
        self.txt_cfg.delete("1.0", "end")
        self.txt_cfg.insert("1.0", json.dumps(self.cfg, ensure_ascii=False, indent=2))

    def salvar_config(self) -> None:
        try:
            novo = json.loads(self.txt_cfg.get("1.0", "end"))
            for chave in ("contas_gerais", "historicos", "tributos"):
                if not isinstance(novo.get(chave), dict):
                    raise ValueError(f"seção '{chave}' ausente ou inválida")
            for nome, regra in novo["tributos"].items():
                if not {"despesa", "a_recolher"} <= set(regra):
                    raise ValueError(f"tributo '{nome}' precisa de 'despesa' e 'a_recolher'")
        except (json.JSONDecodeError, ValueError) as exc:
            messagebox.showerror("Configuração", f"Configuração inválida:\n{exc}")
            return
        config.salvar(novo)
        self.cfg = config.carregar()
        self.status.set("Configuração salva.")


if __name__ == "__main__":
    App().mainloop()
