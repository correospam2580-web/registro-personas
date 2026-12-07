import csv
import os
import re
import shutil
import sys
import tkinter as tk
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import webbrowser

try:
    from PIL import Image, ImageOps, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent

FOTOS_DIR = BASE_DIR / "fotos"
CSV_FILE = BASE_DIR / "datos.csv"

COLUMNAS = ["ID_Persona", "Nombre", "Edad", "Fecha", "Lugar", "Contacto", "Dato", "KSF", "Fotos"]

# Paleta moderna clara
BG_APP = "#F3F5F8"
BG_CARD = "#FFFFFF"
BG_CARD_HOVER = "#EEF5FC"
BORDER_SUBTLE = "#DCE2EA"
ACCENT = "#0F6CBD"
ACCENT_HOVER = "#115EA3"
ACCENT_SOFT = "#E8F2FC"
TEXT_MAIN = "#1B2430"
TEXT_MUTED = "#5A6577"
SUCCESS_BG = "#E6F4EA"
SUCCESS_FG = "#137333"


def parsear_fecha(valor: str) -> date | None:
    texto = (valor or "").strip()
    if not texto:
        return None
    formatos = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y")
    for fmt in formatos:
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def formatear_fecha_archivo(valor: str) -> str:
    f = parsear_fecha(valor)
    if f:
        return f.isoformat()
    limpio = re.sub(r"[^0-9A-Za-z_-]", "", (valor or "").strip())
    return limpio or datetime.now().strftime("%Y-%m-%d")


