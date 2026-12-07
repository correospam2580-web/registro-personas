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

COLUMNAS = ["ID_Persona", "Nombre", "Edad", "Fecha", "Lugar", "Contacto", "Dato", "KSF", "Fotos"]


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
        self.root.title("Registro de Personas - Base Local CSV")
        self.root.geometry("1240x730")
        self.root.minsize(1040, 620)

        FOTOS_DIR.mkdir(exist_ok=True)

        self.registros: list[dict[str, str]] = []
        self.fotos_pendientes: list[Path] = []
        self._refs_imagenes: list[ImageTk.PhotoImage | tk.PhotoImage] = []
        self.coincidencia_actual: dict[str, str] | None = None
        self.forzar_nuevo_id: bool = False

        self._construir_interfaz()
        self._cargar_registros()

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
        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Panel izquierdo: formulario de alta
        left_frame = ttk.Labelframe(main_pane, text=" Nuevo registro ", padding=12)
        main_pane.add(left_frame, weight=1)

        # Fila superior: ID de persona asignado / sugerido
        id_bar = ttk.Frame(left_frame)
        id_bar.grid(row=0, column=0, columnspan=3, sticky=tk.EW, pady=(0, 8))
        ttk.Label(id_bar, text="ID Persona:", font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        self.lbl_id_persona = ttk.Label(id_bar, text="PER-0001", font=("Segoe UI", 9, "bold"), foreground="#005a9e")
        self.lbl_id_persona.pack(side=tk.LEFT, padx=(6, 10))
        ttk.Button(id_bar, text="ID nuevo", command=self._pedir_id_nuevo).pack(side=tk.RIGHT)

        # Aviso cuando ya existe alguien con ese nombre o contacto
        self.match_frame = ttk.Labelframe(left_frame, text=" Persona ya registrada ", padding=8)
        self.match_frame.grid(row=1, column=0, columnspan=3, sticky=tk.EW, pady=(0, 8))
        self.match_frame.grid_remove()

        self.lbl_match_info = ttk.Label(self.match_frame, text="", wraplength=270, justify=tk.LEFT)
        self.lbl_match_info.pack(anchor=tk.W)

        match_btns = ttk.Frame(self.match_frame)
        match_btns.pack(fill=tk.X, pady=(6, 0))
        ttk.Button(
            match_btns, text="Rellenar (Nombre, Edad, Contacto, Notas, Foto)",
            command=self._aplicar_coincidencia
        ).pack(side=tk.LEFT)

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
            ttk.Label(left_frame, text=f"{etiqueta}:").grid(
                row=fila, column=0, sticky=tk.W, pady=(0, 6), padx=(0, 8)
            )
            var = tk.StringVar()
            if clave == "Fecha":
                var.set(datetime.now().strftime("%Y-%m-%d"))
            if clave in ("Nombre", "Contacto"):
                var.trace_add("write", lambda *_: self._comprobar_coincidencia())
            self.vars[clave] = var
            entry = ttk.Entry(left_frame, textvariable=var, width=32)
            entry.grid(row=fila, column=1, sticky=tk.EW, pady=(0, 6))

        btn_hoy = ttk.Button(
            left_frame, text="Hoy", width=5,
            command=lambda: self.vars["Fecha"].set(datetime.now().strftime("%Y-%m-%d"))
        )
        btn_hoy.grid(row=offset_filas + 2, column=2, padx=(4, 0), pady=(0, 6))

        # Casillas KSF (independientes: ninguna, una, varias o todas)
        fila_ksf = offset_filas + len(campos_texto)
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
            left_frame, text="Ninguna foto seleccionada", foreground="#555555", wraplength=270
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

        # Panel derecho: buscador, filtros, fechas, orden, contador y lista de personas
        right_frame = ttk.Labelframe(main_pane, text=" Personas registradas (clic para ver todas las fotos) ", padding=10)
        main_pane.add(right_frame, weight=3)

        filtros_frame = ttk.Frame(right_frame)
        filtros_frame.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(filtros_frame, text="Buscar:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_buscar = tk.StringVar()
        self.var_buscar.trace_add("write", lambda *_: self._refrescar_lista())
        ttk.Entry(filtros_frame, textvariable=self.var_buscar, width=20).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(filtros_frame, text="KSF:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_ksf = tk.StringVar(value="Todos")
        combo_ksf = ttk.Combobox(
            filtros_frame,
            textvariable=self.var_filtro_ksf,
            values=["Todos", "Sin KSF", "Contiene K", "Contiene S", "Contiene F"],
            state="readonly",
            width=12,
        )
        combo_ksf.pack(side=tk.LEFT, padx=(0, 8))
        combo_ksf.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista())

        ttk.Button(
            filtros_frame, text="Copia de seguridad", command=self._hacer_copia_seguridad
        ).pack(side=tk.RIGHT, padx=(6, 0))

        ttk.Button(
            filtros_frame, text="Recargar CSV", command=self._cargar_registros
        ).pack(side=tk.RIGHT)

        # Segunda fila de filtros: rango de fechas y orden cronológico
        fechas_frame = ttk.Frame(right_frame)
        fechas_frame.pack(fill=tk.X, pady=(0, 6))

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

        # Barra de estado / contador de registros filtrados + limpiar todo
        estado_frame = ttk.Frame(right_frame)
        estado_frame.pack(fill=tk.X, pady=(0, 6))
        self.lbl_contador = ttk.Label(
            estado_frame, text="Mostrando 0 de 0 registros", font=("Segoe UI", 9, "bold"), foreground="#333333"
        )
        self.lbl_contador.pack(side=tk.LEFT)

        ttk.Button(
            estado_frame, text="Limpiar todos los filtros", command=self._limpiar_todos_filtros
        ).pack(side=tk.LEFT, padx=(12, 0))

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

        messagebox.showinfo(
            "Copia de seguridad creada",
            f"Copia guardada en:\n{destino_dir}\n\nIncluye datos.csv y la carpeta fotos/.",
        )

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
        messagebox.showinfo("Guardado", f"Guardado con {id_persona} en datos.csv y carpeta fotos.")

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
                foreground="#005a9e",
            )
        else:
            self.lbl_contador.config(
                text=f"Mostrando {len(pares_filtrados)} de {total_registros} registros",
                foreground="#333333",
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

            cabecera = f"[{reg.get('ID_Persona', '')}] {reg.get('Nombre', '')}"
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

    def _abrir_edicion(self, indice: int, win_detalle: tk.Toplevel) -> None:
        reg = self.registros[indice]
        win_edit = tk.Toplevel(win_detalle)
        win_edit.title(f"Editar registro: {reg.get('Nombre', '')} ({reg.get('ID_Persona', '')})")
        win_edit.geometry("460x360")
        win_edit.transient(win_detalle)
        win_edit.grab_set()

        frame = ttk.Frame(win_edit, padding=14)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(
            frame,
            text=f"{reg.get('ID_Persona', '')} — {reg.get('Nombre', '')}",
            font=("Segoe UI", 10, "bold"),
        ).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 10))

        campos_editables = [
            ("Edad", "Edad"),
            ("Fecha", "Fecha"),
            ("Lugar", "Lugar"),
            ("Contacto", "Contacto"),
            ("Dato", "Dato / notas"),
        ]
        vars_edit: dict[str, tk.StringVar] = {}

        for idx, (clave, etiqueta) in enumerate(campos_editables, start=1):
            ttk.Label(frame, text=f"{etiqueta}:").grid(
                row=idx, column=0, sticky=tk.W, padx=(0, 8), pady=4
            )
            var = tk.StringVar(value=reg.get(clave, ""))
            vars_edit[clave] = var
            ttk.Entry(frame, textvariable=var, width=38).grid(
                row=idx, column=1, sticky=tk.EW, pady=4
            )

        fila_ksf = len(campos_editables) + 1
        ksf_actual = (reg.get("KSF") or "").upper()
        var_k_edit = tk.BooleanVar(value="K" in ksf_actual)
        var_s_edit = tk.BooleanVar(value="S" in ksf_actual)
        var_f_edit = tk.BooleanVar(value="F" in ksf_actual)

        ttk.Label(frame, text="KSF:").grid(row=fila_ksf, column=0, sticky=tk.W, padx=(0, 8), pady=6)
        ksf_box = ttk.Frame(frame)
        ksf_box.grid(row=fila_ksf, column=1, sticky=tk.W, pady=6)
        ttk.Checkbutton(ksf_box, text="K", variable=var_k_edit).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Checkbutton(ksf_box, text="S", variable=var_s_edit).pack(side=tk.LEFT, padx=(0, 12))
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
            win_edit.destroy()
            win_detalle.destroy()
            self._abrir_detalle(indice)

        btns = ttk.Frame(frame)
        btns.grid(row=fila_ksf + 1, column=0, columnspan=2, sticky=tk.EW, pady=(14, 0))
        ttk.Button(btns, text="Guardar cambios", command=guardar_cambios).pack(side=tk.LEFT)
        ttk.Button(btns, text="Cancelar", command=win_edit.destroy).pack(side=tk.RIGHT)

        frame.columnconfigure(1, weight=1)

    def _abrir_detalle(self, indice: int, ventana_previa: tk.Toplevel | None = None) -> None:
        if ventana_previa is not None and ventana_previa.winfo_exists():
            ventana_previa.destroy()

        reg = self.registros[indice]
        win = tk.Toplevel(self.root)
        win.title(f"Ficha: {reg.get('Nombre', 'Registro')} ({reg.get('ID_Persona', '')})")
        win.geometry("780x620")

        # Historial rápido de entradas con el mismo ID_Persona
        entradas_mismo_id = self._entradas_de_persona(reg.get("ID_Persona", ""))
        if len(entradas_mismo_id) > 1:
            hist_frame = ttk.Labelframe(
                win,
                text=f" Historial de {reg.get('ID_Persona', '')} ({len(entradas_mismo_id)} entradas) ",
                padding=8,
            )
            hist_frame.pack(fill=tk.X, padx=14, pady=(10, 0))

            for idx_entry, r_entry in entradas_mismo_id:
                fila_h = ttk.Frame(hist_frame)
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

                ttk.Label(
                    fila_h,
                    text=resumen,
                    font=("Segoe UI", 9, "bold" if es_actual else "normal"),
                    foreground="#005a9e" if es_actual else "#222222",
                ).pack(side=tk.LEFT, fill=tk.X, expand=True, anchor=tk.W)

                if not es_actual:
                    ttk.Button(
                        fila_h,
                        text="Abrir",
                        width=7,
                        command=lambda target_idx=idx_entry, parent_win=win: self._abrir_detalle(target_idx, parent_win),
                    ).pack(side=tk.RIGHT, padx=(6, 0))

        top = ttk.Frame(win, padding=14)
        top.pack(fill=tk.X)

        for campo in ["ID_Persona", "Nombre", "Edad", "Fecha", "Lugar", "Contacto", "Dato", "KSF"]:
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
                win.destroy()

        ttk.Button(acciones, text="Editar registro", command=lambda: self._abrir_edicion(indice, win)).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(acciones, text="Añadir más fotos", command=anadir_mas_fotos).pack(side=tk.LEFT)
        ttk.Button(acciones, text="Eliminar registro", command=borrar_registro).pack(side=tk.RIGHT)


if __name__ == "__main__":
    root = tk.Tk()
    AppRegistro(root)
    root.mainloop()
