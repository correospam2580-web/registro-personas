import csv
import os
import shutil
import sys
import tkinter as tk
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import webbrowser

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent

FOTOS_DIR = BASE_DIR / "fotos"
CSV_FILE = BASE_DIR / "datos.csv"

COLUMNAS = ["Nombre", "Edad", "Fecha", "Lugar", "Contacto", "Dato", "KSF", "Fotos"]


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


class AppRegistro:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Registro de Personas - Base Local CSV")
        self.root.geometry("1220x720")
        self.root.minsize(1020, 600)

        FOTOS_DIR.mkdir(exist_ok=True)
        self._asegurar_csv()

        self.registros: list[dict[str, str]] = []
        self.fotos_pendientes: list[Path] = []
        self._refs_imagenes: list[ImageTk.PhotoImage | tk.PhotoImage] = []

        self._construir_interfaz()
        self._cargar_registros()

    def _asegurar_csv(self) -> None:
        if not CSV_FILE.exists():
            with open(CSV_FILE, mode="w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=COLUMNAS, delimiter=";")
                writer.writeheader()

    def _construir_interfaz(self) -> None:
        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Panel izquierdo: formulario de alta
        left_frame = ttk.Labelframe(main_pane, text=" Nuevo registro ", padding=12)
        main_pane.add(left_frame, weight=1)

        self.vars: dict[str, tk.StringVar] = {}
        campos_texto = [
            ("Nombre", "Nombre"),
            ("Edad", "Edad"),
            ("Fecha", "Fecha"),
            ("Lugar", "Lugar (texto o enlace mapa)"),
            ("Contacto", "Contacto (tel, @insta...)"),
            ("Dato", "Dato / notas"),
        ]

        for fila, (clave, etiqueta) in enumerate(campos_texto):
            ttk.Label(left_frame, text=f"{etiqueta}:").grid(
                row=fila, column=0, sticky=tk.W, pady=(0, 6), padx=(0, 8)
            )
            var = tk.StringVar()
            if clave == "Fecha":
                var.set(datetime.now().strftime("%Y-%m-%d"))
            self.vars[clave] = var
            entry = ttk.Entry(left_frame, textvariable=var, width=32)
            entry.grid(row=fila, column=1, sticky=tk.EW, pady=(0, 6))

        btn_hoy = ttk.Button(
            left_frame, text="Hoy", width=5,
            command=lambda: self.vars["Fecha"].set(datetime.now().strftime("%Y-%m-%d"))
        )
        btn_hoy.grid(row=2, column=2, padx=(4, 0), pady=(0, 6))

        # Casillas KSF (independientes: ninguna, una, varias o todas)
        fila_ksf = len(campos_texto)
        ttk.Label(left_frame, text="KSF:").grid(
            row=fila_ksf, column=0, sticky=tk.W, pady=(2, 8), padx=(0, 8)
        )
        ksf_frame = ttk.Frame(left_frame)
        ksf_frame.grid(row=fila_ksf, column=1, columnspan=2, sticky=tk.W, pady=(2, 8))

        self.var_k = tk.BooleanVar(value=False)
        self.var_s = tk.BooleanVar(value=False)
        self.var_f = tk.BooleanVar(value=False)

        ttk.Checkbutton(ksf_frame, text="K", variable=self.var_k).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Checkbutton(ksf_frame, text="S", variable=self.var_s).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Checkbutton(ksf_frame, text="F", variable=self.var_f).pack(side=tk.LEFT)

        # Selección de múltiples fotografías
        fila_fotos = fila_ksf + 1
        ttk.Label(left_frame, text="Fotografías:").grid(
            row=fila_fotos, column=0, sticky=tk.NW, pady=(2, 6), padx=(0, 8)
        )
        fotos_btn_frame = ttk.Frame(left_frame)
        fotos_btn_frame.grid(row=fila_fotos, column=1, columnspan=2, sticky=tk.EW, pady=(2, 6))

        ttk.Button(
            fotos_btn_frame, text="Añadir fotos...", command=self._seleccionar_fotos
        ).pack(side=tk.LEFT)
        ttk.Button(
            fotos_btn_frame, text="Limpiar fotos", command=self._limpiar_fotos_pendientes
        ).pack(side=tk.LEFT, padx=(6, 0))

        self.lbl_fotos_sel = ttk.Label(
            left_frame, text="Ninguna foto seleccionada", foreground="#555555"
        )
        self.lbl_fotos_sel.grid(
            row=fila_fotos + 1, column=1, columnspan=2, sticky=tk.W, pady=(0, 12)
        )

        # Botón guardar
        ttk.Button(
            left_frame, text="Guardar en CSV y carpeta fotos", command=self._guardar_registro
        ).grid(row=fila_fotos + 2, column=0, columnspan=3, sticky=tk.EW, ipady=6)

        if not HAS_PIL:
            ttk.Label(
                left_frame,
                text="Tip: instala 'pillow' para ver miniaturas JPG.",
                foreground="#8a5a00",
            ).grid(row=fila_fotos + 3, column=0, columnspan=3, sticky=tk.W, pady=(8, 0))

        left_frame.columnconfigure(1, weight=1)

        # Panel derecho: buscador, filtros, fechas, orden y lista de personas
        right_frame = ttk.Labelframe(main_pane, text=" Personas registradas (clic para ver todas las fotos) ", padding=10)
        main_pane.add(right_frame, weight=3)

        filtros_frame = ttk.Frame(right_frame)
        filtros_frame.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(filtros_frame, text="Buscar:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_buscar = tk.StringVar()
        self.var_buscar.trace_add("write", lambda *_: self._refrescar_lista())
        ttk.Entry(filtros_frame, textvariable=self.var_buscar, width=22).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Label(filtros_frame, text="KSF:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_ksf = tk.StringVar(value="Todos")
        combo_ksf = ttk.Combobox(
            filtros_frame,
            textvariable=self.var_filtro_ksf,
            values=["Todos", "Sin KSF", "Contiene K", "Contiene S", "Contiene F"],
            state="readonly",
            width=12,
        )
        combo_ksf.pack(side=tk.LEFT, padx=(0, 10))
        combo_ksf.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista())

        ttk.Button(
            filtros_frame, text="Recargar CSV", command=self._cargar_registros
        ).pack(side=tk.RIGHT)

        # Segunda fila de filtros: rango de fechas y orden cronológico
        fechas_frame = ttk.Frame(right_frame)
        fechas_frame.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(fechas_frame, text="Desde:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_fecha_desde = tk.StringVar()
        self.var_fecha_desde.trace_add("write", lambda *_: self._refrescar_lista())
        ttk.Entry(fechas_frame, textvariable=self.var_fecha_desde, width=12).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(fechas_frame, text="Hasta:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_fecha_hasta = tk.StringVar()
        self.var_fecha_hasta.trace_add("write", lambda *_: self._refrescar_lista())
        ttk.Entry(fechas_frame, textvariable=self.var_fecha_hasta, width=12).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            fechas_frame, text="Limpiar fechas", command=self._limpiar_fechas
        ).pack(side=tk.LEFT, padx=(0, 14))

        ttk.Label(fechas_frame, text="Orden:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_orden_fecha = tk.StringVar(value="Más antiguo → Más nuevo")
        combo_orden = ttk.Combobox(
            fechas_frame,
            textvariable=self.var_orden_fecha,
            values=["Más antiguo → Más nuevo", "Más nuevo → Más antiguo"],
            state="readonly",
            width=22,
        )
        combo_orden.pack(side=tk.LEFT)
        combo_orden.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista())

        # Contenedor scrollable para tarjetas de personas
        canvas_container = ttk.Frame(right_frame)
        canvas_container.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(canvas_container, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_container, orient=tk.VERTICAL, command=self.canvas.yview)
        self.lista_inner = ttk.Frame(self.canvas)

        self.lista_inner.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.canvas.create_window((0, 0), window=self.lista_inner, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _limpiar_fechas(self) -> None:
        self.var_fecha_desde.set("")
        self.var_fecha_hasta.set("")
        self._refrescar_lista()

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

    def _limpiar_fotos_pendientes(self) -> None:
        self.fotos_pendientes.clear()
        self._actualizar_etiqueta_fotos()

    def _actualizar_etiqueta_fotos(self) -> None:
        n = len(self.fotos_pendientes)
        if n == 0:
            self.lbl_fotos_sel.config(text="Ninguna foto seleccionada")
        else:
            nombres = ", ".join(p.name for p in self.fotos_pendientes[:3])
            extra = f" (+{n - 3} más)" if n > 3 else ""
            self.lbl_fotos_sel.config(text=f"{n} foto(s): {nombres}{extra}")

    def _copiar_fotos_a_carpeta(self, rutas_origen: list[Path], etiqueta_nombre: str) -> list[str]:
        rutas_relativas: list[str] = []
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        limpio = "".join(c if c.isalnum() else "_" for c in etiqueta_nombre).strip("_")[:20] or "registro"

        for idx, origen in enumerate(rutas_origen, start=1):
            if not origen.exists():
                continue
            ext = origen.suffix.lower() or ".jpg"
            destino = FOTOS_DIR / f"{marca}_{idx}_{limpio}{ext}"
            contador = 1
            while destino.exists():
                destino = FOTOS_DIR / f"{marca}_{idx}_{limpio}_{contador}{ext}"
                contador += 1
            shutil.copy2(origen, destino)
            rutas_relativas.append(f"fotos/{destino.name}")

        return rutas_relativas

    def _guardar_registro(self) -> None:
        nombre = self.vars["Nombre"].get().strip()
        if not nombre:
            messagebox.showwarning("Campo requerido", "Escribe al menos el nombre.")
            return

        fotos_guardadas = self._copiar_fotos_a_carpeta(self.fotos_pendientes, nombre)
        fila = {
            "Nombre": nombre,
            "Edad": self.vars["Edad"].get().strip(),
            "Fecha": self.vars["Fecha"].get().strip(),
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
        self._limpiar_fotos_pendientes()

        self._cargar_registros()
        messagebox.showinfo("Guardado", "Registro añadido a datos.csv y fotos guardadas.")

    def _cargar_registros(self) -> None:
        self._asegurar_csv()
        self.registros.clear()
        with open(CSV_FILE, mode="r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, delimiter=";")
            for row in reader:
                limpia = {col: (row.get(col) or "").strip() for col in COLUMNAS}
                if any(limpia.values()):
                    self.registros.append(limpia)
        self._refrescar_lista()

    def _sobrescribir_csv(self) -> None:
        with open(CSV_FILE, mode="w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNAS, delimiter=";")
            writer.writeheader()
            for reg in self.registros:
                writer.writerow({col: reg.get(col, "") for col in COLUMNAS})

    def _crear_miniatura(self, ruta_relativa: str, size: tuple[int, int] = (72, 72)):
        if not ruta_relativa:
            return None
        ruta_abs = BASE_DIR / ruta_relativa
        if not ruta_abs.exists():
            return None
        try:
            if HAS_PIL:
                img = Image.open(ruta_abs)
                img.thumbnail(size)
                photo = ImageTk.PhotoImage(img)
                self._refs_imagenes.append(photo)
                return photo
            elif ruta_abs.suffix.lower() in {".png", ".gif"}:
                photo = tk.PhotoImage(file=str(ruta_abs))
                self._refs_imagenes.append(photo)
                return photo
        except Exception:
            return None
        return None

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

        pares_filtrados: list[tuple[int, dict[str, str]]] = [
            (idx, reg) for idx, reg in enumerate(self.registros) if self._pasa_filtros(reg)
        ]

        descendente = self.var_orden_fecha.get().startswith("Más nuevo")

        def clave_orden(par: tuple[int, dict[str, str]]):
            idx, reg = par
            f = parsear_fecha(reg.get("Fecha", ""))
            if f is None:
                return (1, date.max if not descendente else date.min, idx)
            return (0, f, idx)

        pares_filtrados.sort(key=clave_orden, reverse=descendente)

        if not pares_filtrados:
            ttk.Label(
                self.lista_inner, text="No hay registros que coincidan.", foreground="#666666"
            ).pack(pady=20, padx=10)
            return

        for indice_real, reg in pares_filtrados:
            card = ttk.Frame(self.lista_inner, relief=tk.GROOVE, borderwidth=1, padding=8)
            card.pack(fill=tk.X, padx=4, pady=4)

            fotos_lista = [p for p in reg.get("Fotos", "").split("|") if p]
            total_fotos = len(fotos_lista)
            thumb = self._crear_miniatura(fotos_lista[0], (72, 72)) if fotos_lista else None

            lbl_img = ttk.Label(
                card,
                text="Sin foto" if not thumb else "",
                image=thumb if thumb else "",
                width=10 if not thumb else 0,
                anchor=tk.CENTER,
            )
            lbl_img.pack(side=tk.LEFT, padx=(0, 10))

            info = ttk.Frame(card)
            info.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            cabecera = f"{reg.get('Nombre', '')}"
            if reg.get("Edad"):
                cabecera += f"  ·  {reg['Edad']} años"
            if reg.get("Fecha"):
                cabecera += f"  ·  {reg['Fecha']}"
            if reg.get("KSF"):
                cabecera += f"  ·  [KSF: {reg['KSF']}]"

            ttk.Label(info, text=cabecera, font=("Segoe UI", 10, "bold")).pack(anchor=tk.W)

            sublinea = " | ".join(
                parte for parte in [reg.get("Lugar", ""), reg.get("Contacto", ""), reg.get("Dato", "")]
                if parte
            )
            if sublinea:
                ttk.Label(info, text=sublinea, foreground="#333333").pack(anchor=tk.W, pady=(2, 0))

            txt_fotos = (
                f"1 foto visible aquí (total: {total_fotos}) — Clic para ver todas"
                if total_fotos > 1
                else ("1 foto — Clic para ver ficha" if total_fotos == 1 else "Sin fotos — Clic para ver ficha")
            )
            ttk.Label(info, text=txt_fotos, foreground="#005a9e").pack(anchor=tk.W, pady=(2, 0))

            for w in (card, lbl_img, info):
                w.bind("<Button-1>", lambda _e, idx=indice_real: self._abrir_detalle(idx))
                for child in w.winfo_children():
                    child.bind("<Button-1>", lambda _e, idx=indice_real: self._abrir_detalle(idx))

    def _abrir_detalle(self, indice: int) -> None:
        reg = self.registros[indice]
        win = tk.Toplevel(self.root)
        win.title(f"Ficha: {reg.get('Nombre', 'Registro')}")
        win.geometry("760x560")

        top = ttk.Frame(win, padding=14)
        top.pack(fill=tk.X)

        for campo in ["Nombre", "Edad", "Fecha", "Lugar", "Contacto", "Dato", "KSF"]:
            valor = reg.get(campo, "") or "—"
            ttk.Label(top, text=f"{campo}:", font=("Segoe UI", 9, "bold")).grid(
                row=len(top.grid_slaves()) // 2, column=0, sticky=tk.W, padx=(0, 8), pady=2
            )
            ttk.Label(top, text=valor, wraplength=540, justify=tk.LEFT).grid(
                row=(len(top.grid_slaves()) - 1) // 2, column=1, sticky=tk.W, pady=2
            )

        lugar_val = reg.get("Lugar", "").strip()
        if lugar_val.startswith(("http://", "https://")):
            ttk.Button(
                top, text="Abrir ubicación en navegador",
                command=lambda u=lugar_val: webbrowser.open(u)
            ).grid(row=0, column=2, padx=10)

        # Galería con TODAS las fotos de esa persona
        gal_frame = ttk.Labelframe(win, text=" Todas las fotografías de este registro ", padding=10)
        gal_frame.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 10))

        fotos_lista = [p for p in reg.get("Fotos", "").split("|") if p]
        if not fotos_lista:
            ttk.Label(gal_frame, text="Este registro no tiene fotografías.", foreground="#666666").pack(pady=20)
        else:
            grid_fotos = ttk.Frame(gal_frame)
            grid_fotos.pack(fill=tk.BOTH, expand=True)
            cols = 3
            for i, ruta_rel in enumerate(fotos_lista):
                mini = self._crear_miniatura(ruta_rel, (190, 190))
                celda = ttk.Frame(grid_fotos, padding=4)
                celda.grid(row=i // cols, column=i % cols, padx=6, pady=6)
                lbl = ttk.Label(celda, text=Path(ruta_rel).name if not mini else "", image=mini if mini else "")
                lbl.pack()
                ttk.Label(celda, text=Path(ruta_rel).name, foreground="#555555").pack()

        acciones = ttk.Frame(win, padding=(14, 0, 14, 14))
        acciones.pack(fill=tk.X)

        def anadir_mas_fotos():
            nuevas = filedialog.askopenfilenames(
                parent=win,
                title="Añadir más fotos a esta persona",
                filetypes=[("Imágenes", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("Todos", "*.*")],
            )
            if nuevas:
                copiadas = self._copiar_fotos_a_carpeta([Path(x) for x in nuevas], reg.get("Nombre", "persona"))
                actuales = [p for p in reg.get("Fotos", "").split("|") if p]
                reg["Fotos"] = "|".join(actuales + copiadas)
                self._sobrescribir_csv()
                self._refrescar_lista()
                win.destroy()
                self._abrir_detalle(indice)

        def borrar_registro():
            if messagebox.askyesno("Confirmar", "¿Eliminar este registro de datos.csv?", parent=win):
                self.registros.pop(indice)
                self._sobrescribir_csv()
                self._refrescar_lista()
                win.destroy()

        ttk.Button(acciones, text="Añadir más fotos", command=anadir_mas_fotos).pack(side=tk.LEFT)
        ttk.Button(acciones, text="Eliminar registro", command=borrar_registro).pack(side=tk.RIGHT)


if __name__ == "__main__":
    root = tk.Tk()
    AppRegistro(root)
    root.mainloop()