class AppRegistro:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Registro de Personas")
        self.root.geometry("1280x760")
        self.root.minsize(1060, 640)
        self.root.configure(bg=BG_APP)

        FOTOS_DIR.mkdir(exist_ok=True)

        self.registros: list[dict[str, str]] = []
        self.fotos_pendientes: list[Path] = []
        self._refs_imagenes: list[ImageTk.PhotoImage | tk.PhotoImage] = []
        self._refs_preview_form: list[ImageTk.PhotoImage | tk.PhotoImage] = []
        self.coincidencia_actual: dict[str, str] | None = None
        self.forzar_nuevo_id: bool = False
        self._toast_after_id: str | None = None

        self._configurar_estilos()
        self._construir_interfaz()
        self._cargar_registros()

    def _configurar_estilos(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure(".", font=("Segoe UI", 9), background=BG_APP, foreground=TEXT_MAIN)
        style.configure("TFrame", background=BG_APP)
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure("TLabel", background=BG_APP, foreground=TEXT_MAIN)
        style.configure("Card.TLabel", background=BG_CARD, foreground=TEXT_MAIN)
        style.configure("Muted.TLabel", background=BG_APP, foreground=TEXT_MUTED)
        style.configure("CardMuted.TLabel", background=BG_CARD, foreground=TEXT_MUTED)

        style.configure(
            "Panel.TLabelframe",
            background=BG_CARD,
            bordercolor=BORDER_SUBTLE,
            relief="solid",
            borderwidth=1,
        )
        style.configure(
            "Panel.TLabelframe.Label",
            background=BG_CARD,
            foreground=TEXT_MAIN,
            font=("Segoe UI", 10, "bold"),
        )

        style.configure("TEntry", fieldbackground="#FFFFFF", bordercolor=BORDER_SUBTLE, padding=5)
        style.configure("TCombobox", fieldbackground="#FFFFFF", bordercolor=BORDER_SUBTLE, padding=4)
        style.configure("TCheckbutton", background=BG_CARD, foreground=TEXT_MAIN)

        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="#FFFFFF",
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
            padding=(12, 7),
        )
        style.map(
            "Accent.TButton",
            background=[("active", ACCENT_HOVER), ("pressed", ACCENT_HOVER)],
            foreground=[("active", "#FFFFFF")],
        )

        style.configure(
            "Soft.TButton",
            background="#E9EEF5",
            foreground=TEXT_MAIN,
            borderwidth=0,
            padding=(9, 5),
        )
        style.map(
            "Soft.TButton",
            background=[("active", "#DCE4EF")],
        )

    def _mostrar_toast(self, texto: str, es_error: bool = False) -> None:
        if self._toast_after_id:
            self.root.after_cancel(self._toast_after_id)
        bg = "#FDECEA" if es_error else SUCCESS_BG
        fg = "#B3261E" if es_error else SUCCESS_FG
        self.lbl_toast.config(text=f"  {texto}  ", bg=bg, fg=fg)
        self.lbl_toast.pack(side=tk.RIGHT, padx=(8, 0))
        self._toast_after_id = self.root.after(4500, self.lbl_toast.pack_forget)

    def _asegurar_csv(self) -> None:
        if not CSV_FILE.exists():
            with open(CSV_FILE, mode="w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=COLUMNAS, delimiter=";")
                writer.writeheader()

    def _siguiente_id_persona(self) -> str:
        max_num = 0
        for reg in self.registros:
            pid = (reg.get("ID_Persona") or "").strip().upper()
            m = re.fullmatch(r"PER-(\d+)", pid)
            if m:
                max_num = max(max_num, int(m.group(1)))
        return f"PER-{max_num + 1:04d}"

    def _construir_interfaz(self) -> None:
        # Barra superior moderna
        header = tk.Frame(self.root, bg=BG_CARD, height=52, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        header.pack(fill=tk.X, padx=12, pady=(10, 0))
        header.pack_propagate(False)

        tk.Label(
            header, text="Registro de Personas", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 12, "bold")
        ).pack(side=tk.LEFT, padx=(14, 8))

        tk.Label(
            header, text="Base local CSV + galería", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9)
        ).pack(side=tk.LEFT)

        ttk.Button(
            header, text="Copia de seguridad", style="Soft.TButton", command=self._hacer_copia_seguridad
        ).pack(side=tk.RIGHT, padx=(6, 12), pady=9)

        ttk.Button(
            header, text="Recargar CSV", style="Soft.TButton", command=self._cargar_registros
        ).pack(side=tk.RIGHT, padx=4, pady=9)

        self.lbl_toast = tk.Label(header, text="", font=("Segoe UI", 9, "bold"), padx=8, pady=4)

        # Contenedor principal dividido en 2 paneles
        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

        # Panel izquierdo: formulario de alta
        left_outer = tk.Frame(
            main_pane, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=14, pady=12
        )
        main_pane.add(left_outer, weight=1)

        top_form = tk.Frame(left_outer, bg=BG_CARD)
        top_form.grid(row=0, column=0, columnspan=3, sticky=tk.EW, pady=(0, 10))

        tk.Label(
            top_form, text="Nuevo registro", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 11, "bold")
        ).pack(side=tk.LEFT)

        self.lbl_id_persona = tk.Label(
            top_form,
            text="PER-0001",
            bg=ACCENT_SOFT,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
            padx=8,
            pady=2,
        )
        self.lbl_id_persona.pack(side=tk.LEFT, padx=(10, 6))

        ttk.Button(
            top_form, text="ID nuevo", style="Soft.TButton", command=self._pedir_id_nuevo
        ).pack(side=tk.RIGHT)

        # Banner de persona ya registrada
        self.match_frame = tk.Frame(
            left_outer, bg=ACCENT_SOFT, highlightbackground="#B6D6F6", highlightthickness=1, padx=10, pady=8
        )
        self.match_frame.grid(row=1, column=0, columnspan=3, sticky=tk.EW, pady=(0, 10))
        self.match_frame.grid_remove()

        self.lbl_match_info = tk.Label(
            self.match_frame, text="", bg=ACCENT_SOFT, fg=TEXT_MAIN, wraplength=280, justify=tk.LEFT, font=("Segoe UI", 9)
        )
        self.lbl_match_info.pack(anchor=tk.W)

        ttk.Button(
            self.match_frame,
            text="Rellenar datos (Nombre, Edad, Contacto, Notas, Foto)",
            style="Accent.TButton",
            command=self._aplicar_coincidencia,
        ).pack(anchor=tk.W, pady=(6, 0))

        self.vars: dict[str, tk.StringVar] = {}
        campos_texto = [
            ("Nombre", "Nombre"),
            ("Edad", "Edad"),
            ("Fecha", "Fecha"),
            ("Lugar", "Lugar (texto o enlace mapa)"),
            ("Contacto", "Contacto (tel, @insta...)"),
            ("Dato", "Dato / notas"),
        ]

        offset_filas = 2
        for idx, (clave, etiqueta) in enumerate(campos_texto):
            fila = offset_filas + idx
            tk.Label(
                left_outer, text=etiqueta, bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9)
            ).grid(row=fila, column=0, sticky=tk.W, pady=(0, 7), padx=(0, 8))

            var = tk.StringVar()
            if clave == "Fecha":
                var.set(datetime.now().strftime("%Y-%m-%d"))
            if clave in ("Nombre", "Contacto"):
                var.trace_add("write", lambda *_: self._comprobar_coincidencia())
            self.vars[clave] = var
            entry = ttk.Entry(left_outer, textvariable=var, width=30)
            entry.grid(row=fila, column=1, sticky=tk.EW, pady=(0, 7))

        ttk.Button(
            left_outer,
            text="Hoy",
            style="Soft.TButton",
            width=5,
            command=lambda: self.vars["Fecha"].set(datetime.now().strftime("%Y-%m-%d")),
        ).grid(row=offset_filas + 2, column=2, padx=(6, 0), pady=(0, 7))

        # Casillas KSF
        fila_ksf = offset_filas + len(campos_texto)
        tk.Label(left_outer, text="Etiquetas KSF", bg=BG_CARD, fg=TEXT_MUTED).grid(
            row=fila_ksf, column=0, sticky=tk.W, pady=(2, 8), padx=(0, 8)
        )
        ksf_frame = tk.Frame(left_outer, bg=BG_CARD)
        ksf_frame.grid(row=fila_ksf, column=1, columnspan=2, sticky=tk.W, pady=(2, 8))

        self.var_k = tk.BooleanVar(value=False)
        self.var_s = tk.BooleanVar(value=False)
        self.var_f = tk.BooleanVar(value=False)

        ttk.Checkbutton(ksf_frame, text="K", variable=self.var_k).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Checkbutton(ksf_frame, text="S", variable=self.var_s).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Checkbutton(ksf_frame, text="F", variable=self.var_f).pack(side=tk.LEFT)

        # Fotografías + miniaturas previas interactivas
        fila_fotos = fila_ksf + 1
        tk.Label(left_outer, text="Fotografías", bg=BG_CARD, fg=TEXT_MUTED).grid(
            row=fila_fotos, column=0, sticky=tk.NW, pady=(4, 6), padx=(0, 8)
        )
        fotos_btn_frame = tk.Frame(left_outer, bg=BG_CARD)
        fotos_btn_frame.grid(row=fila_fotos, column=1, columnspan=2, sticky=tk.EW, pady=(2, 6))

        ttk.Button(
            fotos_btn_frame, text="+ Añadir fotos...", style="Soft.TButton", command=self._seleccionar_fotos
        ).pack(side=tk.LEFT)
        ttk.Button(
            fotos_btn_frame, text="Quitar todas", style="Soft.TButton", command=self._limpiar_fotos_pendientes
        ).pack(side=tk.LEFT, padx=(6, 0))

        self.preview_fotos_frame = tk.Frame(left_outer, bg=BG_CARD)
        self.preview_fotos_frame.grid(row=fila_fotos + 1, column=0, columnspan=3, sticky=tk.EW, pady=(2, 10))

        self.lbl_fotos_sel = tk.Label(
            self.preview_fotos_frame, text="Ninguna foto seleccionada", bg=BG_CARD, fg=TEXT_MUTED
        )
        self.lbl_fotos_sel.pack(anchor=tk.W)

        ttk.Button(
            left_outer,
            text="Guardar registro",
            style="Accent.TButton",
            command=self._guardar_registro,
        ).grid(row=fila_fotos + 2, column=0, columnspan=3, sticky=tk.EW, pady=(4, 0))

        left_outer.columnconfigure(1, weight=1)

        # Panel derecho: filtros modernos y lista de tarjetas
        right_outer = tk.Frame(
            main_pane, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=12
        )
        main_pane.add(right_outer, weight=3)

        # Barra de filtros
        filtros_box = tk.Frame(right_outer, bg=BG_APP, padx=10, pady=8)
        filtros_box.pack(fill=tk.X, pady=(0, 8))

        fila1 = tk.Frame(filtros_box, bg=BG_APP)
        fila1.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(fila1, text="Buscar:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_buscar = tk.StringVar()
        self.var_buscar.trace_add("write", lambda *_: self._refrescar_lista())
        ttk.Entry(fila1, textvariable=self.var_buscar, width=24).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(fila1, text="KSF:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_ksf = tk.StringVar(value="Todos")
        combo_ksf = ttk.Combobox(
            fila1,
            textvariable=self.var_filtro_ksf,
            values=["Todos", "Sin KSF", "Contiene K", "Contiene S", "Contiene F"],
            state="readonly",
            width=12,
        )
        combo_ksf.pack(side=tk.LEFT, padx=(0, 12))
        combo_ksf.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista())

        ttk.Label(fila1, text="Orden:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_orden_fecha = tk.StringVar(value="Más nuevo → Más antiguo")
        combo_orden = ttk.Combobox(
            fila1,
            textvariable=self.var_orden_fecha,
            values=["Más nuevo → Más antiguo", "Más antiguo → Más nuevo"],
            state="readonly",
            width=22,
        )
        combo_orden.pack(side=tk.LEFT)
        combo_orden.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista())

        fila2 = tk.Frame(filtros_box, bg=BG_APP)
        fila2.pack(fill=tk.X)

        ttk.Label(fila2, text="Desde:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_fecha_desde = tk.StringVar()
        self.var_fecha_desde.trace_add("write", lambda *_: self._refrescar_lista())
        ttk.Entry(fila2, textvariable=self.var_fecha_desde, width=12).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(fila2, text="Hasta:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_fecha_hasta = tk.StringVar()
        self.var_fecha_hasta.trace_add("write", lambda *_: self._refrescar_lista())
        ttk.Entry(fila2, textvariable=self.var_fecha_hasta, width=12).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Button(
            fila2, text="Limpiar todos los filtros", style="Soft.TButton", command=self._limpiar_todos_filtros
        ).pack(side=tk.RIGHT)

        self.lbl_contador = tk.Label(
            fila2, text="Mostrando 0 de 0 registros", bg=BG_APP, fg=TEXT_MUTED, font=("Segoe UI", 9, "bold")
        )
        self.lbl_contador.pack(side=tk.LEFT, padx=(4, 0))

        # Lista scrollable
        canvas_container = tk.Frame(right_outer, bg=BG_CARD)
        canvas_container.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(canvas_container, bg=BG_CARD, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_container, orient=tk.VERTICAL, command=self.canvas.yview)
        self.lista_inner = tk.Frame(self.canvas, bg=BG_CARD)

        self.lista_inner.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self._canvas_window_id = self.canvas.create_window((0, 0), window=self.lista_inner, anchor="nw")
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfigure(self._canvas_window_id, width=e.width),
        )
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _limpiar_todos_filtros(self) -> None:
        self.var_buscar.set("")
        self.var_filtro_ksf.set("Todos")
        self.var_fecha_desde.set("")
        self.var_fecha_hasta.set("")
        self._refrescar_lista()

    def _hacer_copia_seguridad(self) -> None:
        self._asegurar_csv()
        FOTOS_DIR.mkdir(exist_ok=True)

        fecha_hoy = datetime.now().strftime("%Y-%m-%d")
        base_nombre = f"backup_{fecha_hoy}"
        destino_dir = BASE_DIR / base_nombre
        contador = 2
        while destino_dir.exists():
            destino_dir = BASE_DIR / f"{base_nombre}_{contador:02d}"
            contador += 1

        try:
            destino_dir.mkdir(parents=True, exist_ok=False)
            shutil.copy2(CSV_FILE, destino_dir / "datos.csv")
            shutil.copytree(FOTOS_DIR, destino_dir / "fotos")
        except Exception as exc:
            messagebox.showerror("Error en copia de seguridad", f"No se pudo crear la copia:\n{exc}")
            return

        self._mostrar_toast(f"Copia creada: {destino_dir.name}")

    def _actualizar_etiqueta_id(self) -> None:
        if self.coincidencia_actual and not self.forzar_nuevo_id:
            self.lbl_id_persona.config(text=self.coincidencia_actual["ID_Persona"])
        else:
            self.lbl_id_persona.config(text=self._siguiente_id_persona())

    def _pedir_id_nuevo(self) -> None:
        self.forzar_nuevo_id = True
        self.coincidencia_actual = None
        self.match_frame.grid_remove()
        self._actualizar_etiqueta_id()

    def _buscar_coincidencia(self, nombre: str, contacto: str) -> dict[str, str] | None:
        n_limpio = nombre.strip().lower()
        c_limpio = contacto.strip().lower()
        if not n_limpio and not c_limpio:
            return None

        for reg in reversed(self.registros):
            r_nom = (reg.get("Nombre") or "").strip().lower()
            r_con = (reg.get("Contacto") or "").strip().lower()
            if (n_limpio and r_nom == n_limpio) or (c_limpio and r_con and r_con == c_limpio):
                return reg
        return None

    def _comprobar_coincidencia(self) -> None:
        if self.forzar_nuevo_id:
            self._actualizar_etiqueta_id()
            return

        nom = self.vars["Nombre"].get()
        con = self.vars["Contacto"].get()
        encontrado = self._buscar_coincidencia(nom, con)
        self.coincidencia_actual = encontrado

        if encontrado:
            pid = encontrado.get("ID_Persona", "")
            r_nom = encontrado.get("Nombre", "")
            r_edad = encontrado.get("Edad", "")
            r_fec = encontrado.get("Fecha", "")
            detalle = f"Coincide con {pid}: {r_nom}"
            if r_edad:
                detalle += f" ({r_edad} años)"
            if r_fec:
                detalle += f" · última fecha: {r_fec}"
            self.lbl_match_info.config(text=detalle)
            self.match_frame.grid()
        else:
            self.match_frame.grid_remove()

        self._actualizar_etiqueta_id()

    def _aplicar_coincidencia(self) -> None:
        reg = self.coincidencia_actual
        if not reg:
            return
        self.forzar_nuevo_id = False
        if reg.get("Nombre"):
            self.vars["Nombre"].set(reg["Nombre"])
        if reg.get("Edad"):
            self.vars["Edad"].set(reg["Edad"])
        if reg.get("Contacto"):
            self.vars["Contacto"].set(reg["Contacto"])
        if reg.get("Dato"):
            self.vars["Dato"].set(reg["Dato"])

        fotos_previas = [p for p in (reg.get("Fotos") or "").split("|") if p]
        if fotos_previas:
            ultima = BASE_DIR / fotos_previas[-1]
            if ultima.exists() and ultima not in self.fotos_pendientes:
                self.fotos_pendientes.append(ultima)
                self._actualizar_etiqueta_fotos()

        self._actualizar_etiqueta_id()

    def _on_mousewheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _obtener_ksf_texto(self) -> str:
        partes = []
        if self.var_k.get():
            partes.append("K")
        if self.var_s.get():
            partes.append("S")
        if self.var_f.get():
            partes.append("F")
        return "".join(partes)

    def _seleccionar_fotos(self) -> None:
        rutas = filedialog.askopenfilenames(
            title="Selecciona una o varias fotografías",
            filetypes=[
                ("Imágenes", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if rutas:
            for r in rutas:
                p = Path(r)
                if p not in self.fotos_pendientes:
                    self.fotos_pendientes.append(p)
            self._actualizar_etiqueta_fotos()

    def _quitar_foto_pendiente(self, ruta: Path) -> None:
        if ruta in self.fotos_pendientes:
            self.fotos_pendientes.remove(ruta)
            self._actualizar_etiqueta_fotos()

    def _limpiar_fotos_pendientes(self) -> None:
        self.fotos_pendientes.clear()
        self._actualizar_etiqueta_fotos()

    def _actualizar_etiqueta_fotos(self) -> None:
        for w in self.preview_fotos_frame.winfo_children():
            w.destroy()
        self._refs_preview_form.clear()

        n = len(self.fotos_pendientes)
        if n == 0:
            tk.Label(
                self.preview_fotos_frame, text="Ninguna foto seleccionada", bg=BG_CARD, fg=TEXT_MUTED
            ).pack(anchor=tk.W)
            return

        tk.Label(
            self.preview_fotos_frame,
            text=f"{n} foto(s) lista(s) para guardar:",
            bg=BG_CARD,
            fg=ACCENT,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor=tk.W, pady=(0, 4))

        strip = tk.Frame(self.preview_fotos_frame, bg=BG_CARD)
        strip.pack(fill=tk.X)

        for ruta in self.fotos_pendientes[:5]:
            item = tk.Frame(strip, bg=BG_APP, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=3, pady=3)
            item.pack(side=tk.LEFT, padx=(0, 6))

            thumb = self._cargar_miniatura_abs(ruta, (46, 46), self._refs_preview_form)
            if thumb:
                tk.Label(item, image=thumb, bg=BG_APP).pack()
            else:
                tk.Label(item, text=ruta.name[:10], bg=BG_APP, fg=TEXT_MAIN, font=("Segoe UI", 7)).pack()

            btn_x = tk.Label(
                item, text="Quitar", bg=BG_APP, fg="#B3261E", cursor="hand2", font=("Segoe UI", 7, "bold")
            )
            btn_x.pack()
            btn_x.bind("<Button-1>", lambda _e, p=ruta: self._quitar_foto_pendiente(p))

        if n > 5:
            tk.Label(strip, text=f"+{n - 5} más", bg=BG_CARD, fg=TEXT_MUTED).pack(side=tk.LEFT, padx=4)

    def _siguiente_numero_foto(self, prefijo: str) -> int:
        max_idx = 0
        patron = re.compile(rf"^{re.escape(prefijo)}_(\d+)(?:\.[^.]+)?$", re.IGNORECASE)
        for archivo in FOTOS_DIR.iterdir():
            if archivo.is_file():
                m = patron.match(archivo.name)
                if m:
                    max_idx = max(max_idx, int(m.group(1)))
        return max_idx + 1

    def _copiar_fotos_a_carpeta(self, rutas_origen: list[Path], id_persona: str, fecha_txt: str) -> list[str]:
        rutas_relativas: list[str] = []
        id_limpio = re.sub(r"[^0-9A-Za-z]", "", id_persona.upper()) or "PER"
        fecha_limpia = formatear_fecha_archivo(fecha_txt)
        prefijo = f"{id_limpio}_{fecha_limpia}"
        siguiente = self._siguiente_numero_foto(prefijo)

        for origen in rutas_origen:
            if not origen.exists():
                continue
            ext = origen.suffix.lower() or ".jpg"
            while True:
                nombre_archivo = f"{prefijo}_{siguiente:02d}{ext}"
                destino = FOTOS_DIR / nombre_archivo
                siguiente += 1
                if not destino.exists():
                    break
            shutil.copy2(origen, destino)
            rutas_relativas.append(f"fotos/{destino.name}")

        return rutas_relativas

    def _guardar_registro(self) -> None:
        nombre = self.vars["Nombre"].get().strip()
        if not nombre:
            messagebox.showwarning("Campo requerido", "Escribe al menos el nombre.")
            return

        if self.coincidencia_actual and not self.forzar_nuevo_id:
            id_persona = self.coincidencia_actual.get("ID_Persona") or self._siguiente_id_persona()
        else:
            id_persona = self._siguiente_id_persona()

        fecha_txt = self.vars["Fecha"].get().strip()
        fotos_guardadas = self._copiar_fotos_a_carpeta(self.fotos_pendientes, id_persona, fecha_txt)

        fila = {
            "ID_Persona": id_persona,
            "Nombre": nombre,
            "Edad": self.vars["Edad"].get().strip(),
            "Fecha": fecha_txt,
            "Lugar": self.vars["Lugar"].get().strip(),
            "Contacto": self.vars["Contacto"].get().strip(),
            "Dato": self.vars["Dato"].get().strip(),
            "KSF": self._obtener_ksf_texto(),
            "Fotos": "|".join(fotos_guardadas),
        }

        with open(CSV_FILE, mode="a", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNAS, delimiter=";")
            writer.writerow(fila)

        for k, var in self.vars.items():
            if k == "Fecha":
                var.set(datetime.now().strftime("%Y-%m-%d"))
            else:
                var.set("")
        self.var_k.set(False)
        self.var_s.set(False)
        self.var_f.set(False)
        self.forzar_nuevo_id = False
        self.coincidencia_actual = None
        self.match_frame.grid_remove()
        self._limpiar_fotos_pendientes()

        self._cargar_registros()
        self._mostrar_toast(f"Guardado: {nombre} ({id_persona})")

    def _cargar_registros(self) -> None:
        self._asegurar_csv()
        self.registros.clear()
        hubo_migracion_id = False

        mapa_antiguos: dict[tuple[str, str], str] = {}
        max_num = 0

        filas_crudas: list[dict[str, str]] = []
        with open(CSV_FILE, mode="r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                limpia = {col: (row.get(col) or "").strip() for col in COLUMNAS}
                if any(limpia.values()):
                    filas_crudas.append(limpia)
                    m = re.fullmatch(r"PER-(\d+)", limpia["ID_Persona"].upper())
                    if m:
                        max_num = max(max_num, int(m.group(1)))

        for limpia in filas_crudas:
            if not limpia["ID_Persona"]:
                clave = (limpia["Nombre"].lower(), limpia["Contacto"].lower())
                if clave in mapa_antiguos:
                    limpia["ID_Persona"] = mapa_antiguos[clave]
                else:
                    max_num += 1
                    nuevo_id = f"PER-{max_num:04d}"
                    limpia["ID_Persona"] = nuevo_id
                    mapa_antiguos[clave] = nuevo_id
                hubo_migracion_id = True
            self.registros.append(limpia)

        if hubo_migracion_id:
            self._sobrescribir_csv()

        self._actualizar_etiqueta_id()
        self._refrescar_lista()

    def _sobrescribir_csv(self) -> None:
        with open(CSV_FILE, mode="w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNAS, delimiter=";")
            writer.writeheader()
            for reg in self.registros:
                writer.writerow({col: reg.get(col, "") for col in COLUMNAS})

    def _cargar_miniatura_abs(
        self, ruta_abs: Path, size: tuple[int, int], pool: list[ImageTk.PhotoImage | tk.PhotoImage]
    ):
        if not ruta_abs.exists():
            return None
        try:
            if HAS_PIL:
                img = Image.open(ruta_abs)
                img = ImageOps.exif_transpose(img)
                img.thumbnail(size)
                photo = ImageTk.PhotoImage(img)
                pool.append(photo)
                return photo
            elif ruta_abs.suffix.lower() in {".png", ".gif"}:
                photo = tk.PhotoImage(file=str(ruta_abs))
                pool.append(photo)
                return photo
        except Exception:
            return None
        return None

    def _crear_miniatura(self, ruta_relativa: str, size: tuple[int, int] = (74, 74)):
        if not ruta_relativa:
            return None
        return self._cargar_miniatura_abs(BASE_DIR / ruta_relativa, size, self._refs_imagenes)

    def _tiene_filtros_activos(self) -> bool:
        return bool(
            self.var_buscar.get().strip()
            or self.var_filtro_ksf.get() != "Todos"
            or self.var_fecha_desde.get().strip()
            or self.var_fecha_hasta.get().strip()
        )

    def _pasa_filtros(self, reg: dict[str, str]) -> bool:
        texto = self.var_buscar.get().strip().lower()
        if texto:
            combinado = " ".join(reg.get(c, "") for c in COLUMNAS).lower()
            if texto not in combinado:
                return False

        ksf_val = reg.get("KSF", "")
        filtro = self.var_filtro_ksf.get()
        if filtro == "Sin KSF" and ksf_val != "":
            return False
        if filtro == "Contiene K" and "K" not in ksf_val:
            return False
        if filtro == "Contiene S" and "S" not in ksf_val:
            return False
        if filtro == "Contiene F" and "F" not in ksf_val:
            return False

        fecha_reg = parsear_fecha(reg.get("Fecha", ""))
        desde_txt = self.var_fecha_desde.get().strip()
        hasta_txt = self.var_fecha_hasta.get().strip()

        fecha_desde = parsear_fecha(desde_txt) if desde_txt else None
        fecha_hasta = parsear_fecha(hasta_txt) if hasta_txt else None

        if fecha_desde or fecha_hasta:
            if fecha_reg is None:
                return False
            if fecha_desde and fecha_reg < fecha_desde:
                return False
            if fecha_hasta and fecha_reg > fecha_hasta:
                return False

        return True

    def _refrescar_lista(self) -> None:
        for widget in self.lista_inner.winfo_children():
            widget.destroy()
        self._refs_imagenes.clear()

        total_registros = len(self.registros)
        pares_filtrados: list[tuple[int, dict[str, str]]] = [
            (idx, reg) for idx, reg in enumerate(self.registros) if self._pasa_filtros(reg)
        ]

        if self._tiene_filtros_activos():
            self.lbl_contador.config(
                text=f"Mostrando {len(pares_filtrados)} de {total_registros} registros (filtros activos)",
                fg=ACCENT,
            )
        else:
            self.lbl_contador.config(
                text=f"Mostrando {len(pares_filtrados)} de {total_registros} registros",
                fg=TEXT_MUTED,
            )

        descendente = self.var_orden_fecha.get().startswith("Más nuevo")

        def clave_orden(par: tuple[int, dict[str, str]]):
            idx, reg = par
            f = parsear_fecha(reg.get("Fecha", ""))
            if f is None:
                return (1, date.max if not descendente else date.min, idx)
            return (0, f, idx)

        pares_filtrados.sort(key=clave_orden, reverse=descendente)

        if not pares_filtrados:
            tk.Label(
                self.lista_inner,
                text="No hay registros que coincidan con los filtros actuales.",
                bg=BG_CARD,
                fg=TEXT_MUTED,
                font=("Segoe UI", 10),
            ).pack(pady=30, padx=10)
            return

        for indice_real, reg in pares_filtrados:
            card = tk.Frame(
                self.lista_inner,
                bg=BG_CARD,
                highlightbackground=BORDER_SUBTLE,
                highlightthickness=1,
                padx=10,
                pady=8,
                cursor="hand2",
            )
            card.pack(fill=tk.X, padx=4, pady=4)

            fotos_lista = [p for p in reg.get("Fotos", "").split("|") if p]
            total_fotos = len(fotos_lista)
            thumb = self._crear_miniatura(fotos_lista[0], (74, 74)) if fotos_lista else None

            img_box = tk.Frame(card, bg=BG_APP, width=76, height=76)
            img_box.pack(side=tk.LEFT, padx=(0, 12))
            img_box.pack_propagate(False)

            lbl_img = tk.Label(
                img_box,
                text="Sin foto" if not thumb else "",
                image=thumb if thumb else "",
                bg=BG_APP,
                fg=TEXT_MUTED,
                font=("Segoe UI", 8),
            )
            lbl_img.pack(expand=True, fill=tk.BOTH)

            info = tk.Frame(card, bg=BG_CARD)
            info.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            # Línea superior con badge de ID, nombre, edad, fecha y badges KSF
            top_row = tk.Frame(info, bg=BG_CARD)
            top_row.pack(fill=tk.X)

            badge_id = tk.Label(
                top_row,
                text=reg.get("ID_Persona", ""),
                bg=ACCENT_SOFT,
                fg=ACCENT,
                font=("Segoe UI", 8, "bold"),
                padx=6,
                pady=1,
            )
            badge_id.pack(side=tk.LEFT, padx=(0, 8))

            titulo = reg.get("Nombre", "")
            if reg.get("Edad"):
                titulo += f"  ·  {reg['Edad']} años"
            if reg.get("Fecha"):
                titulo += f"  ·  {reg['Fecha']}"

            lbl_titulo = tk.Label(
                top_row, text=titulo, bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 10, "bold")
            )
            lbl_titulo.pack(side=tk.LEFT)

            ksf_val = reg.get("KSF", "")
            if ksf_val:
                badge_ksf = tk.Label(
                    top_row,
                    text=f"KSF: {ksf_val}",
                    bg="#FFF4E5",
                    fg="#9A5B00",
                    font=("Segoe UI", 8, "bold"),
                    padx=6,
                    pady=1,
                )
                badge_ksf.pack(side=tk.LEFT, padx=(8, 0))

            sublinea = "  |  ".join(
                parte for parte in [reg.get("Lugar", ""), reg.get("Contacto", ""), reg.get("Dato", "")]
                if parte
            )
            lbl_sub = None
            if sublinea:
                lbl_sub = tk.Label(
                    info, text=sublinea, bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9), anchor=tk.W
                )
                lbl_sub.pack(fill=tk.X, pady=(3, 0))

            txt_fotos = (
                f"{total_fotos} fotografías vinculadas"
                if total_fotos > 1
                else ("1 fotografía vinculada" if total_fotos == 1 else "Sin fotografías")
            )
            lbl_fot = tk.Label(info, text=txt_fotos, bg=BG_CARD, fg=ACCENT, font=("Segoe UI", 8, "bold"))
            lbl_fot.pack(anchor=tk.W, pady=(3, 0))

            # Botones de acción rápida a la derecha
            right_actions = tk.Frame(card, bg=BG_CARD)
            right_actions.pack(side=tk.RIGHT, padx=(8, 0))

            ttk.Button(
                right_actions,
                text="Abrir ficha",
                style="Soft.TButton",
                command=lambda idx=indice_real: self._abrir_detalle(idx),
            ).pack(pady=(0, 4))

            ttk.Button(
                right_actions,
                text="Editar",
                style="Soft.TButton",
                command=lambda idx=indice_real: self._abrir_edicion(idx, None),
            ).pack()

            # Hover interactivo y clic en toda la tarjeta
            widgets_hover = [w for w in (card, info, top_row, lbl_titulo, lbl_sub, lbl_fot, right_actions) if w]

            def on_enter(_e, frame_card=card, items=widgets_hover):
                frame_card.config(bg=BG_CARD_HOVER, highlightbackground=ACCENT)
                for item in items:
                    item.config(bg=BG_CARD_HOVER)

            def on_leave(_e, frame_card=card, items=widgets_hover):
                frame_card.config(bg=BG_CARD, highlightbackground=BORDER_SUBTLE)
                for item in items:
                    item.config(bg=BG_CARD)

            for w in [card, img_box, lbl_img, info, top_row, lbl_titulo, lbl_fot] + ([lbl_sub] if lbl_sub else []):
                w.bind("<Button-1>", lambda _e, idx=indice_real: self._abrir_detalle(idx))
                w.bind("<Enter>", on_enter)
                w.bind("<Leave>", on_leave)

    def _entradas_de_persona(self, id_persona: str) -> list[tuple[int, dict[str, str]]]:
        objetivo = (id_persona or "").strip().upper()
        if not objetivo:
            return []
        coincidencias = [
            (i, r) for i, r in enumerate(self.registros)
            if (r.get("ID_Persona") or "").strip().upper() == objetivo
        ]
        coincidencias.sort(
            key=lambda par: (
                0 if parsear_fecha(par[1].get("Fecha", "")) else 1,
                parsear_fecha(par[1].get("Fecha", "")) or date.max,
                par[0],
            )
        )
        return coincidencias

    def _abrir_visor_foto(self, rutas_relativas: list[str], indice_inicial: int, padre: tk.Toplevel) -> None:
        if not rutas_relativas:
            return
        visor = tk.Toplevel(padre)
        visor.title("Visor de fotografía")
        visor.geometry("900x700")
        visor.configure(bg="#12161C")

        estado = {"idx": indice_inicial, "img_ref": None}

        top_bar = tk.Frame(visor, bg="#1B222C", height=44)
        top_bar.pack(fill=tk.X)
        lbl_nombre = tk.Label(top_bar, text="", bg="#1B222C", fg="#FFFFFF", font=("Segoe UI", 10, "bold"))
        lbl_nombre.pack(side=tk.LEFT, padx=14, pady=10)

        lbl_canvas = tk.Label(visor, bg="#12161C", fg="#CCCCCC")
        lbl_canvas.pack(fill=tk.BOTH, expand=True, padx=16, pady=12)

        def mostrar_actual():
            idx = estado["idx"] % len(rutas_relativas)
            estado["idx"] = idx
            ruta_abs = BASE_DIR / rutas_relativas[idx]
            lbl_nombre.config(text=f"{idx + 1} / {len(rutas_relativas)} — {ruta_abs.name}")

            if not ruta_abs.exists():
                lbl_canvas.config(image="", text="Archivo no encontrado")
                return

            w_max = max(visor.winfo_width() - 40, 640)
            h_max = max(visor.winfo_height() - 110, 480)
            try:
                if HAS_PIL:
                    img = Image.open(ruta_abs)
                    img = ImageOps.exif_transpose(img)
                    img.thumbnail((w_max, h_max))
                    photo = ImageTk.PhotoImage(img)
                    estado["img_ref"] = photo
                    lbl_canvas.config(image=photo, text="")
                else:
                    photo = tk.PhotoImage(file=str(ruta_abs))
                    estado["img_ref"] = photo
                    lbl_canvas.config(image=photo, text="")
            except Exception as exc:
                lbl_canvas.config(image="", text=f"No se pudo abrir la imagen: {exc}")

        nav = tk.Frame(visor, bg="#1B222C", height=46)
        nav.pack(fill=tk.X)

        def anterior(_e=None):
            estado["idx"] -= 1
            mostrar_actual()

        def siguiente(_e=None):
            estado["idx"] += 1
            mostrar_actual()

        if len(rutas_relativas) > 1:
            ttk.Button(nav, text="← Anterior", style="Soft.TButton", command=anterior).pack(side=tk.LEFT, padx=14, pady=8)
            ttk.Button(nav, text="Siguiente →", style="Soft.TButton", command=siguiente).pack(side=tk.LEFT, pady=8)
            visor.bind("<Left>", anterior)
            visor.bind("<Right>", siguiente)

        ttk.Button(nav, text="Cerrar", style="Soft.TButton", command=visor.destroy).pack(side=tk.RIGHT, padx=14, pady=8)
        visor.bind("<Escape>", lambda _e: visor.destroy())
        visor.after(80, mostrar_actual)

    def _abrir_edicion(self, indice: int, win_detalle: tk.Toplevel | None) -> None:
        reg = self.registros[indice]
        padre = win_detalle if (win_detalle is not None and win_detalle.winfo_exists()) else self.root
        win_edit = tk.Toplevel(padre)
        win_edit.title(f"Editar: {reg.get('Nombre', '')} ({reg.get('ID_Persona', '')})")
        win_edit.geometry("480x380")
        win_edit.configure(bg=BG_CARD)
        win_edit.transient(padre)
        win_edit.grab_set()

        frame = tk.Frame(win_edit, bg=BG_CARD, padx=16, pady=14)
        frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            frame,
            text=f"{reg.get('ID_Persona', '')} — {reg.get('Nombre', '')}",
            bg=BG_CARD,
            fg=TEXT_MAIN,
            font=("Segoe UI", 11, "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 12))

        campos_editables = [
            ("Edad", "Edad"),
            ("Fecha", "Fecha"),
            ("Lugar", "Lugar"),
            ("Contacto", "Contacto"),
            ("Dato", "Dato / notas"),
        ]
        vars_edit: dict[str, tk.StringVar] = {}

        for idx, (clave, etiqueta) in enumerate(campos_editables, start=1):
            tk.Label(frame, text=f"{etiqueta}:", bg=BG_CARD, fg=TEXT_MUTED).grid(
                row=idx, column=0, sticky=tk.W, padx=(0, 10), pady=5
            )
            var = tk.StringVar(value=reg.get(clave, ""))
            vars_edit[clave] = var
            ttk.Entry(frame, textvariable=var, width=38).grid(row=idx, column=1, sticky=tk.EW, pady=5)

        fila_ksf = len(campos_editables) + 1
        ksf_actual = (reg.get("KSF") or "").upper()
        var_k_edit = tk.BooleanVar(value="K" in ksf_actual)
        var_s_edit = tk.BooleanVar(value="S" in ksf_actual)
        var_f_edit = tk.BooleanVar(value="F" in ksf_actual)

        tk.Label(frame, text="KSF:", bg=BG_CARD, fg=TEXT_MUTED).grid(
            row=fila_ksf, column=0, sticky=tk.W, padx=(0, 10), pady=8
        )
        ksf_box = tk.Frame(frame, bg=BG_CARD)
        ksf_box.grid(row=fila_ksf, column=1, sticky=tk.W, pady=8)
        ttk.Checkbutton(ksf_box, text="K", variable=var_k_edit).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Checkbutton(ksf_box, text="S", variable=var_s_edit).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Checkbutton(ksf_box, text="F", variable=var_f_edit).pack(side=tk.LEFT)

        def guardar_cambios():
            ksf_nuevo = "".join(
                letra for letra, flag in (("K", var_k_edit.get()), ("S", var_s_edit.get()), ("F", var_f_edit.get()))
                if flag
            )
            for clave in ("Edad", "Fecha", "Lugar", "Contacto", "Dato"):
                reg[clave] = vars_edit[clave].get().strip()
            reg["KSF"] = ksf_nuevo

            self._sobrescribir_csv()
            self._refrescar_lista()
            self._mostrar_toast("Cambios guardados")
            win_edit.destroy()
            if win_detalle is not None and win_detalle.winfo_exists():
                self._abrir_detalle(indice, win_detalle)

        btns = tk.Frame(frame, bg=BG_CARD)
        btns.grid(row=fila_ksf + 1, column=0, columnspan=2, sticky=tk.EW, pady=(16, 0))
        ttk.Button(btns, text="Guardar cambios", style="Accent.TButton", command=guardar_cambios).pack(side=tk.LEFT)
        ttk.Button(btns, text="Cancelar", style="Soft.TButton", command=win_edit.destroy).pack(side=tk.RIGHT)

        frame.columnconfigure(1, weight=1)

    def _abrir_detalle(self, indice: int, ventana_previa: tk.Toplevel | None = None) -> None:
        if ventana_previa is not None and ventana_previa.winfo_exists():
            ventana_previa.destroy()

        reg = self.registros[indice]
        win = tk.Toplevel(self.root)
        win.title(f"Ficha: {reg.get('Nombre', 'Registro')} ({reg.get('ID_Persona', '')})")
        win.geometry("820x660")
        win.configure(bg=BG_APP)

        # Historial rápido de entradas con el mismo ID_Persona
        entradas_mismo_id = self._entradas_de_persona(reg.get("ID_Persona", ""))
        if len(entradas_mismo_id) > 1:
            hist_frame = tk.Frame(
                win, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=8
            )
            hist_frame.pack(fill=tk.X, padx=14, pady=(12, 0))

            tk.Label(
                hist_frame,
                text=f"Historial de {reg.get('ID_Persona', '')} ({len(entradas_mismo_id)} entradas)",
                bg=BG_CARD,
                fg=TEXT_MAIN,
                font=("Segoe UI", 9, "bold"),
            ).pack(anchor=tk.W, pady=(0, 4))

            for idx_entry, r_entry in entradas_mismo_id:
                fila_h = tk.Frame(hist_frame, bg=BG_CARD)
                fila_h.pack(fill=tk.X, pady=2)

                es_actual = idx_entry == indice
                marcar = "▶ " if es_actual else "• "
                fec_h = r_entry.get("Fecha") or "Sin fecha"
                lug_h = r_entry.get("Lugar") or ""
                ksf_h = f"[{r_entry['KSF']}]" if r_entry.get("KSF") else ""
                dato_h = r_entry.get("Dato") or ""

                resumen = f"{marcar}{fec_h}"
                if lug_h:
                    resumen += f" · {lug_h}"
                if ksf_h:
                    resumen += f" · {ksf_h}"
                if dato_h:
                    resumen += f" — {dato_h[:65]}{'...' if len(dato_h) > 65 else ''}"

                tk.Label(
                    fila_h,
                    text=resumen,
                    bg=BG_CARD,
                    font=("Segoe UI", 9, "bold" if es_actual else "normal"),
                    fg=ACCENT if es_actual else TEXT_MAIN,
                ).pack(side=tk.LEFT, fill=tk.X, expand=True, anchor=tk.W)

                if not es_actual:
                    ttk.Button(
                        fila_h,
                        text="Abrir",
                        style="Soft.TButton",
                        command=lambda target_idx=idx_entry, parent_win=win: self._abrir_detalle(target_idx, parent_win),
                    ).pack(side=tk.RIGHT, padx=(6, 0))

        top = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=14, pady=12)
        top.pack(fill=tk.X, padx=14, pady=(10, 0))

        for row_idx, campo in enumerate(["ID_Persona", "Nombre", "Edad", "Fecha", "Lugar", "Contacto", "Dato", "KSF"]):
            valor = reg.get(campo, "") or "—"
            tk.Label(top, text=f"{campo}:", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9, "bold")).grid(
                row=row_idx, column=0, sticky=tk.W, padx=(0, 10), pady=2
            )
            tk.Label(top, text=valor, bg=BG_CARD, fg=TEXT_MAIN, wraplength=540, justify=tk.LEFT).grid(
                row=row_idx, column=1, sticky=tk.W, pady=2
            )

        lugar_val = reg.get("Lugar", "").strip()
        if lugar_val.startswith(("http://", "https://")):
            ttk.Button(
                top, text="Abrir mapa", style="Soft.TButton",
                command=lambda u=lugar_val: webbrowser.open(u)
            ).grid(row=0, column=2, padx=10)

        # Galería interactiva (clic en foto abre visor grande)
        gal_frame = tk.Frame(
            win, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=10
        )
        gal_frame.pack(fill=tk.BOTH, expand=True, padx=14, pady=10)

        tk.Label(
            gal_frame,
            text="Fotografías del registro (clic sobre una foto para ampliarla)",
            bg=BG_CARD,
            fg=TEXT_MAIN,
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor=tk.W, pady=(0, 8))

        fotos_lista = [p for p in reg.get("Fotos", "").split("|") if p]
        if not fotos_lista:
            tk.Label(gal_frame, text="Este registro no tiene fotografías.", bg=BG_CARD, fg=TEXT_MUTED).pack(pady=20)
        else:
            grid_fotos = tk.Frame(gal_frame, bg=BG_CARD)
            grid_fotos.pack(fill=tk.BOTH, expand=True)
            cols = 3
            for i, ruta_rel in enumerate(fotos_lista):
                mini = self._crear_miniatura(ruta_rel, (195, 195))
                celda = tk.Frame(
                    grid_fotos,
                    bg=BG_APP,
                    highlightbackground=BORDER_SUBTLE,
                    highlightthickness=1,
                    padx=6,
                    pady=6,
                    cursor="hand2",
                )
                celda.grid(row=i // cols, column=i % cols, padx=6, pady=6)
                lbl = tk.Label(
                    celda,
                    text=Path(ruta_rel).name if not mini else "",
                    image=mini if mini else "",
                    bg=BG_APP,
                    cursor="hand2",
                )
                lbl.pack()
                lbl_cap = tk.Label(celda, text=Path(ruta_rel).name, bg=BG_APP, fg=TEXT_MUTED, font=("Segoe UI", 8))
                lbl_cap.pack(pady=(3, 0))

                for w_foto in (celda, lbl, lbl_cap):
                    w_foto.bind(
                        "<Button-1>",
                        lambda _e, lista=fotos_lista, idx_f=i, parent=win: self._abrir_visor_foto(lista, idx_f, parent),
                    )

        acciones = tk.Frame(win, bg=BG_APP, padx=14, pady=10)
        acciones.pack(fill=tk.X)

        def anadir_mas_fotos():
            nuevas = filedialog.askopenfilenames(
                parent=win,
                title="Añadir más fotos a esta persona",
                filetypes=[("Imágenes", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("Todos", "*.*")],
            )
            if nuevas:
                copiadas = self._copiar_fotos_a_carpeta(
                    [Path(x) for x in nuevas],
                    reg.get("ID_Persona") or self._siguiente_id_persona(),
                    reg.get("Fecha") or datetime.now().strftime("%Y-%m-%d"),
                )
                actuales = [p for p in reg.get("Fotos", "").split("|") if p]
                reg["Fotos"] = "|".join(actuales + copiadas)
                self._sobrescribir_csv()
                self._refrescar_lista()
                self._abrir_detalle(indice, win)

        def borrar_registro():
            if messagebox.askyesno("Confirmar", "¿Eliminar este registro de datos.csv?", parent=win):
                self.registros.pop(indice)
                self._sobrescribir_csv()
                self._refrescar_lista()
                self._mostrar_toast("Registro eliminado")
                win.destroy()

        ttk.Button(
            acciones, text="Editar registro", style="Accent.TButton",
            command=lambda: self._abrir_edicion(indice, win)
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(acciones, text="+ Añadir más fotos", style="Soft.TButton", command=anadir_mas_fotos).pack(side=tk.LEFT)
        ttk.Button(acciones, text="Eliminar registro", style="Soft.TButton", command=borrar_registro).pack(side=tk.RIGHT)


if __name__ == "__main__":
    root = tk.Tk()
    AppRegistro(root)
    root.mainloop()
