import calendar
import csv
import json
import os
import re
import shutil
import sys
import tempfile
import tkinter as tk
import uuid
import webbrowser
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from PIL import Image, ImageGrab, ImageOps, ImageTk
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent

FOTOS_DIR = BASE_DIR / "fotos"
CUARENTENA_FOTOS_DIR = BASE_DIR / "cuarentena_fotos"
CSV_FILE = BASE_DIR / "datos.csv"
AJUSTES_FILE = BASE_DIR / "ajustes.json"

COLUMNAS = [
    "ID_Persona",
    "Nombre",
    "Ubicacion",
    "Edad",
    "Fecha",
    "Lugar",
    "Mapa",
    "Notas_Ubicacion",
    "Contacto",
    "Dato",
    "Valoracion",
    "Repetirias",
    "KSF",
    "Fotos",
]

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
WARN_BG = "#FEF7E0"
WARN_FG = "#8A5A00"


def normalizar_texto(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip().lower())


def limpiar_etiqueta_lugar(texto: str) -> str:
    return re.sub(r"\s*📍\s*$", "", (texto or "")).strip()


def parsear_contacto(texto: str) -> dict[str, str]:
    datos = {"instagram": "", "telefono": "", "snapchat": "", "otro": ""}
    raw = (texto or "").strip()
    if not raw:
        return datos

    partes = [p.strip() for p in re.split(r"\s*[·|]\s*", raw) if p.strip()]
    hubo_prefijo = False
    sobrantes: list[str] = []

    for parte in partes:
        m_ig = re.match(r"^(?:ig|insta|instagram)\s*:\s*(.+)$", parte, re.IGNORECASE)
        m_tel = re.match(r"^(?:tel|telf|teléfono|telefono|tlf|móvil|movil)\s*:\s*(.+)$", parte, re.IGNORECASE)
        m_snap = re.match(r"^(?:snap|snapchat|sc)\s*:\s*(.+)$", parte, re.IGNORECASE)
        m_otro = re.match(r"^(?:otro|other)\s*:\s*(.+)$", parte, re.IGNORECASE)
        if m_ig:
            datos["instagram"] = m_ig.group(1).strip()
            hubo_prefijo = True
        elif m_tel:
            datos["telefono"] = m_tel.group(1).strip()
            hubo_prefijo = True
        elif m_snap:
            datos["snapchat"] = m_snap.group(1).strip()
            hubo_prefijo = True
        elif m_otro:
            datos["otro"] = m_otro.group(1).strip()
            hubo_prefijo = True
        else:
            sobrantes.append(parte)

    if hubo_prefijo:
        if sobrantes:
            datos["otro"] = " · ".join([datos["otro"], *sobrantes]) if datos["otro"] else " · ".join(sobrantes)
        return datos

    if raw.startswith("@"):
        datos["instagram"] = raw
    elif re.fullmatch(r"[+\d\s\-().]{6,}", raw):
        datos["telefono"] = raw
    else:
        datos["otro"] = raw
    return datos


def componer_contacto(instagram: str, telefono: str, snapchat: str, otro: str = "") -> str:
    partes: list[str] = []
    ig = (instagram or "").strip()
    tel = (telefono or "").strip()
    snap = (snapchat or "").strip()
    ot = (otro or "").strip()

    if ig:
        if not ig.startswith("@") and " " not in ig and "instagram.com" not in ig.lower():
            ig = f"@{ig}"
        partes.append(f"IG: {ig}")
    if tel:
        partes.append(f"Tel: {tel}")
    if snap:
        partes.append(f"Snap: {snap}")
    if ot:
        partes.append(f"Otro: {ot}")

    return " · ".join(partes)


def normalizar_url_mapa(valor: str) -> str:
    txt = (valor or "").strip()
    if not txt:
        return ""
    lower = txt.lower()
    if lower.startswith(("javascript:", "data:", "file:", "vbscript:")):
        return ""
    if txt.startswith(("http://", "https://")):
        return txt
    if re.match(r"^(www\.|maps\.google\.|goo\.gl/maps|maps\.app\.goo\.gl)", lower):
        return f"https://{txt}"
    return ""


def extraer_coordenadas_texto(texto: str) -> tuple[float, float] | None:
    raw = (texto or "").strip()
    if not raw:
        return None
    patrones = [
        r"@(-?\d+\.\d+),\s*(-?\d+\.\d+)",
        r"[?&]q=(-?\d+\.\d+),\s*(-?\d+\.\d+)",
        r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)",
        r"(?<!\d)(-?\d{1,2}\.\d{2,}),\s*(-?\d{1,3}\.\d{2,})(?!\d)",
    ]
    for pat in patrones:
        m = re.search(pat, raw)
        if m:
            lat = float(m.group(1))
            lon = float(m.group(2))
            if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                return lat, lon
    return None


def formatear_coordenadas(coords: tuple[float, float] | None) -> str:
    if coords is None:
        return ""
    return f"{coords[0]:.6f}, {coords[1]:.6f}"


def resolver_ruta_foto_segura(ruta_relativa: str) -> Path | None:
    raw = (ruta_relativa or "").strip().replace("\\", "/")
    if not raw:
        return None
    p_rel = Path(raw)
    if p_rel.is_absolute() or ".." in p_rel.parts:
        return None
    base_res = BASE_DIR.resolve()
    fotos_res = FOTOS_DIR.resolve()
    objetivo = (base_res / p_rel).resolve()
    try:
        objetivo.relative_to(fotos_res)
    except ValueError:
        return None
    return objetivo


def parsear_fecha(valor: str) -> date | None:
    texto = (valor or "").strip()
    if not texto:
        return None
    formatos = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y")
    for fmt in formatos:
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return None


def formatear_fecha_visible(d: date | None = None) -> str:
    objetivo = d or date.today()
    return objetivo.strftime("%d/%m/%Y")


def formatear_fecha_archivo(valor: str) -> str:
    f = parsear_fecha(valor)
    if f:
        return f.strftime("%Y-%m-%d")
    limpio = re.sub(r"[^0-9A-Za-z_-]", "", (valor or "").strip())
    return limpio or datetime.now().strftime("%Y-%m-%d")


def formatear_tamano_bytes(num_bytes: int) -> str:
    val = float(max(0, num_bytes))
    for unidad in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unidad == "GB":
            return f"{val:.0f} B" if unidad == "B" else f"{val:.1f} {unidad}"
        val /= 1024.0
    return f"{num_bytes} B"


def es_anio_nacimiento(num: int) -> bool:
    return 1900 <= num <= date.today().year


def parsear_cumpleanos_o_nacimiento(valor: str) -> tuple[str, date | None, tuple[int, int] | None, int | None]:
    texto = (valor or "").strip()
    if not texto:
        return "otro", None, None, None

    f_exacta = parsear_fecha(texto)
    if f_exacta is not None and es_anio_nacimiento(f_exacta.year):
        return "fecha", f_exacta, (f_exacta.month, f_exacta.year), f_exacta.year

    m_ma = re.fullmatch(r"(\d{1,2})[-/.](\d{4})", texto)
    if m_ma:
        mes = int(m_ma.group(1))
        anio = int(m_ma.group(2))
        if 1 <= mes <= 12 and es_anio_nacimiento(anio):
            return "mes_anio", None, (mes, anio), anio

    m_am = re.fullmatch(r"(\d{4})[-/.](\d{1,2})", texto)
    if m_am:
        anio = int(m_am.group(1))
        mes = int(m_am.group(2))
        if 1 <= mes <= 12 and es_anio_nacimiento(anio):
            return "mes_anio", None, (mes, anio), anio

    if re.fullmatch(r"\d{4}", texto):
        anio = int(texto)
        if es_anio_nacimiento(anio):
            return "anio", None, None, anio

    if re.fullmatch(r"\d{4}[-–]\d{4}", texto):
        a1, a2 = [int(x) for x in re.split(r"[-–]", texto)]
        if es_anio_nacimiento(a1) and es_anio_nacimiento(a2):
            return "rango_anios", None, None, max(a1, a2)

    if re.fullmatch(r"\d{1,3}", texto):
        return "edad", None, None, None

    return "otro", None, None, None


def edad_desde_fecha_cumple(f_cumple: date, fecha_ref: date | None = None) -> int:
    ref = fecha_ref or date.today()
    edad = ref.year - f_cumple.year
    if (ref.month, ref.day) < (f_cumple.month, f_cumple.day):
        edad -= 1
    return max(0, edad)


def edad_desde_mes_anio(mes: int, anio: int, fecha_ref: date | None = None) -> int:
    ref = fecha_ref or date.today()
    edad = ref.year - anio
    if ref.month < mes:
        edad -= 1
    return max(0, edad)


def edad_desde_anio(anio: int, fecha_ref: date | None = None) -> int:
    ref = fecha_ref or date.today()
    return max(0, ref.year - anio)


def rango_anios_desde_edad(edad: int, fecha_ref: date | None = None) -> tuple[int, int]:
    ref = fecha_ref or date.today()
    anio_cumplido = ref.year - edad
    anio_sin_cumplir = anio_cumplido - 1
    return anio_sin_cumplir, anio_cumplido


def alternar_edad_o_anio_con_memoria(
    valor_actual: str,
    valor_previo_guardado: str | None = None,
    fecha_ref: date | None = None,
) -> tuple[str, str | None]:
    limpio = (valor_actual or "").strip()
    previo = (valor_previo_guardado or "").strip() or None

    if previo:
        m_prev = re.fullmatch(r"(\d{1,3})(?:\s*años?)?", limpio, re.IGNORECASE)
        if m_prev and limpio != previo:
            return previo, None
        if re.fullmatch(r"\d{4}[-–]\d{4}", limpio):
            return previo, None

    if not previo and re.fullmatch(r"\d{4}[-–]\d{4}", limpio):
        return limpio.replace("–", "-"), None

    tipo, f_cumple, mes_anio, anio = parsear_cumpleanos_o_nacimiento(limpio)

    if tipo == "fecha" and f_cumple is not None:
        return str(edad_desde_fecha_cumple(f_cumple, fecha_ref)), limpio

    if tipo == "mes_anio" and mes_anio is not None:
        m_num, a_num = mes_anio
        return str(edad_desde_mes_anio(m_num, a_num, fecha_ref)), limpio

    if tipo == "anio" and anio is not None:
        return str(edad_desde_anio(anio, fecha_ref)), limpio

    if tipo == "edad":
        edad_num = int(limpio)
        if 0 <= edad_num <= 125:
            anio_min, anio_max = rango_anios_desde_edad(edad_num, fecha_ref)
            return f"{anio_min}-{anio_max}", limpio

    return limpio, previo


def formatear_edad_o_anio_card(valor: str, fecha_ref: date | None = None) -> str:
    limpio = (valor or "").strip()
    if not limpio:
        return ""
    tipo, f_cumple, mes_anio, anio = parsear_cumpleanos_o_nacimiento(limpio)
    if tipo == "fecha" and f_cumple is not None:
        ed = edad_desde_fecha_cumple(f_cumple, fecha_ref)
        return f"{f_cumple.strftime('%d/%m/%Y')} ({ed} años)"
    if tipo == "mes_anio" and mes_anio is not None:
        m_num, a_num = mes_anio
        ed = edad_desde_mes_anio(m_num, a_num, fecha_ref)
        return f"{m_num:02d}/{a_num} ({ed} años)"
    if tipo == "anio" and anio is not None:
        return str(anio)
    if tipo == "rango_anios":
        return limpio.replace("-", "–")
    if tipo == "edad":
        return f"{limpio} años"
    return limpio


def descripcion_detallada_edad_o_anio(valor: str, fecha_ref: date | None = None) -> str:
    limpio = (valor or "").strip()
    if not limpio:
        return "—"
    tipo, f_cumple, mes_anio, anio = parsear_cumpleanos_o_nacimiento(limpio)
    if tipo == "fecha" and f_cumple is not None:
        ed = edad_desde_fecha_cumple(f_cumple, fecha_ref)
        return f"Cumpleaños {f_cumple.strftime('%d/%m/%Y')} ({ed} años)"
    if tipo == "mes_anio" and mes_anio is not None:
        m_num, a_num = mes_anio
        ed = edad_desde_mes_anio(m_num, a_num, fecha_ref)
        return f"Nacimiento {m_num:02d}/{a_num} ({ed} años)"
    if tipo == "anio" and anio is not None:
        edad_est = edad_desde_anio(anio, fecha_ref)
        return f"Año {anio} (unos {edad_est} años)"
    if tipo == "edad":
        edad_num = int(limpio)
        anio_min, anio_max = rango_anios_desde_edad(edad_num, fecha_ref)
        return f"{edad_num} años (posible nacimiento {anio_min}–{anio_max})"
    if tipo == "rango_anios":
        return f"Posible nacimiento {limpio.replace('-', '–')}"
    return limpio


def coincide_filtro_edad_o_anio(valor_registro: str, filtro_raw: str, fecha_ref: date | None = None) -> bool:
    filtro_txt = (filtro_raw or "").strip()
    if not filtro_txt:
        return True
    valor = (valor_registro or "").strip()
    if not valor:
        return False

    filtro_compacto = re.sub(r"\s+", "", filtro_txt)
    if filtro_compacto.lower() in valor.lower():
        return True

    anios_reg: set[int] = set()
    edades_reg: set[int] = set()

    tipo, f_cumple, mes_anio, anio = parsear_cumpleanos_o_nacimiento(valor)
    if tipo == "fecha" and f_cumple is not None:
        anios_reg.add(f_cumple.year)
        edades_reg.add(edad_desde_fecha_cumple(f_cumple, fecha_ref))
    elif tipo == "mes_anio" and mes_anio is not None:
        m_num, a_num = mes_anio
        anios_reg.add(a_num)
        edades_reg.add(edad_desde_mes_anio(m_num, a_num, fecha_ref))
    elif tipo == "anio" and anio is not None:
        anios_reg.add(anio)
        edades_reg.add(edad_desde_anio(anio, fecha_ref))
    elif tipo == "rango_anios" and re.fullmatch(r"\d{4}[-–]\d{4}", valor):
        a1, a2 = [int(x) for x in re.split(r"[-–]", valor)]
        for a in range(min(a1, a2), max(a1, a2) + 1):
            anios_reg.add(a)
            edades_reg.add(edad_desde_anio(a, fecha_ref))
    elif tipo == "edad":
        ed = int(valor)
        edades_reg.add(ed)
        a_min, a_max = rango_anios_desde_edad(ed, fecha_ref)
        anios_reg.update({a_min, a_max})

    m_rango = re.fullmatch(r"(\d{1,4})[-–](\d{1,4})", filtro_compacto)
    if m_rango:
        n1, n2 = int(m_rango.group(1)), int(m_rango.group(2))
        lo, hi = min(n1, n2), max(n1, n2)
        if lo >= 1900 and hi >= 1900:
            return any(lo <= a <= hi for a in anios_reg)
        return any(lo <= e <= hi for e in edades_reg)

    if re.fullmatch(r"\d{1,4}", filtro_compacto):
        num_f = int(filtro_compacto)
        if es_anio_nacimiento(num_f):
            return num_f in anios_reg
        return num_f in edades_reg

    return False


def construir_ksf_texto(tiene_k: bool, tiene_s: bool, var_s: str, tiene_f: bool, var_f: str) -> str:
    partes: list[str] = []
    if tiene_k:
        partes.append("K")
    if tiene_s:
        s_limpio = (var_s or "S").strip().upper()
        partes.append(s_limpio if s_limpio in {"S", "SH", "SM"} else "S")
    if tiene_f:
        f_limpio = (var_f or "F").strip().upper()
        partes.append(f_limpio if f_limpio in {"F", "FM", "FH"} else "F")
    return "-".join(partes)


def parsear_ksf_texto(ksf_raw: str) -> tuple[bool, bool, str, bool, str]:
    txt = (ksf_raw or "").strip().upper()
    tiene_k = bool(re.search(r"(?:^|[-,\s/])K(?:$|[-,\s/])", txt)) or txt == "K"

    tiene_s = False
    var_s = "S"
    for cand in ("SH", "SM", "S"):
        if re.search(rf"(?:^|[-,\s/]){cand}(?:$|[-,\s/])", txt) or cand in txt.replace("-", " ").split():
            tiene_s = True
            var_s = cand
            break

    tiene_f = False
    var_f = "F"
    for cand in ("FM", "FH", "F"):
        if re.search(rf"(?:^|[-,\s/]){cand}(?:$|[-,\s/])", txt) or cand in txt.replace("-", " ").split():
            tiene_f = True
            var_f = cand
            break

    return tiene_k, tiene_s, var_s, tiene_f, var_f


def posicionar_ventana_en_clic(
    win: tk.Toplevel,
    ancho: int,
    alto: int,
    widget_ref: tk.Misc | None = None,
    centrar_en_puntero: bool = False,
) -> None:
    try:
        px, py = win.winfo_pointerxy()
    except tk.TclError:
        px, py = 300, 250

    if widget_ref is not None:
        try:
            wx = widget_ref.winfo_rootx()
            wy = widget_ref.winfo_rooty()
            wh = widget_ref.winfo_height()
            if abs(px - wx) > 500 or abs(py - wy) > 500:
                px = wx + 12
                py = wy + wh + 6
        except tk.TclError:
            pass

    if centrar_en_puntero:
        pos_x = px - (ancho // 2)
        pos_y = py - (alto // 2)
    else:
        pos_x = px - (ancho // 2)
        pos_y = py + 12

    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()

    if pos_x + ancho > sw - 12:
        pos_x = sw - ancho - 12
    if pos_x < 12:
        pos_x = 12

    if pos_y + alto > sh - 40:
        pos_y = py - alto - 12
    if pos_y < 12:
        pos_y = 12

    win.geometry(f"{ancho}x{alto}+{pos_x}+{pos_y}")


class SelectorCalendario(tk.Toplevel):
    MESES = [
        "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
        "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
    ]

    def __init__(self, padre: tk.Misc, var_destino: tk.StringVar, widget_boton: tk.Misc | None = None):
        super().__init__(padre)
        self.title("Elegir fecha")
        self.resizable(False, False)
        self.configure(bg=BG_CARD)
        self.var_destino = var_destino
        self.widget_boton = widget_boton

        inicial = parsear_fecha(var_destino.get()) or date.today()
        self.anio = inicial.year
        self.mes = inicial.month
        self.dia_sel = inicial.day

        self._construir()
        self._render_dias()

        self.transient(padre.winfo_toplevel())
        posicionar_ventana_en_clic(self, 285, 295, self.widget_boton, centrar_en_puntero=False)
        self.grab_set()
        self.bind("<Escape>", lambda _e: self.destroy())

    def _construir(self) -> None:
        nav = tk.Frame(self, bg=BG_CARD, padx=10, pady=8)
        nav.pack(fill=tk.X)

        ttk.Button(nav, text="◀ Año", style="Soft.TButton", command=lambda: self._cambiar_anio(-1)).pack(side=tk.LEFT)
        ttk.Button(nav, text="◀", style="Soft.TButton", command=lambda: self._cambiar_mes(-1)).pack(side=tk.LEFT, padx=(4, 0))

        self.lbl_titulo = tk.Label(
            nav, text="", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 10, "bold"), width=18
        )
        self.lbl_titulo.pack(side=tk.LEFT, padx=8)

        ttk.Button(nav, text="▶", style="Soft.TButton", command=lambda: self._cambiar_mes(1)).pack(side=tk.LEFT)
        ttk.Button(nav, text="Año ▶", style="Soft.TButton", command=lambda: self._cambiar_anio(1)).pack(side=tk.LEFT, padx=(4, 0))

        dias_semana = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do"]
        cab = tk.Frame(self, bg=BG_CARD, padx=10)
        cab.pack(fill=tk.X)
        for d in dias_semana:
            tk.Label(cab, text=d, bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8, "bold"), width=4).pack(side=tk.LEFT, padx=1)

        self.grid_dias = tk.Frame(self, bg=BG_CARD, padx=10, pady=6)
        self.grid_dias.pack()

        pie = tk.Frame(self, bg=BG_APP, padx=10, pady=6)
        pie.pack(fill=tk.X)
        ttk.Button(pie, text="Hoy", style="Soft.TButton", command=self._elegir_hoy).pack(side=tk.LEFT)
        ttk.Button(pie, text="Cerrar", style="Soft.TButton", command=self.destroy).pack(side=tk.RIGHT)

    def _cambiar_mes(self, delta: int) -> None:
        nuevo_mes = self.mes + delta
        if nuevo_mes < 1:
            self.mes = 12
            self.anio -= 1
        elif nuevo_mes > 12:
            self.mes = 1
            self.anio += 1
        else:
            self.mes = nuevo_mes
        self._render_dias()

    def _cambiar_anio(self, delta: int) -> None:
        self.anio = max(1900, min(2100, self.anio + delta))
        self._render_dias()

    def _elegir_hoy(self) -> None:
        self.var_destino.set(formatear_fecha_visible(date.today()))
        self.destroy()

    def _seleccionar_dia(self, dia: int) -> None:
        elegida = date(self.anio, self.mes, dia)
        self.var_destino.set(formatear_fecha_visible(elegida))
        self.destroy()

    def _render_dias(self) -> None:
        for w in self.grid_dias.winfo_children():
            w.destroy()

        self.lbl_titulo.config(text=f"{self.MESES[self.mes - 1]} {self.anio}")
        max_dia = calendar.monthrange(self.anio, self.mes)[1]
        dia_activo = min(self.dia_sel, max_dia)
        hoy = date.today()

        cal = calendar.Calendar(firstweekday=0)
        for r_idx, semana in enumerate(cal.monthdayscalendar(self.anio, self.mes)):
            for c_idx, dia in enumerate(semana):
                if dia == 0:
                    tk.Label(self.grid_dias, text="", bg=BG_CARD, width=4).grid(row=r_idx, column=c_idx, padx=1, pady=1)
                    continue
                es_hoy = (self.anio == hoy.year and self.mes == hoy.month and dia == hoy.day)
                es_sel = (dia == dia_activo)
                bg_btn = ACCENT if es_sel else (ACCENT_SOFT if es_hoy else BG_APP)
                fg_btn = "#FFFFFF" if es_sel else (ACCENT if es_hoy else TEXT_MAIN)

                btn = tk.Label(
                    self.grid_dias,
                    text=str(dia),
                    bg=bg_btn,
                    fg=fg_btn,
                    font=("Segoe UI", 9, "bold" if (es_sel or es_hoy) else "normal"),
                    width=4,
                    pady=4,
                    cursor="hand2",
                )
                btn.grid(row=r_idx, column=c_idx, padx=1, pady=1)
                btn.bind("<Button-1>", lambda _e, d=dia: self._seleccionar_dia(d))


class AppRegistro:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Registro de Personas")
        self.root.geometry("1380x820")
        self.root.minsize(1120, 680)
        self.root.configure(bg=BG_APP)

        FOTOS_DIR.mkdir(exist_ok=True)

        self.ajustes = self._cargar_ajustes()
        self.registros: list[dict[str, str]] = []
        self._conteo_por_id: dict[str, int] = {}
        self.fotos_pendientes: list[Path] = []
        self._archivos_temporales: list[Path] = []
        self._refs_imagenes: list[ImageTk.PhotoImage | tk.PhotoImage] = []
        self._refs_preview_form: list[ImageTk.PhotoImage | tk.PhotoImage] = []
        self._cache_miniaturas: dict[tuple[str, int, tuple[int, int]], ImageTk.PhotoImage | tk.PhotoImage] = {}
        self.pagina_actual: int = 1
        self.items_por_pagina: int = int(self.ajustes.get("items_por_pagina", 30))
        self._canvases_desplazables: list[tuple[tk.Misc, tk.Canvas]] = []
        self.candidatos_lugar_form: list[dict[str, str]] = []
        self.entry_lugar_form: ttk.Entry | None = None
        self.entry_buscar: ttk.Entry | None = None
        self.coincidencia_actual: dict[str, str] | None = None
        self.candidatos_sugeridos: list[dict[str, str]] = []
        self.id_fijado: str | None = None
        self.forzar_nuevo_id: bool = False
        self._aplicando_sugerencia: bool = False
        self._toast_after_id: str | None = None
        self._debounce_lista_id: str | None = None
        self._debounce_nombre_id: str | None = None
        self._debounce_lugar_id: str | None = None
        self._ultimo_hash_backup: str = ""
        self._valor_previo_edad_form: str | None = None
        self.entry_nombre: ttk.Entry | None = None
        self._ultimos_registros_filtrados: list[dict[str, str]] = []

        self._configurar_estilos()
        self._construir_interfaz()
        self._cargar_registros()
        self._actualizar_contador_backups()
        self.root.protocol("WM_DELETE_WINDOW", self._al_cerrar)

        # Atajos globales
        self.root.bind_all("<Control-s>", lambda _e: (self._guardar_registro(), "break")[1])
        self.root.bind_all("<Control-S>", lambda _e: (self._guardar_registro(), "break")[1])
        self.root.bind_all("<Control-f>", lambda _e: self._enfocar_buscador())
        self.root.bind_all("<Control-F>", lambda _e: self._enfocar_buscador())
        self.root.bind_all("<Control-l>", lambda _e: self._atajo_limpiar_filtros())
        self.root.bind_all("<Control-L>", lambda _e: self._atajo_limpiar_filtros())
        self.root.bind_all("<Control-n>", lambda _e: (self._limpiar_formulario(enfocar_nombre=True), "break")[1])
        self.root.bind_all("<Control-N>", lambda _e: (self._limpiar_formulario(enfocar_nombre=True), "break")[1])
        self.root.bind_all("<Control-b>", lambda _e: (self._abrir_gestor_backups(), "break")[1])
        self.root.bind_all("<Control-B>", lambda _e: (self._abrir_gestor_backups(), "break")[1])
        self.root.bind_all("<Control-m>", lambda _e: (self._abrir_visor_mapa_filtros(self._ultimos_registros_filtrados, self.btn_ver_mapa), "break")[1])
        self.root.bind_all("<Control-M>", lambda _e: (self._abrir_visor_mapa_filtros(self._ultimos_registros_filtrados, self.btn_ver_mapa), "break")[1])
        self.root.bind_all("<Control-Shift-V>", lambda _e: (self._pegar_foto_portapapeles(), "break")[1])
        self.root.bind_all("<Control-r>", lambda _e: (self._cargar_registros(), "break")[1])
        self.root.bind_all("<Control-R>", lambda _e: (self._cargar_registros(), "break")[1])
        self.root.bind_all("<Alt-Left>", lambda _e: (self._cambiar_pagina(-1), "break")[1])
        self.root.bind_all("<Alt-Right>", lambda _e: (self._cambiar_pagina(1), "break")[1])
        self.root.bind_all("<Escape>", self._atajo_escape, add="+")

    def _atajo_escape(self, _event=None) -> str | None:
        if hasattr(self, "sugerencias_frame") and self.sugerencias_frame.winfo_ismapped():
            self.sugerencias_frame.grid_remove()
            return "break"
        if hasattr(self, "sugerencias_lugar_frame") and self.sugerencias_lugar_frame.winfo_ismapped():
            self.sugerencias_lugar_frame.grid_remove()
            return "break"
        return None

    def _enfocar_buscador(self) -> str:
        if self.entry_buscar is not None and self.entry_buscar.winfo_exists():
            self.entry_buscar.focus_set()
            self.entry_buscar.select_range(0, tk.END)
        return "break"

    def _atajo_limpiar_filtros(self) -> str:
        self._limpiar_todos_filtros()
        self._mostrar_toast("Filtros limpiados (Ctrl+L)")
        return "break"

    def _listar_carpetas_backup(self) -> list[Path]:
        if not BASE_DIR.exists():
            return []
        carpetas = [
            p for p in BASE_DIR.iterdir()
            if p.is_dir() and re.match(r"^backup_\d{4}-\d{2}-\d{2}(?:[_-].+)?$", p.name)
        ]
        carpetas.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return carpetas

    def _actualizar_contador_backups(self) -> None:
        if not hasattr(self, "lbl_backups_count"):
            return
        n = len(self._listar_carpetas_backup())
        self.lbl_backups_count.config(text=f"Backups: {n}")

    def _calcular_tamano_carpeta(self, carpeta: Path) -> int:
        total = 0
        try:
            for root_dir, _dirs, files in os.walk(carpeta):
                for fn in files:
                    try:
                        total += (Path(root_dir) / fn).stat().st_size
                    except OSError:
                        pass
        except OSError:
            pass
        return total

    def _quitar_solo_lectura_rmtree(self, func, path, _exc_info):
        try:
            os.chmod(path, 0o700)
            func(path)
        except Exception:
            pass

    def _borrar_carpeta_backup_segura(self, carpeta: Path) -> bool:
        try:
            shutil.rmtree(carpeta, onerror=self._quitar_solo_lectura_rmtree)
            return not carpeta.exists()
        except Exception:
            return False

    def _abrir_carpeta_en_explorador(self, carpeta: Path) -> None:
        carpeta.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(carpeta))  # type: ignore[attr-defined]
            else:
                webbrowser.open(carpeta.as_uri())
        except Exception as exc:
            self._mostrar_toast(f"No se pudo abrir la carpeta: {exc}", es_error=True)

    def _abrir_menu_copia_seguridad(self) -> None:
        if not hasattr(self, "btn_copia_seguridad") or not self.btn_copia_seguridad.winfo_exists():
            return
        menu = tk.Menu(self.root, tearoff=0, bg=BG_CARD, fg=TEXT_MAIN, activebackground=ACCENT_SOFT, activeforeground=ACCENT)
        menu.add_command(label="Hacer copia de seguridad", command=lambda: self._hacer_copia_seguridad(silenciosa=False))
        menu.add_command(label="Gestor de backups (Ctrl+B)", command=self._abrir_gestor_backups)
        try:
            x = self.btn_copia_seguridad.winfo_rootx()
            y = self.btn_copia_seguridad.winfo_rooty() + self.btn_copia_seguridad.winfo_height()
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _abrir_gestor_backups(self) -> None:
        win_bk = tk.Toplevel(self.root)
        win_bk.title("Gestor de copias de seguridad")
        win_bk.geometry("690x430")
        win_bk.minsize(540, 320)
        win_bk.configure(bg=BG_APP)
        win_bk.transient(self.root)
        win_bk.grab_set()
        win_bk.bind("<Escape>", lambda _e: win_bk.destroy())

        top = tk.Frame(win_bk, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=10)
        top.pack(fill=tk.X, padx=12, pady=(10, 6))
        tk.Label(top, text="Carpetas backup_*", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 11, "bold")).pack(side=tk.LEFT)
        lbl_info = tk.Label(top, text="", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9))
        lbl_info.pack(side=tk.LEFT, padx=(10, 0))
        ttk.Button(top, text="Abrir carpeta backups", style="Soft.TButton", command=lambda: self._abrir_carpeta_en_explorador(BASE_DIR)).pack(side=tk.RIGHT)

        tree_frame = tk.Frame(win_bk, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=8, pady=8)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))

        cols = ("carpeta", "fecha", "tamano")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="extended", height=12)
        tree.heading("carpeta", text="Carpeta")
        tree.heading("fecha", text="Última modificación")
        tree.heading("tamano", text="Tamaño")
        tree.column("carpeta", width=330, anchor=tk.W)
        tree.column("fecha", width=180, anchor=tk.W)
        tree.column("tamano", width=110, anchor=tk.E)

        sb = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        mapa_items: dict[str, Path] = {}

        def cargar_lista():
            tree.delete(*tree.get_children())
            mapa_items.clear()
            carpetas = self._listar_carpetas_backup()
            for idx, p in enumerate(carpetas):
                iid = str(idx)
                mapa_items[iid] = p
                st = p.stat()
                fec = datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M:%S")
                tam = formatear_tamano_bytes(self._calcular_tamano_carpeta(p))
                tree.insert("", tk.END, iid=iid, values=(p.name, fec, tam))
            limite = int(self.ajustes.get("max_backups", 10))
            lbl_info.config(text=f"{len(carpetas)} copia(s) · límite: {'sin límite' if limite <= 0 else limite}")
            self._actualizar_contador_backups()
            if carpetas:
                tree.selection_set("0")

        def restaurar_seleccionada():
            sel = tree.selection()
            if len(sel) != 1:
                messagebox.showinfo("Restaurar backup", "Selecciona exactamente una carpeta para restaurar.", parent=win_bk)
                return
            carpeta = mapa_items.get(sel[0])
            if carpeta is None or not carpeta.exists():
                return
            csv_bk = carpeta / "datos.csv"
            if not csv_bk.exists():
                messagebox.showerror("Backup incompleto", f"La carpeta '{carpeta.name}' no contiene datos.csv.", parent=win_bk)
                return
            if not messagebox.askyesno(
                "Confirmar restauración",
                f"Se va a crear antes una copia de seguridad del estado actual y luego se restaurará:\n\n"
                f"• {csv_bk}\n• Carpeta fotos/ (si existe en el backup)\n\n¿Continuar?",
                parent=win_bk,
            ):
                return
            self._hacer_copia_seguridad(silenciosa=True)
            try:
                shutil.copy2(csv_bk, CSV_FILE)
                fotos_bk = carpeta / "fotos"
                if fotos_bk.exists() and fotos_bk.is_dir():
                    FOTOS_DIR.mkdir(parents=True, exist_ok=True)
                    for item in fotos_bk.iterdir():
                        dest = FOTOS_DIR / item.name
                        if item.is_dir():
                            if dest.exists():
                                shutil.rmtree(dest, onerror=self._quitar_solo_lectura_rmtree)
                            shutil.copytree(item, dest)
                        else:
                            shutil.copy2(item, dest)
            except Exception as exc:
                messagebox.showerror("Error al restaurar", f"No se pudo restaurar el backup:\n{exc}", parent=win_bk)
                return

            self._cache_miniaturas.clear()
            self._cargar_registros()
            cargar_lista()
            self._mostrar_toast(f"Restaurado desde {carpeta.name}")

        def borrar_seleccionadas():
            sel = tree.selection()
            if not sel:
                return
            objetivos = [mapa_items[i] for i in sel if i in mapa_items]
            if not objetivos:
                return
            nombres = "\n".join(f"• {p.name}" for p in objetivos[:10])
            extra = f"\n... y {len(objetivos) - 10} más" if len(objetivos) > 10 else ""
            if not messagebox.askyesno(
                "Borrar backups",
                f"¿Eliminar permanentemente {len(objetivos)} carpeta(s)?\n\n{nombres}{extra}",
                parent=win_bk,
            ):
                return
            fallos: list[str] = []
            for p in objetivos:
                if not self._borrar_carpeta_backup_segura(p):
                    fallos.append(p.name)
            cargar_lista()
            if fallos:
                self._mostrar_toast(f"No se pudieron borrar: {', '.join(fallos[:3])}", es_aviso=True)
            else:
                self._mostrar_toast(f"Borrada(s) {len(objetivos)} carpeta(s) de backup")

        pie = tk.Frame(win_bk, bg=BG_APP, padx=12, pady=8)
        pie.pack(fill=tk.X, side=tk.BOTTOM)
        ttk.Button(pie, text="Restaurar seleccionada", style="Accent.TButton", command=restaurar_seleccionada).pack(side=tk.LEFT)
        ttk.Button(pie, text="Borrar seleccionada(s)", style="Soft.TButton", command=borrar_seleccionadas).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(pie, text="Actualizar", style="Soft.TButton", command=cargar_lista).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(pie, text="Cerrar", style="Soft.TButton", command=win_bk.destroy).pack(side=tk.RIGHT)

        cargar_lista()

    def _obtener_fotos_referenciadas_en_csv(self) -> set[Path]:
        referenciadas: set[Path] = set()
        for reg in self.registros:
            for rel in (reg.get("Fotos") or "").split("|"):
                rel_clean = rel.strip()
                if not rel_clean:
                    continue
                res = resolver_ruta_foto_segura(rel_clean)
                if res is not None:
                    referenciadas.add(res.resolve())
        return referenciadas

    def _detectar_fotos_huerfanas(self) -> list[Path]:
        if not FOTOS_DIR.exists():
            return []
        refs = self._obtener_fotos_referenciadas_en_csv()
        huerfanas: list[Path] = []
        for archivo in FOTOS_DIR.iterdir():
            if not archivo.is_file():
                continue
            if archivo.resolve() not in refs:
                huerfanas.append(archivo)
        huerfanas.sort(key=lambda p: p.name.lower())
        return huerfanas

    def _abrir_limpieza_fotos_huerfanas(self, padre: tk.Misc | None = None) -> None:
        win_hu = tk.Toplevel(padre or self.root)
        win_hu.title("Fotos huérfanas (cuarentena)")
        win_hu.geometry("700x430")
        win_hu.minsize(540, 320)
        win_hu.configure(bg=BG_APP)
        win_hu.transient(padre.winfo_toplevel() if padre is not None else self.root)
        win_hu.grab_set()
        win_hu.bind("<Escape>", lambda _e: win_hu.destroy())

        top = tk.Frame(win_hu, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=10)
        top.pack(fill=tk.X, padx=12, pady=(10, 6))
        tk.Label(top, text="Archivos en fotos/ sin referencia en datos.csv", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 11, "bold")).pack(side=tk.LEFT)
        lbl_res = tk.Label(top, text="", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9))
        lbl_res.pack(side=tk.LEFT, padx=(10, 0))
        ttk.Button(top, text="Abrir cuarentena", style="Soft.TButton", command=lambda: self._abrir_carpeta_en_explorador(CUARENTENA_FOTOS_DIR)).pack(side=tk.RIGHT)

        tree_frame = tk.Frame(win_hu, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=8, pady=8)
        tree_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))

        cols = ("archivo", "fecha", "tamano")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="extended", height=12)
        tree.heading("archivo", text="Archivo")
        tree.heading("fecha", text="Modificado")
        tree.heading("tamano", text="Tamaño")
        tree.column("archivo", width=350, anchor=tk.W)
        tree.column("fecha", width=165, anchor=tk.W)
        tree.column("tamano", width=110, anchor=tk.E)

        sb = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        mapa_archivos: dict[str, Path] = {}

        def cargar_huerfanas():
            tree.delete(*tree.get_children())
            mapa_archivos.clear()
            huerfanas = self._detectar_fotos_huerfanas()
            total_bytes = 0
            for idx, p in enumerate(huerfanas):
                iid = str(idx)
                mapa_archivos[iid] = p
                st = p.stat()
                total_bytes += st.st_size
                fec = datetime.fromtimestamp(st.st_mtime).strftime("%d/%m/%Y %H:%M")
                tree.insert("", tk.END, iid=iid, values=(p.name, fec, formatear_tamano_bytes(st.st_size)))
            lbl_res.config(text=f"{len(huerfanas)} archivo(s) · {formatear_tamano_bytes(total_bytes)}")
            if huerfanas:
                tree.selection_set(tree.get_children())

        def mover_a_cuarentena(solo_seleccionadas: bool):
            if solo_seleccionadas:
                objetivos = [mapa_archivos[i] for i in tree.selection() if i in mapa_archivos]
            else:
                objetivos = list(mapa_archivos.values())
            if not objetivos:
                return

            sello = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            destino_dir = CUARENTENA_FOTOS_DIR / sello
            destino_dir.mkdir(parents=True, exist_ok=True)

            movidas = 0
            fallos: list[str] = []
            for p in objetivos:
                if not p.exists():
                    continue
                destino = destino_dir / p.name
                if destino.exists():
                    n = 2
                    while (destino_dir / f"{p.stem}_{n}{p.suffix}").exists():
                        n += 1
                    destino = destino_dir / f"{p.stem}_{n}{p.suffix}"
                try:
                    shutil.move(str(p), str(destino))
                    movidas += 1
                except Exception:
                    fallos.append(p.name)

            self._cache_miniaturas.clear()
            cargar_huerfanas()
            if fallos:
                self._mostrar_toast(f"Movidas {movidas}; fallaron: {', '.join(fallos[:3])}", es_aviso=True)
            else:
                self._mostrar_toast(f"Movidas {movidas} foto(s) a cuarentena_fotos/{sello}")

        pie = tk.Frame(win_hu, bg=BG_APP, padx=12, pady=8)
        pie.pack(fill=tk.X, side=tk.BOTTOM)
        ttk.Button(pie, text="Mover seleccionadas a cuarentena", style="Accent.TButton", command=lambda: mover_a_cuarentena(True)).pack(side=tk.LEFT)
        ttk.Button(pie, text="Mover todas a cuarentena", style="Soft.TButton", command=lambda: mover_a_cuarentena(False)).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(pie, text="Reescanear", style="Soft.TButton", command=cargar_huerfanas).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(pie, text="Cerrar", style="Soft.TButton", command=win_hu.destroy).pack(side=tk.RIGHT)

        cargar_huerfanas()

    def _buscar_registro_por_row_id(self, row_id: str | None) -> dict[str, str] | None:
        if not row_id:
            return None
        return next((r for r in self.registros if r.get("_row_id") == row_id), None)

    def _invalidar_cache_conteo(self) -> None:
        conteo: dict[str, int] = {}
        for r in self.registros:
            pid = (r.get("ID_Persona") or "").strip().upper()
            if pid:
                conteo[pid] = conteo.get(pid, 0) + 1
        self._conteo_por_id = conteo

    def _programar_refresco_lista(self, delay_ms: int = 120) -> None:
        if self._debounce_lista_id:
            self.root.after_cancel(self._debounce_lista_id)
        self._debounce_lista_id = self.root.after(delay_ms, self._refrescar_lista_debounced)

    def _refrescar_lista_debounced(self) -> None:
        self._debounce_lista_id = None
        self.pagina_actual = 1
        self._refrescar_lista()

    def _programar_coincidencia_nombre(self, delay_ms: int = 120) -> None:
        if self._aplicando_sugerencia:
            return
        if self._debounce_nombre_id:
            self.root.after_cancel(self._debounce_nombre_id)
        self._debounce_nombre_id = self.root.after(delay_ms, self._comprobar_coincidencia_debounced)

    def _comprobar_coincidencia_debounced(self) -> None:
        self._debounce_nombre_id = None
        self._comprobar_coincidencia()

    def _programar_sugerencias_lugar(self, delay_ms: int = 120) -> None:
        if self._aplicando_sugerencia:
            return
        if self._debounce_lugar_id:
            self.root.after_cancel(self._debounce_lugar_id)
        self._debounce_lugar_id = self.root.after(delay_ms, self._al_escribir_lugar_form_debounced)

    def _al_escribir_lugar_form_debounced(self) -> None:
        self._debounce_lugar_id = None
        self._al_escribir_lugar_form(desde_teclado=True)

    def _cancelar_timers_pendientes(self) -> None:
        for attr in ("_toast_after_id", "_debounce_lista_id", "_debounce_nombre_id", "_debounce_lugar_id"):
            tid = getattr(self, attr, None)
            if tid:
                try:
                    self.root.after_cancel(tid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _cargar_ajustes(self) -> dict[str, object]:
        por_defecto: dict[str, object] = {
            "estilo_sugerencia": "completa",
            "items_por_pagina": 30,
            "max_backups": 10,
        }
        if not AJUSTES_FILE.exists():
            return por_defecto
        try:
            with open(AJUSTES_FILE, mode="r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                estilo = data.get("estilo_sugerencia")
                if estilo in {"completa", "corta"}:
                    por_defecto["estilo_sugerencia"] = estilo
                if isinstance(data.get("items_por_pagina"), int) and data["items_por_pagina"] in {10, 30, 50, 100}:
                    por_defecto["items_por_pagina"] = data["items_por_pagina"]
                if isinstance(data.get("max_backups"), int) and data["max_backups"] >= 0:
                    por_defecto["max_backups"] = data["max_backups"]
        except Exception:
            pass
        return por_defecto

    def _guardar_ajustes(self) -> None:
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=BASE_DIR,
                prefix=".ajustes_",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                json.dump(self.ajustes, tmp, indent=2, ensure_ascii=False)
                tmp.flush()
                os.fsync(tmp.fileno())
                tmp_path = Path(tmp.name)
            os.replace(tmp_path, AJUSTES_FILE)
        except Exception as exc:
            self._mostrar_toast(f"No se pudieron guardar los ajustes: {exc}", es_aviso=True)

    def _abrir_ajustes(self) -> None:
        win_aj = tk.Toplevel(self.root)
        win_aj.title("Ajustes")
        win_aj.geometry("480x365")
        win_aj.resizable(False, False)
        win_aj.configure(bg=BG_CARD)
        win_aj.transient(self.root)
        win_aj.grab_set()
        win_aj.bind("<Escape>", lambda _e: win_aj.destroy())

        box = tk.Frame(win_aj, bg=BG_CARD, padx=16, pady=14)
        box.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            box,
            text="Lista de sugerencias al escribir nombre",
            bg=BG_CARD,
            fg=TEXT_MAIN,
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor=tk.W, pady=(0, 8))

        estilo_var = tk.StringVar(value=str(self.ajustes.get("estilo_sugerencia", "completa")))

        ttk.Radiobutton(
            box,
            text="Completa:  Dani Granada (PER-0012)  ·  2006  ·  @dani_gr  ·  3 reg.",
            variable=estilo_var,
            value="completa",
        ).pack(anchor=tk.W, pady=(0, 6))

        ttk.Radiobutton(
            box,
            text="Corta:  Dani Granada · (PER-0012) · @dani_gr",
            variable=estilo_var,
            value="corta",
        ).pack(anchor=tk.W, pady=(0, 14))

        fila_bk = tk.Frame(box, bg=BG_CARD)
        fila_bk.pack(fill=tk.X, pady=(0, 14))
        tk.Label(
            fila_bk,
            text="Máximo de backups (0 = sin límite):",
            bg=BG_CARD,
            fg=TEXT_MAIN,
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.LEFT)
        max_bk_var = tk.StringVar(value=str(self.ajustes.get("max_backups", 10)))
        ttk.Combobox(
            fila_bk,
            textvariable=max_bk_var,
            values=["0", "5", "10", "20", "50"],
            state="readonly",
            width=6,
        ).pack(side=tk.LEFT, padx=(8, 0))

        ttk.Separator(box, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 12))

        tk.Label(
            box,
            text="Mantenimiento",
            bg=BG_CARD,
            fg=TEXT_MAIN,
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor=tk.W, pady=(0, 8))

        fila_mant = tk.Frame(box, bg=BG_CARD)
        fila_mant.pack(fill=tk.X, pady=(0, 12))
        ttk.Button(
            fila_mant,
            text="Fotos huérfanas",
            style="Soft.TButton",
            command=lambda: self._abrir_limpieza_fotos_huerfanas(win_aj),
        ).pack(side=tk.LEFT)
        ttk.Button(
            fila_mant,
            text="Reordenar IDs (temp)",
            style="Soft.TButton",
            command=lambda: (win_aj.destroy(), self._reordenar_ids_manual_temporal()),
        ).pack(side=tk.LEFT, padx=(8, 0))

        def aplicar_y_cerrar():
            self.ajustes["estilo_sugerencia"] = estilo_var.get()
            self.ajustes["max_backups"] = int(max_bk_var.get())
            self._guardar_ajustes()
            self._comprobar_coincidencia()
            self._mostrar_toast("Ajustes guardados")
            win_aj.destroy()

        btns = tk.Frame(box, bg=BG_CARD)
        btns.pack(fill=tk.X, side=tk.BOTTOM)
        ttk.Button(btns, text="Guardar", style="Accent.TButton", command=aplicar_y_cerrar).pack(side=tk.LEFT)
        ttk.Button(btns, text="Cancelar", style="Soft.TButton", command=win_aj.destroy).pack(side=tk.RIGHT)

    def _formatear_linea_sugerencia(self, cand: dict[str, str]) -> str:
        pid = (cand.get("ID_Persona") or "").strip()
        r_nom = (cand.get("Nombre") or "").strip()
        r_ubi = (cand.get("Ubicacion") or "").strip()
        r_edad = (cand.get("Edad") or "").strip()
        r_con = (cand.get("Contacto") or "").strip()
        n_ent = int(cand.get("_total_entradas") or "1")

        nombre_ubic = f"{r_nom} {r_ubi}".strip() if r_ubi else r_nom
        estilo = str(self.ajustes.get("estilo_sugerencia", "completa"))

        if estilo == "corta":
            partes: list[str] = []
            if nombre_ubic:
                partes.append(nombre_ubic)
            if pid:
                partes.append(f"({pid})")
            if r_con:
                partes.append(r_con)
            return " · ".join(partes)

        partes = [f"{nombre_ubic} ({pid})".strip() if pid else nombre_ubic]
        if r_edad:
            partes.append(r_edad)
        if r_con:
            partes.append(r_con)
        if n_ent > 1:
            partes.append(f"{n_ent} reg.")
        return "  ·  ".join(p for p in partes if p)

    def _buscar_sugerencias_lugar(self, texto: str, limite: int = 8) -> list[dict[str, str]]:
        q = normalizar_texto(limpiar_etiqueta_lugar(texto))
        if not q:
            return []

        tokens = [t for t in q.split(" ") if t]
        agrupado: dict[tuple[str, str, str, str], dict[str, object]] = {}

        for reg in reversed(self.registros):
            lugar_raw = limpiar_etiqueta_lugar(reg.get("Lugar") or "")
            if not lugar_raw:
                continue

            nom_raw = (reg.get("Nombre") or "").strip()
            ubi_raw = (reg.get("Ubicacion") or "").strip()
            pid_raw = (reg.get("ID_Persona") or "").strip().upper()
            mapa_raw = normalizar_url_mapa(reg.get("Mapa") or "")
            notas_raw = (reg.get("Notas_Ubicacion") or "").strip()

            lugar_norm = normalizar_texto(lugar_raw)
            combinado = normalizar_texto(f"{lugar_raw} {nom_raw} {ubi_raw} {notas_raw} {pid_raw}")

            if q not in combinado and not all(tok in combinado for tok in tokens):
                continue

            clave_sitio = (
                lugar_norm,
                pid_raw or normalizar_texto(nom_raw),
                normalizar_texto(mapa_raw),
                normalizar_texto(notas_raw),
            )

            if clave_sitio not in agrupado:
                score = 100 if lugar_norm == q else (75 if lugar_norm.startswith(q) else (55 if q in lugar_norm else 30))
                agrupado[clave_sitio] = {
                    "lugar": lugar_raw,
                    "mapa": mapa_raw,
                    "notas": notas_raw,
                    "nombre": nom_raw,
                    "ubicacion": ubi_raw,
                    "id_persona": pid_raw,
                    "count": 1,
                    "score": score,
                }
            else:
                agrupado[clave_sitio]["count"] = int(agrupado[clave_sitio]["count"]) + 1

        ordenados = sorted(
            agrupado.values(),
            key=lambda item: (-int(item["score"]), str(item["lugar"]).lower(), str(item["nombre"]).lower()),
        )

        return [
            {
                "lugar": str(item["lugar"]),
                "mapa": str(item["mapa"]),
                "notas": str(item["notas"]),
                "nombre": str(item["nombre"]),
                "ubicacion": str(item["ubicacion"]),
                "id_persona": str(item["id_persona"]),
                "count": str(item["count"]),
            }
            for item in ordenados[:limite]
        ]

    def _formatear_linea_sugerencia_lugar(self, item: dict[str, str]) -> str:
        lugar = item.get("lugar", "")
        nom = item.get("nombre", "")
        ubi = item.get("ubicacion", "")
        pid = item.get("id_persona", "")
        notas = item.get("notas", "")
        mapa = item.get("mapa", "")
        cant = int(item.get("count") or "1")

        persona_txt = nom
        if ubi:
            persona_txt = f"{persona_txt} · {ubi}" if persona_txt else ubi
        if pid:
            persona_txt = f"{persona_txt} ({pid})" if persona_txt else f"({pid})"

        cabecera = f"{lugar} — {persona_txt}" if persona_txt else lugar
        partes = [cabecera]
        if notas:
            notas_corta = notas if len(notas) <= 34 else f"{notas[:31]}..."
            partes.append(notas_corta)
        if mapa or notas:
            partes.append("📍")
        if cant > 1:
            partes.append(f"{cant} veces")
        return "  ·  ".join(p for p in partes if p)

    def _enfocar_sugerencias_lugar(self, _event=None):
        if self.sugerencias_lugar_frame.winfo_ismapped() and self.listbox_sugerencias_lugar.size() > 0:
            self.listbox_sugerencias_lugar.focus_set()
            if not self.listbox_sugerencias_lugar.curselection():
                self.listbox_sugerencias_lugar.selection_set(0)
            return "break"
        return None

    def _al_escribir_lugar_form(self, desde_teclado: bool = False) -> None:
        if self._aplicando_sugerencia:
            return
        if not desde_teclado:
            self.sugerencias_lugar_frame.grid_remove()
            return

        txt = self.vars["Lugar"].get()
        sugerencias = self._buscar_sugerencias_lugar(txt)
        self.candidatos_lugar_form = sugerencias

        self.listbox_sugerencias_lugar.delete(0, tk.END)
        if sugerencias:
            for item in sugerencias:
                self.listbox_sugerencias_lugar.insert(tk.END, self._formatear_linea_sugerencia_lugar(item))
            self.listbox_sugerencias_lugar.selection_clear(0, tk.END)
            self.listbox_sugerencias_lugar.selection_set(0)
            self.sugerencias_lugar_frame.grid()
        else:
            self.sugerencias_lugar_frame.grid_remove()

    def _seleccionar_sugerencia_lugar_activa(self) -> None:
        sel = self.listbox_sugerencias_lugar.curselection()
        idx = sel[0] if sel else 0
        if 0 <= idx < len(self.candidatos_lugar_form):
            self._aplicar_sugerencia_lugar(self.candidatos_lugar_form[idx])

    def _aplicar_sugerencia_lugar(self, item: dict[str, str]) -> None:
        if not item:
            return
        lugar_s = item.get("lugar", "")
        mapa_s = normalizar_url_mapa(item.get("mapa", ""))
        notas_s = item.get("notas", "")
        nom_s = item.get("nombre", "")

        self._aplicando_sugerencia = True
        try:
            self.vars["Lugar"].set(lugar_s)
            if mapa_s:
                self.vars["Mapa"].set(mapa_s)
            if notas_s:
                self.vars["Notas_Ubicacion"].set(notas_s)
        finally:
            self._aplicando_sugerencia = False

        self.sugerencias_lugar_frame.grid_remove()
        self._actualizar_aspecto_boton_mapa()

        extra_persona = f" ({nom_s})" if nom_s else ""
        if mapa_s or notas_s:
            self._mostrar_toast(f"Lugar '{lugar_s}'{extra_persona} + mapa/notas vinculados")
        else:
            self._mostrar_toast(f"Lugar '{lugar_s}'{extra_persona} seleccionado")

    def _convertir_campo_edad_anio_form(self) -> None:
        var_edad = self.vars["Edad"]
        actual = var_edad.get().strip()
        if not actual:
            self._mostrar_toast("Escribe edad, año, MM-YYYY o DD-MM-YYYY", es_aviso=True)
            return
        fecha_ref = parsear_fecha(self.vars["Fecha"].get())
        convertido, nuevo_previo = alternar_edad_o_anio_con_memoria(
            actual, self._valor_previo_edad_form, fecha_ref
        )
        if convertido == actual and nuevo_previo == self._valor_previo_edad_form:
            self._mostrar_toast("Formato no reconocido (ej. 24, 2006, 08-2006 o 17-03-2006)", es_aviso=True)
            return
        self._valor_previo_edad_form = nuevo_previo
        var_edad.set(convertido)
        if re.fullmatch(r"\d{4}-\d{4}", convertido):
            self._mostrar_toast(f"Posible año de nacimiento: {convertido.replace('-', '–')}")
        else:
            self._mostrar_toast(f"Cambiado: {actual} → {convertido}")

    def _resolver_url_mapa(self, raw_url: str, raw_coords: str = "") -> str:
        url = normalizar_url_mapa(raw_url)
        if url.startswith(("http://", "https://")):
            return url
        coords = extraer_coordenadas_texto(raw_coords) or extraer_coordenadas_texto(raw_url)
        if coords is not None:
            return f"https://www.google.com/maps?q={coords[0]:.6f},{coords[1]:.6f}"
        return ""

    def _abrir_enlace_mapa(self, raw_url: str, padre: tk.Misc | None = None, raw_coords: str = "") -> None:
        url = self._resolver_url_mapa(raw_url, raw_coords)
        if not url:
            self._mostrar_toast("No hay enlace ni coordenadas de mapa guardadas", es_aviso=True)
            return
        if not url.startswith(("http://", "https://")):
            messagebox.showwarning(
                "Enlace no válido",
                "Introduce un enlace válido (por ejemplo, de Google Maps) o coordenadas 'lat, lon'.",
                parent=padre or self.root,
            )
            return
        webbrowser.open(url)

    def _abrir_popup_contacto(
        self,
        var_contacto: tk.StringVar,
        padre: tk.Misc,
        widget_boton: tk.Misc | None = None,
        al_guardar_callback=None,
    ) -> None:
        pop = tk.Toplevel(padre)
        pop.title("Datos de contacto")
        ancho, alto = 420, 275
        pop.resizable(False, False)
        pop.configure(bg=BG_CARD)
        pop.transient(padre.winfo_toplevel())
        posicionar_ventana_en_clic(pop, ancho, alto, widget_boton, centrar_en_puntero=False)
        pop.grab_set()
        pop.bind("<Escape>", lambda _e: pop.destroy())

        box = tk.Frame(pop, bg=BG_CARD, padx=16, pady=14)
        box.pack(fill=tk.BOTH, expand=True)

        actual = parsear_contacto(var_contacto.get())
        var_ig = tk.StringVar(value=actual["instagram"])
        var_tel = tk.StringVar(value=actual["telefono"])
        var_snap = tk.StringVar(value=actual["snapchat"])
        var_otro = tk.StringVar(value=actual["otro"])

        filas = [
            ("Instagram:", var_ig, "@usuario"),
            ("Teléfono:", var_tel, "600 123 123"),
            ("Snapchat:", var_snap, "usuario_snap"),
            ("Otro:", var_otro, "Telegram, correo..."),
        ]

        entries: list[ttk.Entry] = []
        for idx, (etiqueta, var_c, _hint) in enumerate(filas):
            tk.Label(
                box, text=etiqueta, bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")
            ).grid(row=idx, column=0, sticky=tk.W, padx=(0, 10), pady=6)
            ent = ttk.Entry(box, textvariable=var_c, width=32)
            ent.grid(row=idx, column=1, sticky=tk.EW, pady=6)
            entries.append(ent)

        box.columnconfigure(1, weight=1)
        entries[0].focus_set()

        def guardar_y_cerrar():
            texto_final = componer_contacto(var_ig.get(), var_tel.get(), var_snap.get(), var_otro.get())
            var_contacto.set(texto_final)
            if callable(al_guardar_callback):
                al_guardar_callback()
            if texto_final:
                self._mostrar_toast("Contacto actualizado")
            else:
                self._mostrar_toast("Contacto vaciado")
            pop.destroy()

        def limpiar_y_cerrar():
            var_ig.set("")
            var_tel.set("")
            var_snap.set("")
            var_otro.set("")
            guardar_y_cerrar()

        for ent in entries:
            ent.bind("<Return>", lambda _e: guardar_y_cerrar())

        fila_acc = tk.Frame(box, bg=BG_CARD)
        fila_acc.grid(row=len(filas), column=0, columnspan=2, sticky=tk.EW, pady=(14, 0))
        ttk.Button(fila_acc, text="Guardar", style="Accent.TButton", command=guardar_y_cerrar).pack(side=tk.LEFT)
        ttk.Button(fila_acc, text="Vaciar", style="Soft.TButton", command=limpiar_y_cerrar).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(fila_acc, text="Cancelar", style="Soft.TButton", command=pop.destroy).pack(side=tk.RIGHT)

    def _abrir_popup_mapa(
        self,
        var_mapa: tk.StringVar,
        padre: tk.Misc,
        widget_boton: tk.Misc | None = None,
        var_notas: tk.StringVar | None = None,
        var_lugar: tk.StringVar | None = None,
        al_guardar_callback=None,
    ) -> None:
        pop = tk.Toplevel(padre)
        pop.title("Lugar, mapa, coordenadas y notas")
        ancho, alto = 475, 385
        pop.resizable(False, False)
        pop.configure(bg=BG_CARD)
        pop.transient(padre.winfo_toplevel())
        posicionar_ventana_en_clic(pop, ancho, alto, widget_boton, centrar_en_puntero=False)
        pop.grab_set()
        pop.bind("<Escape>", lambda _e: pop.destroy())

        box = tk.Frame(pop, bg=BG_CARD, padx=14, pady=12)
        box.pack(fill=tk.BOTH, expand=True)

        actual_raw = var_mapa.get().strip()
        coords_iniciales = extraer_coordenadas_texto(actual_raw)
        url_inicial = (
            ""
            if (coords_iniciales and not actual_raw.lower().startswith(("http", "www.", "maps.", "goo.gl/")))
            else normalizar_url_mapa(actual_raw)
        )

        var_lugar_pop = tk.StringVar(value=limpiar_etiqueta_lugar(var_lugar.get()) if var_lugar is not None else "")
        var_url = tk.StringVar(value=url_inicial)
        var_coords = tk.StringVar(value=formatear_coordenadas(coords_iniciales))
        notas_iniciales = var_notas.get().strip() if var_notas is not None else ""

        if not var_url.get() and not var_coords.get():
            try:
                clip = (self.root.clipboard_get() or "").strip()
                c_clip = extraer_coordenadas_texto(clip)
                u_clip = normalizar_url_mapa(clip)
                if u_clip.startswith(("http://", "https://")):
                    var_url.set(u_clip)
                if c_clip is not None:
                    var_coords.set(formatear_coordenadas(c_clip))
            except tk.TclError:
                pass

        tk.Label(
            box, text="Nombre del lugar (se sincroniza con la casilla Lugar):",
            bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold"),
        ).pack(anchor=tk.W, pady=(0, 4))

        entry_lugar_pop = ttk.Entry(box, textvariable=var_lugar_pop)
        entry_lugar_pop.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            box, text="Enlace de Google Maps (o URL):",
            bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold"),
        ).pack(anchor=tk.W, pady=(0, 4))

        fila_url = tk.Frame(box, bg=BG_CARD)
        fila_url.pack(fill=tk.X, pady=(0, 8))

        entry_url = ttk.Entry(fila_url, textvariable=var_url)
        entry_url.pack(side=tk.LEFT, fill=tk.X, expand=True)

        def pegar_url():
            try:
                txt = (self.root.clipboard_get() or "").strip()
                if txt:
                    u_norm = normalizar_url_mapa(txt)
                    if u_norm:
                        var_url.set(u_norm)
                    c_found = extraer_coordenadas_texto(txt)
                    if c_found and not var_coords.get().strip():
                        var_coords.set(formatear_coordenadas(c_found))
            except tk.TclError:
                pass

        ttk.Button(fila_url, text="Pegar", style="Soft.TButton", command=pegar_url).pack(side=tk.LEFT, padx=(6, 0))

        tk.Label(
            box, text="Coordenadas (latitud, longitud — ej. 36.5101, -4.8824):",
            bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold"),
        ).pack(anchor=tk.W, pady=(0, 4))

        fila_coords = tk.Frame(box, bg=BG_CARD)
        fila_coords.pack(fill=tk.X, pady=(0, 8))

        entry_coords = ttk.Entry(fila_coords, textvariable=var_coords)
        entry_coords.pack(side=tk.LEFT, fill=tk.X, expand=True)

        def sacar_coords_de_url():
            c_found = extraer_coordenadas_texto(var_url.get())
            if c_found is not None:
                var_coords.set(formatear_coordenadas(c_found))
                self._mostrar_toast("Coordenadas extraídas del enlace")
            else:
                self._mostrar_toast("No se encontraron coordenadas en el enlace", es_aviso=True)

        ttk.Button(fila_coords, text="Desde URL", style="Soft.TButton", command=sacar_coords_de_url).pack(
            side=tk.LEFT, padx=(6, 0)
        )

        tk.Label(
            box, text="Notas de ubicación (calle, portal, piso, puerta...):",
            bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold"),
        ).pack(anchor=tk.W, pady=(0, 4))

        txt_notas = tk.Text(
            box, height=3, bg="#FFFFFF", fg=TEXT_MAIN, relief=tk.SOLID, bd=1,
            highlightthickness=0, font=("Segoe UI", 9), wrap=tk.WORD,
        )
        txt_notas.pack(fill=tk.X, pady=(0, 10))
        if notas_iniciales:
            txt_notas.insert("1.0", notas_iniciales)

        if not var_lugar_pop.get().strip():
            entry_lugar_pop.focus_set()
        else:
            entry_url.focus_set()

        fila_acc = tk.Frame(box, bg=BG_CARD)
        fila_acc.pack(fill=tk.X, side=tk.BOTTOM)

        def componer_valor_mapa() -> tuple[str, bool]:
            u_limpia = normalizar_url_mapa(var_url.get())
            c_limpias = extraer_coordenadas_texto(var_coords.get())
            if not u_limpia and c_limpias is not None:
                return formatear_coordenadas(c_limpias), True
            if u_limpia and c_limpias is not None and extraer_coordenadas_texto(u_limpia) is None:
                sep = "&" if "?" in u_limpia else "?"
                return f"{u_limpia}{sep}q={c_limpias[0]:.6f},{c_limpias[1]:.6f}", True
            return u_limpia, bool(u_limpia)

        def guardar_y_cerrar():
            c_raw = var_coords.get().strip()
            if c_raw and extraer_coordenadas_texto(c_raw) is None:
                messagebox.showwarning(
                    "Coordenadas no válidas",
                    "Escribe las coordenadas como 'latitud, longitud' (por ejemplo: 36.5101, -4.8824).",
                    parent=pop,
                )
                return
            u_raw = var_url.get().strip()
            if u_raw and not normalizar_url_mapa(u_raw):
                messagebox.showwarning(
                    "URL no válida",
                    "Solo se admiten enlaces http(s) o coordenadas válidas.",
                    parent=pop,
                )
                return
            valor_final, tiene_mapa = componer_valor_mapa()
            notas_limpias = re.sub(r"\s*\n+\s*", " · ", txt_notas.get("1.0", tk.END).strip())
            lugar_limpio = limpiar_etiqueta_lugar(var_lugar_pop.get())

            if var_lugar is not None:
                prev_flag = self._aplicando_sugerencia
                self._aplicando_sugerencia = True
                try:
                    var_lugar.set(lugar_limpio)
                finally:
                    self._aplicando_sugerencia = prev_flag
                if hasattr(self, "sugerencias_lugar_frame") and self.sugerencias_lugar_frame.winfo_exists():
                    self.sugerencias_lugar_frame.grid_remove()

            var_mapa.set(valor_final)
            if var_notas is not None:
                var_notas.set(notas_limpias)
            if callable(al_guardar_callback):
                al_guardar_callback()
            else:
                self._actualizar_aspecto_boton_mapa()
            if tiene_mapa or notas_limpias or lugar_limpio:
                self._mostrar_toast("Datos de ubicación guardados")
            else:
                self._mostrar_toast("Datos de ubicación quitados")
            pop.destroy()

        def limpiar_y_cerrar():
            var_mapa.set("")
            if var_notas is not None:
                var_notas.set("")
            if callable(al_guardar_callback):
                al_guardar_callback()
            else:
                self._actualizar_aspecto_boton_mapa()
            self._mostrar_toast("Mapa y notas quitados")
            pop.destroy()

        ttk.Button(fila_acc, text="Guardar", style="Accent.TButton", command=guardar_y_cerrar).pack(side=tk.LEFT)
        ttk.Button(
            fila_acc, text="Abrir", style="Soft.TButton",
            command=lambda: self._abrir_enlace_mapa(var_url.get(), pop, var_coords.get()),
        ).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(fila_acc, text="Quitar mapa", style="Soft.TButton", command=limpiar_y_cerrar).pack(
            side=tk.LEFT, padx=(6, 0)
        )
        ttk.Button(fila_acc, text="Cancelar", style="Soft.TButton", command=pop.destroy).pack(side=tk.RIGHT)

        entry_lugar_pop.bind("<Return>", lambda _e: guardar_y_cerrar())
        entry_url.bind("<Return>", lambda _e: guardar_y_cerrar())
        entry_coords.bind("<Return>", lambda _e: guardar_y_cerrar())

    def _actualizar_aspecto_boton_mapa(self) -> None:
        if not hasattr(self, "btn_mapa_form"):
            return
        raw = self.vars["Mapa"].get().strip()
        notas = self.vars["Notas_Ubicacion"].get().strip()
        tiene = bool(normalizar_url_mapa(raw) or extraer_coordenadas_texto(raw) or notas)
        self.btn_mapa_form.config(text="📍 Mapa ✓" if tiene else "📍 Mapa")

    def _extraer_coordenadas_registro(self, reg: dict[str, str]) -> tuple[float, float] | None:
        return (
            extraer_coordenadas_texto(reg.get("Mapa", ""))
            or extraer_coordenadas_texto(reg.get("Lugar", ""))
            or extraer_coordenadas_texto(reg.get("Ubicacion", ""))
        )

    def _abrir_visor_mapa_filtros(
        self, registros_filtrados: list[dict[str, str]], widget_boton: tk.Misc | None = None
    ) -> None:
        win_map = tk.Toplevel(self.root)
        win_map.title("Mapa de sitios y registros")
        ancho, alto = 880, 580
        win_map.minsize(680, 440)
        win_map.configure(bg=BG_APP)
        posicionar_ventana_en_clic(win_map, ancho, alto, widget_boton, centrar_en_puntero=True)
        win_map.bind("<Escape>", lambda _e: win_map.destroy())

        grupos: dict[str, dict[str, object]] = {}
        for reg in registros_filtrados:
            row_id = reg.get("_row_id", "")
            lugar_txt = limpiar_etiqueta_lugar(reg.get("Lugar") or "")
            mapa_txt = (reg.get("Mapa") or "").strip()
            coords = self._extraer_coordenadas_registro(reg)
            clave_sitio = lugar_txt or (formatear_coordenadas(coords) if coords else "") or mapa_txt
            if not clave_sitio:
                continue
            clave_norm = normalizar_texto(clave_sitio)
            if clave_norm not in grupos:
                grupos[clave_norm] = {
                    "titulo": lugar_txt or formatear_coordenadas(coords) or clave_sitio,
                    "coords": coords,
                    "url": self._resolver_url_mapa(mapa_txt, formatear_coordenadas(coords)),
                    "items": [],
                }
            g = grupos[clave_norm]
            if g["coords"] is None and coords is not None:
                g["coords"] = coords
            if not g["url"]:
                g["url"] = self._resolver_url_mapa(mapa_txt, formatear_coordenadas(coords))
            cast_items = g["items"]
            assert isinstance(cast_items, list)
            cast_items.append((row_id, reg))

        top_bar = tk.Frame(win_map, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=8)
        top_bar.pack(fill=tk.X, padx=12, pady=(10, 6))
        tk.Label(
            top_bar, text=f"Sitios y puntos de los registros actuales ({len(grupos)} sitio(s))",
            bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            top_bar, text="Los puntos con coordenadas lat/lon se ubican a escala; los demás se listan por sitio.",
            bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8),
        ).pack(side=tk.LEFT, padx=(10, 0))

        body = tk.Frame(win_map, bg=BG_APP)
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))

        left_map = tk.Frame(body, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=8, pady=8)
        left_map.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))

        canvas_mapa = tk.Canvas(left_map, bg="#EAF1F8", highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        canvas_mapa.pack(fill=tk.BOTH, expand=True)

        right_panel = tk.Frame(body, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, width=290, padx=10, pady=10)
        right_panel.pack(side=tk.RIGHT, fill=tk.Y)
        right_panel.pack_propagate(False)

        lbl_sitio_sel = tk.Label(
            right_panel, text="Selecciona un punto o sitio", bg=BG_CARD, fg=TEXT_MAIN,
            font=("Segoe UI", 10, "bold"), wraplength=265, justify=tk.LEFT,
        )
        lbl_sitio_sel.pack(anchor=tk.W)

        lbl_coords_sel = tk.Label(
            right_panel, text="", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8), wraplength=265, justify=tk.LEFT
        )
        lbl_coords_sel.pack(anchor=tk.W, pady=(2, 8))

        lista_personas = tk.Listbox(
            right_panel, bg=BG_APP, fg=TEXT_MAIN, selectbackground=ACCENT,
            selectforeground="#FFFFFF", relief=tk.FLAT, font=("Segoe UI", 9),
        )
        lista_personas.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        estado_sel = {"grupo": None, "entries": []}

        def mostrar_grupo(g: dict[str, object] | None) -> None:
            estado_sel["grupo"] = g
            lista_personas.delete(0, tk.END)
            if not g:
                lbl_sitio_sel.config(text="Sin puntos con sitio o coordenadas")
                lbl_coords_sel.config(text="Añade Lugar o Coordenadas en los registros para verlos aquí.")
                estado_sel["entries"] = []
                return

            lbl_sitio_sel.config(text=str(g["titulo"]))
            c_val = g["coords"]
            lbl_coords_sel.config(
                text=f"Coordenadas: {formatear_coordenadas(c_val)}"
                if isinstance(c_val, tuple)
                else "Sin coordenadas exactas (agrupado por sitio)"
            )
            entries = list(g["items"]) if isinstance(g["items"], list) else []
            estado_sel["entries"] = entries
            for _rid, r_item in entries:
                nom_p = r_item.get("Nombre") or "Sin nombre"
                fec_p = r_item.get("Fecha") or ""
                pid_p = r_item.get("ID_Persona") or ""
                linea = f"{nom_p} ({pid_p})" if pid_p else nom_p
                if fec_p:
                    linea += f" · {fec_p}"
                lista_personas.insert(tk.END, linea)
            if entries:
                lista_personas.selection_set(0)

        def filtrar_lista_por_sitio() -> None:
            g = estado_sel["grupo"]
            if not g:
                return
            self.var_filtro_mapa.set(str(g["titulo"]))
            self.pagina_actual = 1
            self._refrescar_lista()
            win_map.destroy()

        def abrir_ficha_seleccionada() -> None:
            entries = estado_sel["entries"]
            if not entries:
                return
            sel = lista_personas.curselection()
            pos = sel[0] if sel else 0
            if 0 <= pos < len(entries):
                rid, _reg_item = entries[pos]
                self._abrir_detalle(rid, win_map)

        def abrir_en_google_grupo() -> None:
            g = estado_sel["grupo"]
            if not g:
                return
            url_g = str(g.get("url") or "")
            c_g = g.get("coords")
            c_str = formatear_coordenadas(c_g) if isinstance(c_g, tuple) else ""
            self._abrir_enlace_mapa(url_g, win_map, c_str)

        ttk.Button(right_panel, text="Filtrar lista por este sitio", style="Accent.TButton", command=filtrar_lista_por_sitio).pack(fill=tk.X, pady=(0, 6))
        ttk.Button(right_panel, text="Abrir ficha", style="Soft.TButton", command=abrir_ficha_seleccionada).pack(fill=tk.X, pady=(0, 6))
        ttk.Button(right_panel, text="Abrir en Google Maps", style="Soft.TButton", command=abrir_en_google_grupo).pack(fill=tk.X)

        lista_personas.bind("<Double-Button-1>", lambda _e: abrir_ficha_seleccionada())

        def dibujar_mapa(_e=None) -> None:
            if not canvas_mapa.winfo_exists():
                return
            canvas_mapa.delete("all")
            w = max(canvas_mapa.winfo_width(), 300)
            h = max(canvas_mapa.winfo_height(), 240)

            for gx in range(40, w, 48):
                canvas_mapa.create_line(gx, 0, gx, h, fill="#DCE6F1")
            for gy in range(40, h, 48):
                canvas_mapa.create_line(0, gy, w, gy, fill="#DCE6F1")

            lista_grupos = list(grupos.values())
            con_coords = [g for g in lista_grupos if isinstance(g.get("coords"), tuple)]
            sin_coords = [g for g in lista_grupos if not isinstance(g.get("coords"), tuple)]

            if not lista_grupos:
                canvas_mapa.create_text(
                    w // 2, h // 2, text="No hay sitios ni coordenadas en los registros filtrados",
                    fill=TEXT_MUTED, font=("Segoe UI", 10),
                )
                return

            if con_coords:
                lats = [float(g["coords"][0]) for g in con_coords]
                lons = [float(g["coords"][1]) for g in con_coords]
                min_lat, max_lat = min(lats), max(lats)
                min_lon, max_lon = min(lons), max(lons)
                span_lat = max(max_lat - min_lat, 0.01)
                span_lon = max(max_lon - min_lon, 0.01)

                for g in con_coords:
                    lat, lon = g["coords"]
                    nx = (float(lon) - min_lon) / span_lon
                    ny = (float(lat) - min_lat) / span_lat
                    px = int(50 + nx * (w - 100))
                    py = int((h - 55) - ny * (h - 105))
                    cant = len(g["items"]) if isinstance(g["items"], list) else 1
                    radio = min(14, 7 + cant * 2)

                    oval = canvas_mapa.create_oval(
                        px - radio, py - radio, px + radio, py + radio,
                        fill=ACCENT, outline="#FFFFFF", width=2,
                    )
                    etiqueta = f"{g['titulo']} ({cant})"
                    txt_id = canvas_mapa.create_text(
                        px, py - radio - 10, text=etiqueta, fill=TEXT_MAIN, font=("Segoe UI", 8, "bold")
                    )
                    for item_id in (oval, txt_id):
                        canvas_mapa.tag_bind(item_id, "<Button-1>", lambda _ev, grp=g: mostrar_grupo(grp))

            if sin_coords:
                y_base = h - 32
                x_cur = 14
                canvas_mapa.create_text(14, y_base - 16, text="Sitios sin coordenadas:", anchor=tk.W, fill=TEXT_MUTED, font=("Segoe UI", 8, "bold"))
                for g in sin_coords[:8]:
                    cant = len(g["items"]) if isinstance(g["items"], list) else 1
                    etq = f"📍 {g['titulo']} ({cant})"
                    pill_id = canvas_mapa.create_text(x_cur, y_base, text=etq, anchor=tk.W, fill=ACCENT, font=("Segoe UI", 8, "bold"))
                    canvas_mapa.tag_bind(pill_id, "<Button-1>", lambda _ev, grp=g: mostrar_grupo(grp))
                    x_cur += max(110, len(etq) * 7 + 16)

        canvas_mapa.bind("<Configure>", dibujar_mapa)
        primer_grupo = next(iter(grupos.values()), None)
        mostrar_grupo(primer_grupo)
        win_map.after(60, dibujar_mapa)

    def _configurar_estilos(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        style.configure(".", font=("Segoe UI", 9), background=BG_APP, foreground=TEXT_MAIN)
        style.configure("TFrame", background=BG_APP)
        style.configure("Card.TFrame", background=BG_CARD)
        style.configure("TLabel", background=BG_APP, foreground=TEXT_MAIN)
        style.configure("TEntry", fieldbackground="#FFFFFF", foreground=TEXT_MAIN, bordercolor=BORDER_SUBTLE, padding=5)

        style.configure(
            "TCombobox", fieldbackground="#FFFFFF", background="#FFFFFF", foreground=TEXT_MAIN,
            selectbackground="#FFFFFF", selectforeground=TEXT_MAIN, bordercolor=BORDER_SUBTLE,
            arrowcolor=TEXT_MAIN, padding=4,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", "#FFFFFF"), ("focus", "#FFFFFF"), ("!disabled", "#FFFFFF")],
            foreground=[("readonly", TEXT_MAIN), ("focus", TEXT_MAIN), ("!disabled", TEXT_MAIN)],
            selectbackground=[("readonly", "#FFFFFF"), ("focus", "#FFFFFF")],
            selectforeground=[("readonly", TEXT_MAIN), ("focus", TEXT_MAIN)],
            background=[("readonly", "#F3F5F8"), ("active", "#E5ECF4")],
        )

        style.configure("TCheckbutton", background=BG_CARD, foreground=TEXT_MAIN)
        style.configure(
            "Accent.TButton", background=ACCENT, foreground="#FFFFFF",
            font=("Segoe UI", 9, "bold"), borderwidth=0, padding=(12, 7),
        )
        style.map("Accent.TButton", background=[("active", ACCENT_HOVER), ("pressed", ACCENT_HOVER)], foreground=[("active", "#FFFFFF")])
        style.configure("Soft.TButton", background="#E9EEF5", foreground=TEXT_MAIN, borderwidth=0, padding=(9, 5))
        style.map("Soft.TButton", background=[("active", "#DCE4EF")])

    def _mostrar_toast(self, texto: str, es_error: bool = False, es_aviso: bool = False) -> None:
        if self._toast_after_id:
            self.root.after_cancel(self._toast_after_id)
        if es_error:
            bg, fg = "#FDECEA", "#B3261E"
        elif es_aviso:
            bg, fg = WARN_BG, WARN_FG
        else:
            bg, fg = SUCCESS_BG, SUCCESS_FG
        self.lbl_toast.config(text=f"  {texto}  ", bg=bg, fg=fg)
        self.lbl_toast.pack(side=tk.RIGHT, padx=(8, 0))
        self._toast_after_id = self.root.after(4500, self.lbl_toast.pack_forget)

    def _asegurar_csv(self) -> None:
        if not CSV_FILE.exists():
            self._sobrescribir_csv()

    def _siguiente_id_persona(self) -> str:
        max_num = 0
        for reg in self.registros:
            pid = (reg.get("ID_Persona") or "").strip().upper()
            m = re.fullmatch(r"PER-(\d+)", pid)
            if m:
                max_num = max(max_num, int(m.group(1)))
        return f"PER-{max_num + 1:04d}"

    def _clave_fecha_orden_id(self, fecha_txt: str) -> tuple[int, date]:
        f = parsear_fecha(fecha_txt)
        if f is None:
            return (1, date.max)
        return (0, f)

    def _renumerar_ids_cronologicamente(self, renombrar_fotos: bool = True) -> dict[str, str]:
        if not self.registros:
            return {}

        info_grupos: dict[str, dict[str, object]] = {}
        for idx, reg in enumerate(self.registros):
            pid_raw = (reg.get("ID_Persona") or "").strip().upper()
            clave = pid_raw or f"__SIN_ID_{idx}"
            clave_f = self._clave_fecha_orden_id(reg.get("Fecha", ""))

            if clave not in info_grupos:
                info_grupos[clave] = {"fecha_min": clave_f, "primer_idx": idx}
            elif clave_f < info_grupos[clave]["fecha_min"]:
                info_grupos[clave]["fecha_min"] = clave_f

        grupos_ordenados = sorted(info_grupos.items(), key=lambda kv: (kv[1]["fecha_min"], kv[1]["primer_idx"]))
        mapa_viejo_a_nuevo = {clave_ant: f"PER-{nuevo_num:04d}" for nuevo_num, (clave_ant, _meta) in enumerate(grupos_ordenados, start=1)}

        for idx, reg in enumerate(self.registros):
            pid_raw = (reg.get("ID_Persona") or "").strip().upper()
            clave = pid_raw or f"__SIN_ID_{idx}"
            reg["ID_Persona"] = mapa_viejo_a_nuevo[clave]

        if renombrar_fotos and FOTOS_DIR.exists():
            cambios_id = {
                re.sub(r"[^0-9A-Za-z]", "", k.upper()): re.sub(r"[^0-9A-Za-z]", "", v.upper())
                for k, v in mapa_viejo_a_nuevo.items()
                if not k.startswith("__SIN_ID_")
                and re.sub(r"[^0-9A-Za-z]", "", k.upper()) != re.sub(r"[^0-9A-Za-z]", "", v.upper())
            }

            if cambios_id:
                renombrados_archivo: dict[str, str] = {}
                temporales: list[tuple[Path, Path]] = []

                for archivo in list(FOTOS_DIR.iterdir()):
                    if not archivo.is_file():
                        continue
                    m = re.match(r"^(PER\d+)(_.+)$", archivo.name, re.IGNORECASE)
                    if not m:
                        continue
                    pref_nuevo = cambios_id.get(m.group(1).upper())
                    if not pref_nuevo:
                        continue

                    tmp_path = FOTOS_DIR / f"__tmp_{archivo.name}"
                    final_path = FOTOS_DIR / f"{pref_nuevo}{m.group(2)}"
                    archivo.rename(tmp_path)
                    temporales.append((tmp_path, final_path))
                    renombrados_archivo[f"fotos/{archivo.name}"] = f"fotos/{final_path.name}"

                for tmp_path, final_path in temporales:
                    if final_path.exists():
                        stem, suf, n = final_path.stem, final_path.suffix, 2
                        while (FOTOS_DIR / f"{stem}_dup{n}{suf}").exists():
                            n += 1
                        final_path = FOTOS_DIR / f"{stem}_dup{n}{suf}"
                    tmp_path.rename(final_path)

                if renombrados_archivo:
                    for reg in self.registros:
                        fotos_act = [p for p in (reg.get("Fotos") or "").split("|") if p]
                        reg["Fotos"] = "|".join(renombrados_archivo.get(p, p) for p in fotos_act)

        self._cache_miniaturas.clear()
        self._invalidar_cache_conteo()
        return mapa_viejo_a_nuevo

    def _reordenar_ids_manual_temporal(self) -> None:
        if not self.registros:
            self._mostrar_toast("No hay registros para reordenar", es_aviso=True)
            return

        if not messagebox.askyesno(
            "Reordenar IDs por fecha",
            "Se va a crear una copia de seguridad automática y a renumerar todos los PER-XXXX "
            "según la fecha más antigua de cada persona (renombrando también las fotos en fotos/).\n\n¿Continuar?",
        ):
            return

        antes_ids = {r.get("_row_id", ""): (r.get("ID_Persona") or "").strip().upper() for r in self.registros}
        self._hacer_copia_seguridad(silenciosa=False)
        mapa = self._renumerar_ids_cronologicamente(renombrar_fotos=True)
        self._sobrescribir_csv()
        self._cargar_registros()

        cambios = sum(1 for r in self.registros if antes_ids.get(r.get("_row_id", "")) != (r.get("ID_Persona") or "").strip().upper())
        self._mostrar_toast(f"IDs reordenados ({len(set(mapa.values()))} personas, {cambios} filas actualizadas)")

    def _actualizar_valores_filtro_id(self) -> None:
        ids_existentes = sorted(self._conteo_por_id.keys())
        actual = self.var_filtro_id.get() if hasattr(self, "var_filtro_id") else "Todos"
        opciones = ["Todos", "Solo repetidos (> 1 reg.)"] + ids_existentes
        if hasattr(self, "combo_filtro_id"):
            self.combo_filtro_id["values"] = opciones
            if actual not in opciones:
                self.var_filtro_id.set("Todos")

    def _construir_interfaz(self) -> None:
        header = tk.Frame(self.root, bg=BG_CARD, height=52, highlightbackground=BORDER_SUBTLE, highlightthickness=1)
        header.pack(fill=tk.X, padx=12, pady=(10, 0))
        header.pack_propagate(False)

        tk.Label(header, text="Registro de Personas", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 12, "bold")).pack(side=tk.LEFT, padx=(14, 8))
        tk.Label(header, text="Base local CSV + galería", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.lbl_backups_count = tk.Label(header, text="Backups: 0", bg=ACCENT_SOFT, fg=ACCENT, font=("Segoe UI", 8, "bold"), padx=8, pady=2)
        self.lbl_backups_count.pack(side=tk.LEFT, padx=(10, 0))

        ttk.Button(header, text="Ajustes", style="Soft.TButton", command=self._abrir_ajustes).pack(side=tk.RIGHT, padx=(4, 12), pady=9)
        self.btn_copia_seguridad = ttk.Button(header, text="Copia de seguridad ▾", style="Soft.TButton", command=self._abrir_menu_copia_seguridad)
        self.btn_copia_seguridad.pack(side=tk.RIGHT, padx=4, pady=9)
        ttk.Button(header, text="Recargar CSV", style="Soft.TButton", command=self._cargar_registros).pack(side=tk.RIGHT, padx=4, pady=9)

        self.lbl_toast = tk.Label(header, text="", font=("Segoe UI", 9, "bold"), padx=8, pady=4)

        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

        left_outer = tk.Frame(main_pane, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=14, pady=12)
        main_pane.add(left_outer, weight=1)

        top_form = tk.Frame(left_outer, bg=BG_CARD)
        top_form.grid(row=0, column=0, columnspan=4, sticky=tk.EW, pady=(0, 8))

        tk.Label(top_form, text="Nuevo registro", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 11, "bold")).pack(side=tk.LEFT)
        self.lbl_id_persona = tk.Label(top_form, text="PER-0001", bg=ACCENT_SOFT, fg=ACCENT, font=("Segoe UI", 9, "bold"), padx=8, pady=2)
        self.lbl_id_persona.pack(side=tk.LEFT, padx=(10, 6))

        ttk.Button(top_form, text="Limpiar", style="Soft.TButton", command=self._limpiar_formulario).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(top_form, text="ID nuevo", style="Soft.TButton", command=self._pedir_id_nuevo).pack(side=tk.RIGHT)

        self.vars: dict[str, tk.StringVar] = {
            "Mapa": tk.StringVar(value=""),
            "Notas_Ubicacion": tk.StringVar(value=""),
        }
        campos_texto = [
            ("Nombre", "Nombre"),
            ("Ubicacion", "Ubicación (de dónde es)"),
            ("Edad", "Edad / año / cumple"),
            ("Fecha", "Fecha"),
            ("Lugar", "Lugar (dónde se quedó)"),
            ("Contacto", "Contacto (tel, @insta...)"),
            ("Dato", "Dato / notas"),
        ]

        self.sugerencias_frame = tk.Frame(left_outer, bg=ACCENT_SOFT, highlightbackground="#B6D6F6", highlightthickness=1, padx=8, pady=6)
        self.sugerencias_frame.grid(row=2, column=1, columnspan=3, sticky=tk.EW, pady=(0, 6))
        self.sugerencias_frame.grid_remove()

        sug_header = tk.Frame(self.sugerencias_frame, bg=ACCENT_SOFT)
        sug_header.pack(fill=tk.X, pady=(0, 4))
        tk.Label(sug_header, text="Ya guardados con ese nombre (clic o Enter para rellenar):", bg=ACCENT_SOFT, fg=ACCENT, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        btn_cerrar_sug = tk.Label(sug_header, text="Ocultar", bg=ACCENT_SOFT, fg=TEXT_MUTED, cursor="hand2", font=("Segoe UI", 8, "underline"))
        btn_cerrar_sug.pack(side=tk.RIGHT)
        btn_cerrar_sug.bind("<Button-1>", lambda _e: self.sugerencias_frame.grid_remove())

        self.listbox_sugerencias = tk.Listbox(
            self.sugerencias_frame, height=4, bg="#FFFFFF", fg=TEXT_MAIN, selectbackground=ACCENT,
            selectforeground="#FFFFFF", highlightthickness=1, highlightbackground="#B6D6F6",
            relief=tk.FLAT, font=("Segoe UI", 9), activestyle="none",
        )
        self.listbox_sugerencias.pack(fill=tk.X)
        self.listbox_sugerencias.bind("<ButtonRelease-1>", lambda _e: self._seleccionar_sugerencia_activa())
        self.listbox_sugerencias.bind("<Double-Button-1>", lambda _e: self._seleccionar_sugerencia_activa())
        self.listbox_sugerencias.bind("<Return>", lambda _e: self._seleccionar_sugerencia_activa())
        self.listbox_sugerencias.bind("<Escape>", lambda _e: self.sugerencias_frame.grid_remove())

        self.sugerencias_lugar_frame = tk.Frame(left_outer, bg=ACCENT_SOFT, highlightbackground="#B6D6F6", highlightthickness=1, padx=8, pady=6)
        self.sugerencias_lugar_frame.grid(row=7, column=1, columnspan=3, sticky=tk.EW, pady=(0, 6))
        self.sugerencias_lugar_frame.grid_remove()

        sug_lug_header = tk.Frame(self.sugerencias_lugar_frame, bg=ACCENT_SOFT)
        sug_lug_header.pack(fill=tk.X, pady=(0, 4))
        tk.Label(sug_lug_header, text="Lugares previos coincidentes (clic o Enter para rellenar):", bg=ACCENT_SOFT, fg=ACCENT, font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        btn_cerrar_lug = tk.Label(sug_lug_header, text="Ocultar", bg=ACCENT_SOFT, fg=TEXT_MUTED, cursor="hand2", font=("Segoe UI", 8, "underline"))
        btn_cerrar_lug.pack(side=tk.RIGHT)
        btn_cerrar_lug.bind("<Button-1>", lambda _e: self.sugerencias_lugar_frame.grid_remove())

        self.listbox_sugerencias_lugar = tk.Listbox(
            self.sugerencias_lugar_frame, height=4, bg="#FFFFFF", fg=TEXT_MAIN, selectbackground=ACCENT,
            selectforeground="#FFFFFF", highlightthickness=1, highlightbackground="#B6D6F6",
            relief=tk.FLAT, font=("Segoe UI", 9), activestyle="none",
        )
        self.listbox_sugerencias_lugar.pack(fill=tk.X)
        self.listbox_sugerencias_lugar.bind("<ButtonRelease-1>", lambda _e: self._seleccionar_sugerencia_lugar_activa())
        self.listbox_sugerencias_lugar.bind("<Double-Button-1>", lambda _e: self._seleccionar_sugerencia_lugar_activa())
        self.listbox_sugerencias_lugar.bind("<Return>", lambda _e: self._seleccionar_sugerencia_lugar_activa())
        self.listbox_sugerencias_lugar.bind("<Escape>", lambda _e: self.sugerencias_lugar_frame.grid_remove())

        filas_campos = {"Nombre": 1, "Ubicacion": 3, "Edad": 4, "Fecha": 5, "Lugar": 6, "Contacto": 8, "Dato": 9}

        for clave, etiqueta in campos_texto:
            fila = filas_campos[clave]
            tk.Label(left_outer, text=etiqueta, bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9)).grid(
                row=fila, column=0, sticky=tk.W, pady=(0, 6), padx=(0, 8)
            )
            var = tk.StringVar()
            if clave == "Fecha":
                var.set(formatear_fecha_visible())
            if clave == "Nombre":
                var.trace_add("write", lambda *_: self._programar_coincidencia_nombre(120))
            self.vars[clave] = var

            entry = ttk.Entry(left_outer, textvariable=var, width=26)
            entry.grid(row=fila, column=1, sticky=tk.EW, pady=(0, 6))
            if clave == "Nombre":
                self.entry_nombre = entry
                entry.bind("<Down>", self._enfocar_sugerencias)
                entry.bind("<Escape>", lambda _e: self.sugerencias_frame.grid_remove())
            elif clave == "Lugar":
                self.entry_lugar_form = entry
                entry.bind(
                    "<KeyRelease>",
                    lambda e: self._programar_sugerencias_lugar(120)
                    if e.keysym not in {"Return", "Escape", "Down", "Up", "Tab"}
                    else None,
                )
                entry.bind("<Down>", self._enfocar_sugerencias_lugar)
                entry.bind("<Escape>", lambda _e: self.sugerencias_lugar_frame.grid_remove())

        ttk.Button(left_outer, text="Edad ↔ Año", style="Soft.TButton", command=self._convertir_campo_edad_anio_form).grid(
            row=4, column=2, columnspan=2, padx=(4, 0), pady=(0, 6), sticky=tk.EW
        )
        ttk.Button(left_outer, text="Hoy", style="Soft.TButton", width=4, command=lambda: self.vars["Fecha"].set(formatear_fecha_visible())).grid(
            row=5, column=2, padx=(4, 0), pady=(0, 6)
        )
        btn_cal_form = ttk.Button(left_outer, text="Calendario", style="Soft.TButton")
        btn_cal_form.configure(command=lambda b=btn_cal_form: SelectorCalendario(left_outer, self.vars["Fecha"], b))
        btn_cal_form.grid(row=5, column=3, padx=(4, 0), pady=(0, 6))

        self.btn_mapa_form = ttk.Button(left_outer, text="📍 Mapa", style="Soft.TButton")
        self.btn_mapa_form.configure(
            command=lambda: self._abrir_popup_mapa(
                self.vars["Mapa"], left_outer, self.btn_mapa_form,
                var_notas=self.vars["Notas_Ubicacion"], var_lugar=self.vars["Lugar"],
            )
        )
        self.btn_mapa_form.grid(row=6, column=2, columnspan=2, padx=(4, 0), pady=(0, 6), sticky=tk.EW)

        self.btn_contacto_form = ttk.Button(left_outer, text="📇 Redes / Tel", style="Soft.TButton")
        self.btn_contacto_form.configure(
            command=lambda: self._abrir_popup_contacto(
                self.vars["Contacto"], left_outer, self.btn_contacto_form
            )
        )
        self.btn_contacto_form.grid(row=8, column=2, columnspan=2, padx=(4, 0), pady=(0, 6), sticky=tk.EW)

        fila_extra_1 = 10
        tk.Label(left_outer, text="Valoración (1-10)", bg=BG_CARD, fg=TEXT_MUTED).grid(row=fila_extra_1, column=0, sticky=tk.W, pady=(0, 6), padx=(0, 8))
        self.var_valoracion = tk.StringVar(value="")
        ttk.Combobox(
            left_outer, textvariable=self.var_valoracion,
            values=["", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10"], state="readonly", width=12,
        ).grid(row=fila_extra_1, column=1, sticky=tk.W, pady=(0, 6))

        fila_extra_2 = fila_extra_1 + 1
        tk.Label(left_outer, text="¿Repetirías?", bg=BG_CARD, fg=TEXT_MUTED).grid(row=fila_extra_2, column=0, sticky=tk.W, pady=(0, 8), padx=(0, 8))
        rep_frame = tk.Frame(left_outer, bg=BG_CARD)
        rep_frame.grid(row=fila_extra_2, column=1, columnspan=3, sticky=tk.W, pady=(0, 8))
        self.var_repetirias = tk.StringVar(value="")
        for opcion in ("Sí", "No", "Quizás"):
            ttk.Radiobutton(rep_frame, text=opcion, variable=self.var_repetirias, value=opcion).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(rep_frame, text="×", style="Soft.TButton", width=2, command=lambda: self.var_repetirias.set("")).pack(side=tk.LEFT)

        fila_ksf = fila_extra_2 + 1
        tk.Label(left_outer, text="Etiquetas KSF", bg=BG_CARD, fg=TEXT_MUTED).grid(row=fila_ksf, column=0, sticky=tk.NW, pady=(2, 8), padx=(0, 8))
        ksf_frame = tk.Frame(left_outer, bg=BG_CARD)
        ksf_frame.grid(row=fila_ksf, column=1, columnspan=3, sticky=tk.W, pady=(2, 8))

        self.var_k = tk.BooleanVar(value=False)
        self.var_s = tk.BooleanVar(value=False)
        self.var_s_sub = tk.StringVar(value="S")
        self.var_f = tk.BooleanVar(value=False)
        self.var_f_sub = tk.StringVar(value="F")

        ttk.Checkbutton(ksf_frame, text="K", variable=self.var_k).pack(anchor=tk.W)
        fila_s = tk.Frame(ksf_frame, bg=BG_CARD)
        fila_s.pack(anchor=tk.W, pady=(3, 0))
        ttk.Checkbutton(fila_s, text="S", variable=self.var_s).pack(side=tk.LEFT)
        combo_s = ttk.Combobox(fila_s, textvariable=self.var_s_sub, values=["S", "SH", "SM"], state="readonly", width=6)
        combo_s.pack(side=tk.LEFT, padx=(6, 0))
        combo_s.bind("<<ComboboxSelected>>", lambda _e: self.var_s.set(True))

        fila_f = tk.Frame(ksf_frame, bg=BG_CARD)
        fila_f.pack(anchor=tk.W, pady=(3, 0))
        ttk.Checkbutton(fila_f, text="F", variable=self.var_f).pack(side=tk.LEFT)
        combo_f = ttk.Combobox(fila_f, textvariable=self.var_f_sub, values=["F", "FM", "FH"], state="readonly", width=6)
        combo_f.pack(side=tk.LEFT, padx=(6, 0))
        combo_f.bind("<<ComboboxSelected>>", lambda _e: self.var_f.set(True))

        fila_fotos = fila_ksf + 1
        tk.Label(left_outer, text="Fotografías", bg=BG_CARD, fg=TEXT_MUTED).grid(row=fila_fotos, column=0, sticky=tk.NW, pady=(4, 6), padx=(0, 8))
        fotos_btn_frame = tk.Frame(left_outer, bg=BG_CARD)
        fotos_btn_frame.grid(row=fila_fotos, column=1, columnspan=3, sticky=tk.EW, pady=(2, 6))

        ttk.Button(fotos_btn_frame, text="+ Añadir...", style="Soft.TButton", command=self._seleccionar_fotos).pack(side=tk.LEFT)
        ttk.Button(fotos_btn_frame, text="Pegar foto", style="Soft.TButton", command=self._pegar_foto_portapapeles).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(fotos_btn_frame, text="Quitar todas", style="Soft.TButton", command=self._limpiar_fotos_pendientes).pack(side=tk.LEFT, padx=(6, 0))

        self.preview_fotos_frame = tk.Frame(left_outer, bg=BG_CARD)
        self.preview_fotos_frame.grid(row=fila_fotos + 1, column=0, columnspan=4, sticky=tk.EW, pady=(2, 8))
        self.lbl_fotos_sel = tk.Label(self.preview_fotos_frame, text="Ninguna foto seleccionada", bg=BG_CARD, fg=TEXT_MUTED)
        self.lbl_fotos_sel.pack(anchor=tk.W)

        ttk.Button(left_outer, text="Guardar registro (Ctrl+S)", style="Accent.TButton", command=self._guardar_registro).grid(
            row=fila_fotos + 2, column=0, columnspan=4, sticky=tk.EW, pady=(4, 0)
        )
        left_outer.columnconfigure(1, weight=1)

        right_outer = tk.Frame(main_pane, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=12)
        main_pane.add(right_outer, weight=3)

        filtros_box = tk.Frame(right_outer, bg=BG_APP, padx=10, pady=8)
        filtros_box.pack(fill=tk.X, pady=(0, 8))

        fila1 = tk.Frame(filtros_box, bg=BG_APP)
        fila1.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(fila1, text="Buscar:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_buscar = tk.StringVar()
        self.var_buscar.trace_add("write", lambda *_: self._programar_refresco_lista(120))
        self.entry_buscar = ttk.Entry(fila1, textvariable=self.var_buscar, width=16)
        self.entry_buscar.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(fila1, text="Edad/Año:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_edad = tk.StringVar()
        self.var_filtro_edad.trace_add("write", lambda *_: self._programar_refresco_lista(120))
        ttk.Entry(fila1, textvariable=self.var_filtro_edad, width=12).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(fila1, text="ID / Repetidos:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_id = tk.StringVar(value="Todos")
        self.combo_filtro_id = ttk.Combobox(fila1, textvariable=self.var_filtro_id, values=["Todos", "Solo repetidos (> 1 reg.)"], state="readonly", width=21)
        self.combo_filtro_id.pack(side=tk.LEFT, padx=(0, 8))
        self.combo_filtro_id.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista_debounced())

        ttk.Label(fila1, text="KSF:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_ksf = tk.StringVar(value="Todos")
        combo_ksf = ttk.Combobox(
            fila1, textvariable=self.var_filtro_ksf,
            values=["Todos", "Sin KSF", "Contiene K", "Contiene S (S/SH/SM)", "S", "SH", "SM", "Contiene F (F/FM/FH)", "F", "FM", "FH"],
            state="readonly", width=16,
        )
        combo_ksf.pack(side=tk.LEFT)
        combo_ksf.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista_debounced())

        fila2 = tk.Frame(filtros_box, bg=BG_APP)
        fila2.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(fila2, text="Repetirías:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_rep = tk.StringVar(value="Todos")
        combo_rep = ttk.Combobox(fila2, textvariable=self.var_filtro_rep, values=["Todos", "Sí", "No", "Quizás"], state="readonly", width=9)
        combo_rep.pack(side=tk.LEFT, padx=(0, 8))
        combo_rep.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista_debounced())

        ttk.Label(fila2, text="Fotos:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_fotos = tk.StringVar(value="Todas")
        combo_fotos = ttk.Combobox(fila2, textvariable=self.var_filtro_fotos, values=["Todas", "Con foto", "Sin foto"], state="readonly", width=9)
        combo_fotos.pack(side=tk.LEFT, padx=(0, 8))
        combo_fotos.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista_debounced())

        ttk.Label(fila2, text="Nota:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_nota = tk.StringVar(value="Todas")
        combo_nota = ttk.Combobox(fila2, textvariable=self.var_filtro_nota, values=["Todas", "7+", "8+", "9+"], state="readonly", width=6)
        combo_nota.pack(side=tk.LEFT, padx=(0, 10))
        combo_nota.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista_debounced())

        ttk.Label(fila2, text="Desde:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_fecha_desde = tk.StringVar()
        self.var_fecha_desde.trace_add("write", lambda *_: self._programar_refresco_lista(120))
        ttk.Entry(fila2, textvariable=self.var_fecha_desde, width=11).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Label(fila2, text="Hasta:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_fecha_hasta = tk.StringVar()
        self.var_fecha_hasta.trace_add("write", lambda *_: self._programar_refresco_lista(120))
        ttk.Entry(fila2, textvariable=self.var_fecha_hasta, width=11).pack(side=tk.LEFT)

        fila3 = tk.Frame(filtros_box, bg=BG_APP)
        fila3.pack(fill=tk.X)

        ttk.Label(fila3, text="Mapa/Sitio:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_filtro_mapa = tk.StringVar()
        self.var_filtro_mapa.trace_add("write", lambda *_: self._programar_refresco_lista(120))
        ttk.Entry(fila3, textvariable=self.var_filtro_mapa, width=16).pack(side=tk.LEFT, padx=(0, 6))

        self.btn_ver_mapa = ttk.Button(fila3, text="🗺 Ver mapa", style="Soft.TButton")
        self.btn_ver_mapa.configure(command=lambda b=self.btn_ver_mapa: self._abrir_visor_mapa_filtros(self._ultimos_registros_filtrados, b))
        self.btn_ver_mapa.pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(fila3, text="Orden:").pack(side=tk.LEFT, padx=(0, 4))
        self.var_orden_fecha = tk.StringVar(value="Más nuevo → Más antiguo")
        combo_orden = ttk.Combobox(fila3, textvariable=self.var_orden_fecha, values=["Más nuevo → Más antiguo", "Más antiguo → Más nuevo"], state="readonly", width=22)
        combo_orden.pack(side=tk.LEFT)
        combo_orden.bind("<<ComboboxSelected>>", lambda *_: self._refrescar_lista_debounced())

        ttk.Button(fila3, text="Limpiar filtros (Ctrl+L)", style="Soft.TButton", command=self._limpiar_todos_filtros).pack(side=tk.RIGHT)

        fila_res = tk.Frame(right_outer, bg=BG_CARD)
        fila_res.pack(fill=tk.X, pady=(0, 6))
        self.lbl_contador = tk.Label(fila_res, text="Mostrando 0 de 0 registros", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9, "bold"))
        self.lbl_contador.pack(side=tk.LEFT)
        tk.Label(
            fila_res,
            text="Atajos: Ctrl+F buscar · Ctrl+L limpiar · Ctrl+N nuevo · Ctrl+S guardar · Ctrl+B backups · Ctrl+M mapa · Ctrl+R recargar · Alt+←/→ pág.",
            bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8),
        ).pack(side=tk.RIGHT)

        canvas_container = tk.Frame(right_outer, bg=BG_CARD)
        canvas_container.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(canvas_container, bg=BG_CARD, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_container, orient=tk.VERTICAL, command=self.canvas.yview)
        self.lista_inner = tk.Frame(self.canvas, bg=BG_CARD)

        self.lista_inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._canvas_window_id = self.canvas.create_window((0, 0), window=self.lista_inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._canvas_window_id, width=e.width))
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        pag_bar = tk.Frame(right_outer, bg=BG_APP, padx=8, pady=6)
        pag_bar.pack(fill=tk.X, pady=(6, 0))

        tk.Label(pag_bar, text="Mostrando:", bg=BG_APP, fg=TEXT_MUTED).pack(side=tk.LEFT, padx=(0, 4))
        self.var_items_pag = tk.StringVar(value=str(self.items_por_pagina))
        combo_pag = ttk.Combobox(
            pag_bar,
            textvariable=self.var_items_pag,
            values=["10", "30", "50", "100"],
            state="readonly",
            width=5,
        )
        combo_pag.pack(side=tk.LEFT, padx=(0, 12))
        combo_pag.bind("<<ComboboxSelected>>", lambda _e: self._cambiar_items_por_pagina())

        self.btn_pag_ant = ttk.Button(pag_bar, text="← Anterior", style="Soft.TButton", command=lambda: self._cambiar_pagina(-1))
        self.btn_pag_ant.pack(side=tk.LEFT)

        self.lbl_pagina = tk.Label(pag_bar, text="Página 1 de 1", bg=BG_APP, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold"), padx=12)
        self.lbl_pagina.pack(side=tk.LEFT)

        self.btn_pag_sig = ttk.Button(pag_bar, text="Siguiente →", style="Soft.TButton", command=lambda: self._cambiar_pagina(1))
        self.btn_pag_sig.pack(side=tk.LEFT)

        self._canvases_desplazables = [(self.root, self.canvas)]
        self.root.bind_all("<MouseWheel>", self._on_mousewheel_global, add="+")
        self.root.bind_all("<Button-4>", lambda e: self._desplazar_canvas_linux(e, -1), add="+")
        self.root.bind_all("<Button-5>", lambda e: self._desplazar_canvas_linux(e, 1), add="+")

    def _cambiar_items_por_pagina(self) -> None:
        try:
            self.items_por_pagina = int(self.var_items_pag.get())
        except ValueError:
            self.items_por_pagina = 30
        self.ajustes["items_por_pagina"] = self.items_por_pagina
        self._guardar_ajustes()
        self.pagina_actual = 1
        self._refrescar_lista()
        self.canvas.yview_moveto(0.0)

    def _cambiar_pagina(self, delta: int) -> None:
        self.pagina_actual = max(1, self.pagina_actual + delta)
        self._refrescar_lista()
        self.canvas.yview_moveto(0.0)

    def _limpiar_formulario(self, enfocar_nombre: bool = True) -> None:
        self._valor_previo_edad_form = None
        self._aplicando_sugerencia = True
        try:
            for k, var in self.vars.items():
                var.set(formatear_fecha_visible() if k == "Fecha" else "")
            self.var_valoracion.set("")
            self.var_repetirias.set("")
            self.var_k.set(False)
            self.var_s.set(False)
            self.var_s_sub.set("S")
            self.var_f.set(False)
            self.var_f_sub.set("F")
        finally:
            self._aplicando_sugerencia = False

        self._actualizar_aspecto_boton_mapa()
        self.id_fijado = None
        self.forzar_nuevo_id = False
        self.coincidencia_actual = None
        self.candidatos_sugeridos = []
        self.candidatos_lugar_form = []
        self.sugerencias_frame.grid_remove()
        self.sugerencias_lugar_frame.grid_remove()
        self._limpiar_fotos_pendientes()
        self._actualizar_etiqueta_id()
        if enfocar_nombre and self.entry_nombre is not None:
            self.root.after(10, self.entry_nombre.focus_set)

    def _preparar_nueva_entrada_desde_ficha(self, reg: dict[str, str], win_detalle: tk.Toplevel | None = None) -> None:
        pid = (reg.get("ID_Persona") or "").strip().upper()
        self._limpiar_formulario(enfocar_nombre=False)
        self._aplicando_sugerencia = True
        try:
            if pid:
                self.id_fijado = pid
                self.forzar_nuevo_id = False
            for campo in ("Nombre", "Ubicacion", "Edad", "Contacto"):
                if reg.get(campo):
                    self.vars[campo].set(reg[campo])
            self.vars["Fecha"].set(formatear_fecha_visible())
        finally:
            self._aplicando_sugerencia = False

        self._actualizar_aspecto_boton_mapa()
        self.sugerencias_frame.grid_remove()
        self.sugerencias_lugar_frame.grid_remove()
        self._actualizar_etiqueta_id()

        if win_detalle is not None and win_detalle.winfo_exists():
            win_detalle.destroy()
        self.root.lift()
        self.vars["Dato"].set("")
        self._mostrar_toast(f"Nueva entrada lista para {pid or reg.get('Nombre', '')}")

    def _limpiar_todos_filtros(self) -> None:
        self.var_buscar.set("")
        self.var_filtro_edad.set("")
        self.var_filtro_id.set("Todos")
        self.var_filtro_ksf.set("Todos")
        self.var_filtro_rep.set("Todos")
        self.var_filtro_fotos.set("Todas")
        self.var_filtro_nota.set("Todas")
        self.var_filtro_mapa.set("")
        self.var_fecha_desde.set("")
        self.var_fecha_hasta.set("")
        self.pagina_actual = 1
        self._refrescar_lista()

    def _estado_actual_firma(self) -> str:
        partes = [str(len(self.registros))]
        for r in self.registros:
            partes.append("|".join(r.get(c, "") for c in COLUMNAS))
        return "\n".join(partes)

    def _limpiar_backups_antiguos(self) -> tuple[int, list[str]]:
        try:
            limite = int(self.ajustes.get("max_backups", 10))
        except (TypeError, ValueError):
            limite = 10
        if limite <= 0:
            return 0, []

        carpetas = self._listar_carpetas_backup()
        borradas = 0
        errores: list[str] = []
        for vieja in carpetas[limite:]:
            if self._borrar_carpeta_backup_segura(vieja):
                borradas += 1
            else:
                errores.append(vieja.name)
        return borradas, errores

    def _hacer_copia_seguridad(self, silenciosa: bool = False) -> None:
        self._asegurar_csv()
        FOTOS_DIR.mkdir(exist_ok=True)

        if silenciosa:
            firma = self._estado_actual_firma()
            if firma == self._ultimo_hash_backup and (BASE_DIR / f"backup_{datetime.now().strftime('%Y-%m-%d')}").exists():
                return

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
            self._ultimo_hash_backup = self._estado_actual_firma()
        except Exception as exc:
            if not silenciosa:
                messagebox.showerror("Error en copia de seguridad", f"No se pudo crear la copia:\n{exc}")
            return

        eliminadas, errores = self._limpiar_backups_antiguos()
        self._actualizar_contador_backups()
        if not silenciosa:
            if errores:
                self._mostrar_toast(
                    f"Copia creada ({eliminadas} borrada(s)); no se pudieron borrar: {', '.join(errores[:3])}",
                    es_aviso=True,
                )
            elif eliminadas:
                self._mostrar_toast(f"Copia creada: {destino_dir.name} ({eliminadas} antigua(s) borrada(s))")
            else:
                self._mostrar_toast(f"Copia creada: {destino_dir.name}")

    def _limpiar_temporales(self) -> None:
        for tmp_path in self._archivos_temporales:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except Exception:
                pass
        self._archivos_temporales.clear()

    def _al_cerrar(self) -> None:
        try:
            self._cancelar_timers_pendientes()
            self._hacer_copia_seguridad(silenciosa=True)
            self._limpiar_temporales()
        finally:
            self.root.destroy()

    def _actualizar_etiqueta_id(self) -> None:
        if self.id_fijado and not self.forzar_nuevo_id:
            self.lbl_id_persona.config(text=self.id_fijado)
        elif self.coincidencia_actual and not self.forzar_nuevo_id:
            self.lbl_id_persona.config(text=self.coincidencia_actual["ID_Persona"])
        else:
            self.lbl_id_persona.config(text=self._siguiente_id_persona())

    def _pedir_id_nuevo(self) -> None:
        self.id_fijado = None
        self.forzar_nuevo_id = True
        self.coincidencia_actual = None
        self.sugerencias_frame.grid_remove()
        self._actualizar_etiqueta_id()

    def _buscar_sugerencias_nombre(self, nombre: str, limite: int = 6) -> list[dict[str, str]]:
        n_q = normalizar_texto(nombre)
        if not n_q:
            return []

        tokens_n = [t for t in n_q.split(" ") if t]
        agrupado: dict[str, dict[str, object]] = {}

        for reg in reversed(self.registros):
            pid = (reg.get("ID_Persona") or "").strip().upper()
            r_nom = normalizar_texto(reg.get("Nombre", ""))
            if (n_q not in r_nom) and not all(tok in r_nom for tok in tokens_n):
                continue

            clave = pid or r_nom
            if clave not in agrupado:
                score = 100 if r_nom == n_q else (60 if r_nom.startswith(n_q) else 35)
                agrupado[clave] = {"reg": reg, "count": 1, "score": score}
            else:
                agrupado[clave]["count"] = int(agrupado[clave]["count"]) + 1

        ordenados = sorted(agrupado.values(), key=lambda item: (-int(item["score"]), (item["reg"].get("Nombre") or "").lower()))
        resultado: list[dict[str, str]] = []
        for item in ordenados[:limite]:
            copia = dict(item["reg"])
            copia["_total_entradas"] = str(item["count"])
            resultado.append(copia)
        return resultado

    def _enfocar_sugerencias(self, _event=None):
        if self.sugerencias_frame.winfo_ismapped() and self.listbox_sugerencias.size() > 0:
            self.listbox_sugerencias.focus_set()
            if not self.listbox_sugerencias.curselection():
                self.listbox_sugerencias.selection_set(0)
            return "break"
        return None

    def _comprobar_coincidencia(self) -> None:
        if self._aplicando_sugerencia:
            return
        if self.forzar_nuevo_id:
            self._actualizar_etiqueta_id()
            return

        nom = self.vars["Nombre"].get()
        sugerencias = self._buscar_sugerencias_nombre(nom)
        self.candidatos_sugeridos = sugerencias

        if self.id_fijado:
            reg_fijado = next((r for r in self.registros if (r.get("ID_Persona") or "").strip().upper() == self.id_fijado), None)
            if reg_fijado and normalizar_texto(reg_fijado.get("Nombre", "")) != normalizar_texto(nom):
                self.id_fijado = None

        self.listbox_sugerencias.delete(0, tk.END)
        if sugerencias and not self.id_fijado:
            for cand in sugerencias:
                self.listbox_sugerencias.insert(tk.END, self._formatear_linea_sugerencia(cand))
            self.listbox_sugerencias.selection_clear(0, tk.END)
            self.listbox_sugerencias.selection_set(0)
            self.sugerencias_frame.grid()
        else:
            self.sugerencias_frame.grid_remove()

        self.coincidencia_actual = next(
            (cand for cand in sugerencias if nom.strip() and normalizar_texto(cand.get("Nombre", "")) == normalizar_texto(nom)),
            None,
        )
        self._actualizar_etiqueta_id()

    def _seleccionar_sugerencia_activa(self) -> None:
        sel = self.listbox_sugerencias.curselection()
        idx = sel[0] if sel else 0
        if 0 <= idx < len(self.candidatos_sugeridos):
            self._aplicar_sugerencia(self.candidatos_sugeridos[idx])

    def _aplicar_sugerencia(self, reg: dict[str, str]) -> None:
        if not reg:
            return
        self.forzar_nuevo_id = False
        pid = (reg.get("ID_Persona") or "").strip().upper()
        self.id_fijado = pid or None
        self.coincidencia_actual = reg
        self._valor_previo_edad_form = None

        self._aplicando_sugerencia = True
        try:
            for campo in ("Nombre", "Ubicacion", "Edad", "Contacto", "Dato"):
                if reg.get(campo):
                    self.vars[campo].set(reg[campo])
        finally:
            self._aplicando_sugerencia = False

        self.sugerencias_frame.grid_remove()
        self._actualizar_etiqueta_id()
        self._mostrar_toast(f"Rellenado desde {pid or reg.get('Nombre', '')}")

    def _desplazar_canvas_linux(self, event: tk.Event, direccion: int) -> str | None:
        try:
            top_actual = event.widget.winfo_toplevel()
        except tk.TclError:
            return None
        for top_ref, canvas_ref in reversed(self._canvases_desplazables):
            if top_ref is top_actual and top_ref.winfo_exists() and canvas_ref.winfo_exists():
                canvas_ref.yview_scroll(direccion, "units")
                return "break"
        return None

    def _on_mousewheel_global(self, event: tk.Event) -> str | None:
        try:
            top_actual = event.widget.winfo_toplevel()
        except tk.TclError:
            return None
        delta = event.delta if event.delta else (-120 if event.num == 5 else 120)
        for top_ref, canvas_ref in reversed(self._canvases_desplazables):
            if top_ref is top_actual and top_ref.winfo_exists() and canvas_ref.winfo_exists():
                canvas_ref.yview_scroll(int(-1 * (delta / 120)), "units")
                return "break"
        return None

    def _obtener_ksf_texto(self) -> str:
        return construir_ksf_texto(self.var_k.get(), self.var_s.get(), self.var_s_sub.get(), self.var_f.get(), self.var_f_sub.get())

    def _normalizar_y_validar_edad_fecha(self, edad_raw: str, fecha_raw: str) -> tuple[str, str]:
        edad_limpia = (edad_raw or "").strip()
        fecha_limpia = (fecha_raw or "").strip()
        avisos: list[str] = []

        if edad_limpia:
            tipo, _f_c, mes_anio, anio = parsear_cumpleanos_o_nacimiento(edad_limpia)
            if tipo == "fecha":
                pass
            elif tipo == "mes_anio" and mes_anio is not None:
                edad_limpia = f"{mes_anio[0]:02d}-{mes_anio[1]}"
            elif tipo == "anio" and anio is not None:
                edad_limpia = str(anio)
            elif tipo == "rango_anios":
                edad_limpia = edad_limpia.replace("–", "-")
            elif tipo == "edad":
                num_edad = int(edad_limpia)
                if not (0 < num_edad <= 120):
                    avisos.append(f"Edad '{edad_limpia}' fuera de rango habitual")
            else:
                avisos.append(f"Edad/cumple '{edad_limpia}' con formato no estándar")

        fecha_normalizada = fecha_limpia
        if fecha_limpia:
            f_parsed = parsear_fecha(fecha_limpia)
            if f_parsed:
                fecha_normalizada = formatear_fecha_visible(f_parsed)
            else:
                avisos.append(f"Fecha '{fecha_limpia}' con formato no estándar")

        if avisos:
            self._mostrar_toast("Aviso: " + " · ".join(avisos), es_aviso=True)

        return edad_limpia, fecha_normalizada

    def _seleccionar_fotos(self) -> None:
        rutas = filedialog.askopenfilenames(
            title="Selecciona una o varias fotografías",
            filetypes=[("Imágenes", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("Todos los archivos", "*.*")],
        )
        if rutas:
            for r in rutas:
                p = Path(r)
                if p not in self.fotos_pendientes:
                    self.fotos_pendientes.append(p)
            self._actualizar_etiqueta_fotos()

    def _pegar_foto_portapapeles(self) -> None:
        extensiones_img = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
        try:
            texto_clip = (self.root.clipboard_get() or "").strip().strip('"').strip("'")
            if texto_clip:
                cand_path = Path(texto_clip)
                if cand_path.exists() and cand_path.is_file() and cand_path.suffix.lower() in extensiones_img:
                    if cand_path not in self.fotos_pendientes:
                        self.fotos_pendientes.append(cand_path)
                        self._actualizar_etiqueta_fotos()
                        self._mostrar_toast(f"Foto añadida desde ruta: {cand_path.name}")
                        return
        except tk.TclError:
            pass

        if HAS_PIL:
            try:
                grabbed = ImageGrab.grabclipboard()
                if isinstance(grabbed, list) and grabbed:
                    agregadas = 0
                    for item in grabbed:
                        p_item = Path(str(item))
                        if p_item.exists() and p_item.suffix.lower() in extensiones_img and p_item not in self.fotos_pendientes:
                            self.fotos_pendientes.append(p_item)
                            agregadas += 1
                    if agregadas:
                        self._actualizar_etiqueta_fotos()
                        self._mostrar_toast(f"{agregadas} foto(s) pegada(s) desde portapapeles")
                        return
                elif isinstance(grabbed, Image.Image):
                    _fd, tmp_str = tempfile.mkstemp(suffix=".png", prefix="clip_")
                    Path(tmp_str).unlink(missing_ok=True)
                    tmp_path = Path(tmp_str)
                    grabbed.save(tmp_path, format="PNG")
                    self._archivos_temporales.append(tmp_path)
                    self.fotos_pendientes.append(tmp_path)
                    self._actualizar_etiqueta_fotos()
                    self._mostrar_toast("Imagen pegada desde portapapeles")
                    return
            except Exception:
                pass

        self._mostrar_toast("No hay imagen ni ruta válida en el portapapeles", es_aviso=True)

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
            tk.Label(self.preview_fotos_frame, text="Ninguna foto seleccionada", bg=BG_CARD, fg=TEXT_MUTED).pack(anchor=tk.W)
            return

        tk.Label(self.preview_fotos_frame, text=f"{n} foto(s) lista(s) para guardar:", bg=BG_CARD, fg=ACCENT, font=("Segoe UI", 8, "bold")).pack(anchor=tk.W, pady=(0, 4))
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

            btn_x = tk.Label(item, text="Quitar", bg=BG_APP, fg="#B3261E", cursor="hand2", font=("Segoe UI", 7, "bold"))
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

        if self.id_fijado and not self.forzar_nuevo_id:
            id_persona = self.id_fijado
        elif self.coincidencia_actual and not self.forzar_nuevo_id:
            id_persona = self.coincidencia_actual.get("ID_Persona") or self._siguiente_id_persona()
        else:
            id_persona = self._siguiente_id_persona()

        edad_limpia, fecha_limpia = self._normalizar_y_validar_edad_fecha(self.vars["Edad"].get(), self.vars["Fecha"].get())
        fotos_guardadas = self._copiar_fotos_a_carpeta(self.fotos_pendientes, id_persona, fecha_limpia)

        fila = {
            "_row_id": uuid.uuid4().hex,
            "ID_Persona": id_persona,
            "Nombre": nombre,
            "Ubicacion": self.vars["Ubicacion"].get().strip(),
            "Edad": edad_limpia,
            "Fecha": fecha_limpia,
            "Lugar": limpiar_etiqueta_lugar(self.vars["Lugar"].get()),
            "Mapa": normalizar_url_mapa(self.vars["Mapa"].get()),
            "Notas_Ubicacion": self.vars["Notas_Ubicacion"].get().strip(),
            "Contacto": self.vars["Contacto"].get().strip(),
            "Dato": self.vars["Dato"].get().strip(),
            "Valoracion": self.var_valoracion.get().strip(),
            "Repetirias": self.var_repetirias.get().strip(),
            "KSF": self._obtener_ksf_texto(),
            "Fotos": "|".join(fotos_guardadas),
        }

        self._hacer_copia_seguridad(silenciosa=True)
        self.registros.append(fila)
        self._invalidar_cache_conteo()
        self._sobrescribir_csv()

        self.pagina_actual = 1
        self._limpiar_formulario(enfocar_nombre=True)
        self._actualizar_valores_filtro_id()
        self._refrescar_lista()
        self.canvas.yview_moveto(0.0)
        self._mostrar_toast(f"Guardado: {nombre} ({id_persona})")

    def _cargar_registros(self) -> None:
        self._asegurar_csv()
        self.registros.clear()
        hubo_migracion = False

        mapa_antiguos: dict[tuple[str, str], str] = {}
        max_num = 0
        filas_crudas: list[dict[str, str]] = []

        with open(CSV_FILE, mode="r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f, delimiter=";")
            encabezados_csv = reader.fieldnames or []
            if any(col not in encabezados_csv for col in COLUMNAS):
                hubo_migracion = True
            for row in reader:
                limpia = {col: (row.get(col) or "").strip() for col in COLUMNAS}
                if any(limpia.values()):
                    fotos_orig = [p for p in limpia["Fotos"].split("|") if p]
                    fotos_seguras = [p for p in fotos_orig if resolver_ruta_foto_segura(p) is not None]
                    if fotos_seguras != fotos_orig:
                        limpia["Fotos"] = "|".join(fotos_seguras)
                        hubo_migracion = True
                    limpia["Mapa"] = normalizar_url_mapa(limpia["Mapa"])
                    limpia["_row_id"] = uuid.uuid4().hex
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
                hubo_migracion = True
            self.registros.append(limpia)

        self._invalidar_cache_conteo()
        if hubo_migracion:
            self._sobrescribir_csv()

        self._ultimo_hash_backup = self._estado_actual_firma()
        self.pagina_actual = 1
        self._actualizar_valores_filtro_id()
        self._actualizar_etiqueta_id()
        self._actualizar_contador_backups()
        self._refrescar_lista()

    def _sobrescribir_csv(self) -> None:
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", newline="", encoding="utf-8-sig",
                dir=BASE_DIR, prefix=".datos_", suffix=".tmp", delete=False,
            ) as tmp:
                writer = csv.DictWriter(tmp, fieldnames=COLUMNAS, delimiter=";")
                writer.writeheader()
                for reg in self.registros:
                    writer.writerow({col: reg.get(col, "") for col in COLUMNAS})
                tmp.flush()
                os.fsync(tmp.fileno())
                tmp_path = Path(tmp.name)
            os.replace(tmp_path, CSV_FILE)
        except Exception:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except Exception:
                    pass
            raise

    def _cargar_miniatura_abs(
        self,
        ruta_abs: Path,
        size: tuple[int, int],
        pool: list[ImageTk.PhotoImage | tk.PhotoImage],
    ):
        if not ruta_abs.exists():
            return None
        try:
            mtime_ns = ruta_abs.stat().st_mtime_ns
            clave = (str(ruta_abs.resolve()), mtime_ns, size)
            if clave in self._cache_miniaturas:
                photo = self._cache_miniaturas[clave]
                pool.append(photo)
                return photo

            if HAS_PIL:
                with Image.open(ruta_abs) as raw_img:
                    img = ImageOps.exif_transpose(raw_img).copy()
                img.thumbnail(size)
                photo = ImageTk.PhotoImage(img)
                self._cache_miniaturas[clave] = photo
                pool.append(photo)
                return photo
            elif ruta_abs.suffix.lower() in {".png", ".gif"}:
                photo = tk.PhotoImage(file=str(ruta_abs))
                self._cache_miniaturas[clave] = photo
                pool.append(photo)
                return photo
        except Exception:
            return None
        return None

    def _crear_miniatura(self, ruta_relativa: str, size: tuple[int, int] = (74, 74)):
        ruta_segura = resolver_ruta_foto_segura(ruta_relativa)
        if ruta_segura is None:
            return None
        return self._cargar_miniatura_abs(ruta_segura, size, self._refs_imagenes)

    def _tiene_filtros_activos(self) -> bool:
        return bool(
            self.var_buscar.get().strip()
            or self.var_filtro_edad.get().strip()
            or self.var_filtro_id.get() != "Todos"
            or self.var_filtro_ksf.get() != "Todos"
            or self.var_filtro_rep.get() != "Todos"
            or self.var_filtro_fotos.get() != "Todas"
            or self.var_filtro_nota.get() != "Todas"
            or self.var_filtro_mapa.get().strip()
            or self.var_fecha_desde.get().strip()
            or self.var_fecha_hasta.get().strip()
        )

    def _pasa_filtros(self, reg: dict[str, str], conteo_por_id: dict[str, int]) -> bool:
        texto = self.var_buscar.get().strip().lower()
        if texto and texto not in " ".join(reg.get(c, "") for c in COLUMNAS).lower():
            return False

        mapa_filtro = self.var_filtro_mapa.get().strip().lower()
        if mapa_filtro:
            lugar_mapa = f"{reg.get('Lugar', '')} {reg.get('Mapa', '')} {reg.get('Notas_Ubicacion', '')}".lower()
            if mapa_filtro not in lugar_mapa:
                return False

        fecha_reg = parsear_fecha(reg.get("Fecha", ""))
        edad_filtro = self.var_filtro_edad.get().strip()
        if edad_filtro and not coincide_filtro_edad_o_anio(reg.get("Edad", ""), edad_filtro, fecha_reg):
            return False

        pid_actual = (reg.get("ID_Persona") or "").strip().upper()
        id_filtro = self.var_filtro_id.get()
        if id_filtro == "Solo repetidos (> 1 reg.)":
            if not pid_actual or conteo_por_id.get(pid_actual, 1) <= 1:
                return False
        elif id_filtro and id_filtro != "Todos" and pid_actual != id_filtro.strip().upper():
            return False

        rep_filtro = self.var_filtro_rep.get()
        if rep_filtro != "Todos" and (reg.get("Repetirias") or "") != rep_filtro:
            return False

        fotos_filtro = self.var_filtro_fotos.get()
        tiene_fotos = bool([p for p in (reg.get("Fotos") or "").split("|") if p])
        if fotos_filtro == "Con foto" and not tiene_fotos:
            return False
        if fotos_filtro == "Sin foto" and tiene_fotos:
            return False

        nota_filtro = self.var_filtro_nota.get()
        if nota_filtro in {"7+", "8+", "9+"}:
            min_nota = int(nota_filtro[0])
            try:
                if float((reg.get("Valoracion") or "").replace(",", ".")) < min_nota:
                    return False
            except ValueError:
                return False

        ksf_val = (reg.get("KSF") or "").upper()
        _, tiene_s, var_s, tiene_f, var_f = parsear_ksf_texto(ksf_val)
        tiene_k = bool(re.search(r"(?:^|[-,\s/])K(?:$|[-,\s/])", ksf_val)) or ksf_val == "K"

        filtro = self.var_filtro_ksf.get()
        if filtro == "Sin KSF" and ksf_val != "":
            return False
        if filtro == "Contiene K" and not tiene_k:
            return False
        if filtro == "Contiene S (S/SH/SM)" and not tiene_s:
            return False
        if filtro in {"S", "SH", "SM"} and not (tiene_s and var_s == filtro):
            return False
        if filtro == "Contiene F (F/FM/FH)" and not tiene_f:
            return False
        if filtro in {"F", "FM", "FH"} and not (tiene_f and var_f == filtro):
            return False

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

        conteo_por_id = self._conteo_por_id
        total_registros = len(self.registros)
        filtrados = [reg for reg in self.registros if self._pasa_filtros(reg, conteo_por_id)]

        descendente = self.var_orden_fecha.get().startswith("Más nuevo")
        orden_base = {r.get("_row_id", ""): idx for idx, r in enumerate(self.registros)}

        def clave_orden(reg: dict[str, str]):
            idx = orden_base.get(reg.get("_row_id", ""), 0)
            f = parsear_fecha(reg.get("Fecha", ""))
            if f is None:
                return (1, date.max if not descendente else date.min, idx)
            return (0, f, idx)

        filtrados.sort(key=clave_orden, reverse=descendente)
        self._ultimos_registros_filtrados = filtrados

        total_filtrados = len(filtrados)
        por_pag = max(1, self.items_por_pagina)
        total_paginas = max(1, (total_filtrados + por_pag - 1) // por_pag)
        if self.pagina_actual > total_paginas:
            self.pagina_actual = total_paginas
        if self.pagina_actual < 1:
            self.pagina_actual = 1

        inicio = (self.pagina_actual - 1) * por_pag
        fin = inicio + por_pag
        pagina_items = filtrados[inicio:fin]

        if hasattr(self, "lbl_pagina"):
            self.lbl_pagina.config(text=f"Página {self.pagina_actual} de {total_paginas}")
            self.btn_pag_ant.state(["disabled"] if self.pagina_actual <= 1 else ["!disabled"])
            self.btn_pag_sig.state(["disabled"] if self.pagina_actual >= total_paginas else ["!disabled"])

        self.lbl_contador.config(
            text=f"Mostrando {len(pagina_items)} de {total_filtrados} filtrados ({total_registros} total)"
            + (" (filtros activos)" if self._tiene_filtros_activos() else ""),
            fg=ACCENT if self._tiene_filtros_activos() else TEXT_MUTED,
        )

        if not pagina_items:
            tk.Label(self.lista_inner, text="No hay registros que coincidan con los filtros actuales.", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 10)).pack(pady=30, padx=10)
            return

        for reg in pagina_items:
            row_id = reg.get("_row_id", "")
            card = tk.Frame(self.lista_inner, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=10, pady=8, cursor="hand2")
            card.pack(fill=tk.X, padx=4, pady=4)

            fotos_lista = [p for p in reg.get("Fotos", "").split("|") if p]
            total_fotos = len(fotos_lista)
            thumb = self._crear_miniatura(fotos_lista[0], (74, 74)) if fotos_lista else None

            img_box = tk.Frame(card, bg=BG_APP, width=76, height=76)
            img_box.pack(side=tk.LEFT, padx=(0, 12))
            img_box.pack_propagate(False)

            lbl_img = tk.Label(img_box, text="Sin foto" if not thumb else "", image=thumb if thumb else "", bg=BG_APP, fg=TEXT_MUTED, font=("Segoe UI", 8))
            lbl_img.pack(expand=True, fill=tk.BOTH)

            info = tk.Frame(card, bg=BG_CARD)
            info.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            top_row = tk.Frame(info, bg=BG_CARD)
            top_row.pack(fill=tk.X)

            pid_actual = (reg.get("ID_Persona") or "").strip().upper()
            tk.Label(top_row, text=pid_actual, bg=ACCENT_SOFT, fg=ACCENT, font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.LEFT, padx=(0, 6))

            cant_entradas = conteo_por_id.get(pid_actual, 1)
            if cant_entradas > 1:
                tk.Label(top_row, text=f"{cant_entradas} registros", bg="#EDF2F7", fg=TEXT_MAIN, font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.LEFT, padx=(0, 8))

            titulo = reg.get("Nombre", "")
            if reg.get("Ubicacion"):
                titulo += f"  ·  {reg['Ubicacion']}"
            edad_txt = formatear_edad_o_anio_card(reg.get("Edad", ""), parsear_fecha(reg.get("Fecha", "")))
            if edad_txt:
                titulo += f"  ·  {edad_txt}"
            if reg.get("Fecha"):
                titulo += f"  ·  {reg['Fecha']}"

            lbl_titulo = tk.Label(top_row, text=titulo, bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 10, "bold"))
            lbl_titulo.pack(side=tk.LEFT)

            if reg.get("Valoracion"):
                tk.Label(top_row, text=f"★ {reg['Valoracion']}/10", bg="#E8F5E9", fg="#1E6F3B", font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.LEFT, padx=(8, 0))

            if reg.get("Repetirias"):
                rep_txt = reg["Repetirias"]
                rep_bg = "#E6F4EA" if rep_txt == "Sí" else ("#FDECEA" if rep_txt == "No" else WARN_BG)
                rep_fg = "#137333" if rep_txt == "Sí" else ("#B3261E" if rep_txt == "No" else WARN_FG)
                tk.Label(top_row, text=f"Repetirías: {rep_txt}", bg=rep_bg, fg=rep_fg, font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.LEFT, padx=(6, 0))

            ksf_val = reg.get("KSF", "")
            if ksf_val:
                tk.Label(top_row, text=f"KSF: {ksf_val}", bg="#FFF4E5", fg="#9A5B00", font=("Segoe UI", 8, "bold"), padx=6, pady=1).pack(side=tk.LEFT, padx=(6, 0))

            url_mapa_card = self._resolver_url_mapa(reg.get("Mapa") or reg.get("Lugar") or "")
            tiene_mapa = url_mapa_card.startswith(("http://", "https://"))
            notas_ubi_card = (reg.get("Notas_Ubicacion") or "").strip()

            sublinea = "  |  ".join(
                parte for parte in [
                    f"Quedada: {reg['Lugar']}" if reg.get("Lugar") else "",
                    "📍 Mapa" if tiene_mapa else "",
                    f"Dir.: {notas_ubi_card}" if notas_ubi_card else "",
                    reg.get("Contacto", ""),
                    reg.get("Dato", ""),
                ]
                if parte
            )
            lbl_sub = None
            if sublinea:
                lbl_sub = tk.Label(info, text=sublinea, bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9), anchor=tk.W)
                lbl_sub.pack(fill=tk.X, pady=(3, 0))

            txt_fotos = f"{total_fotos} fotografías vinculadas" if total_fotos > 1 else ("1 fotografía vinculada" if total_fotos == 1 else "Sin fotografías")
            lbl_fot = tk.Label(info, text=txt_fotos, bg=BG_CARD, fg=ACCENT, font=("Segoe UI", 8, "bold"))
            lbl_fot.pack(anchor=tk.W, pady=(3, 0))

            right_actions = tk.Frame(card, bg=BG_CARD)
            right_actions.pack(side=tk.RIGHT, padx=(8, 0))

            btn_ficha = ttk.Button(right_actions, text="Abrir ficha", style="Soft.TButton")
            btn_ficha.configure(command=lambda rid=row_id, b=btn_ficha: self._abrir_detalle(rid, None, b))
            btn_ficha.pack(pady=(0, 4))

            ttk.Button(right_actions, text="Editar", style="Soft.TButton", command=lambda rid=row_id: self._abrir_edicion(rid, None)).pack()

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
                w.bind("<Button-1>", lambda _e, rid=row_id, b=btn_ficha: self._abrir_detalle(rid, None, b))
                w.bind("<Enter>", on_enter)
                w.bind("<Leave>", on_leave)

    def _entradas_de_persona(self, id_persona: str) -> list[dict[str, str]]:
        objetivo = (id_persona or "").strip().upper()
        if not objetivo:
            return []
        coincidencias = [r for r in self.registros if (r.get("ID_Persona") or "").strip().upper() == objetivo]
        coincidencias.sort(key=lambda r: (0 if parsear_fecha(r.get("Fecha", "")) else 1, parsear_fecha(r.get("Fecha", "")) or date.max))
        return coincidencias

    def _abrir_visor_foto(self, rutas_relativas: list[str], indice_inicial: int, padre: tk.Toplevel) -> None:
        if not rutas_relativas:
            self._mostrar_toast("No hay fotografías para ampliar", es_aviso=True)
            return

        visor = tk.Toplevel(padre)
        visor.title("Visor de fotografía")
        visor.geometry("960x740")
        visor.configure(bg="#12161C")
        visor.transient(padre)

        estado = {
            "idx": indice_inicial % len(rutas_relativas),
            "img_ref": None,
            "pil_img": None,
            "ruta_actual": None,
        }

        top_bar = tk.Frame(visor, bg="#1B222C", height=44)
        top_bar.pack(fill=tk.X)
        lbl_nombre = tk.Label(top_bar, text="", bg="#1B222C", fg="#FFFFFF", font=("Segoe UI", 10, "bold"))
        lbl_nombre.pack(side=tk.LEFT, padx=14, pady=10)

        lienzo = tk.Canvas(visor, bg="#12161C", highlightthickness=0)
        lienzo.pack(fill=tk.BOTH, expand=True, padx=12, pady=10)

        def mostrar_mensaje(titulo_estado: str, detalle: str) -> None:
            lbl_nombre.config(text=titulo_estado)
            lienzo.delete("all")
            w = max(lienzo.winfo_width(), 400)
            h = max(lienzo.winfo_height(), 300)
            lienzo.create_text(
                w // 2,
                h // 2,
                text=detalle,
                fill="#F2F4F8",
                font=("Segoe UI", 10),
                width=max(w - 60, 260),
                justify=tk.CENTER,
            )

        def renderizar_en_lienzo(_event=None) -> None:
            if not visor.winfo_exists() or not lienzo.winfo_exists():
                return
            pil_img = estado["pil_img"]
            if pil_img is None:
                return

            w = max(lienzo.winfo_width(), 200)
            h = max(lienzo.winfo_height(), 200)
            copia = pil_img.copy()
            copia.thumbnail((max(w - 24, 100), max(h - 24, 100)), Image.Resampling.LANCZOS)

            photo = ImageTk.PhotoImage(copia, master=visor)
            estado["img_ref"] = photo
            lienzo.image = photo
            lienzo.delete("all")
            lienzo.create_image(w // 2, h // 2, image=photo, anchor=tk.CENTER)

        def cargar_actual() -> None:
            if not visor.winfo_exists():
                return
            idx = estado["idx"] % len(rutas_relativas)
            estado["idx"] = idx
            rel_raw = rutas_relativas[idx]

            ruta_abs = resolver_ruta_foto_segura(rel_raw)
            if ruta_abs is None:
                candidata = (BASE_DIR / rel_raw.replace("\\", "/")).resolve()
                try:
                    candidata.relative_to(BASE_DIR.resolve())
                    ruta_abs = candidata if candidata.exists() else None
                except ValueError:
                    ruta_abs = None

            cabecera = f"{idx + 1} / {len(rutas_relativas)}"
            if ruta_abs is None or not ruta_abs.exists():
                estado["pil_img"] = None
                mostrar_mensaje(f"{cabecera} — Sin archivo", f"No se encontró la imagen:\n{rel_raw}")
                return

            estado["ruta_actual"] = ruta_abs
            try:
                if HAS_PIL:
                    with Image.open(ruta_abs) as raw_img:
                        img = ImageOps.exif_transpose(raw_img)
                        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                            rgba = img.convert("RGBA")
                            fondo = Image.new("RGBA", rgba.size, (18, 22, 28, 255))
                            img = Image.alpha_composite(fondo, rgba).convert("RGB")
                        elif img.mode != "RGB":
                            img = img.convert("RGB")
                        estado["pil_img"] = img.copy()

                    lbl_nombre.config(text=f"{cabecera} — {ruta_abs.name} ({img.width}x{img.height})")
                    renderizar_en_lienzo()
                else:
                    photo = tk.PhotoImage(file=str(ruta_abs), master=visor)
                    estado["pil_img"] = None
                    estado["img_ref"] = photo
                    lienzo.image = photo
                    lienzo.delete("all")
                    w = max(lienzo.winfo_width(), 200)
                    h = max(lienzo.winfo_height(), 200)
                    lienzo.create_image(w // 2, h // 2, image=photo, anchor=tk.CENTER)
                    lbl_nombre.config(text=f"{cabecera} — {ruta_abs.name}")
            except Exception as exc:
                estado["pil_img"] = None
                mostrar_mensaje(
                    f"{cabecera} — Error al decodificar",
                    f"Archivo: {ruta_abs}\nError: {exc}",
                )

        nav = tk.Frame(visor, bg="#1B222C", height=46)
        nav.pack(fill=tk.X)

        def anterior(_e=None):
            estado["idx"] -= 1
            cargar_actual()

        def siguiente(_e=None):
            estado["idx"] += 1
            cargar_actual()

        if len(rutas_relativas) > 1:
            ttk.Button(nav, text="← Anterior", style="Soft.TButton", command=anterior).pack(side=tk.LEFT, padx=14, pady=8)
            ttk.Button(nav, text="Siguiente →", style="Soft.TButton", command=siguiente).pack(side=tk.LEFT, pady=8)
            visor.bind("<Left>", anterior)
            visor.bind("<Right>", siguiente)

        ttk.Button(nav, text="Cerrar", style="Soft.TButton", command=visor.destroy).pack(side=tk.RIGHT, padx=14, pady=8)
        visor.bind("<Escape>", lambda _e: visor.destroy())
        lienzo.bind("<Configure>", renderizar_en_lienzo)

        visor.update_idletasks()
        visor.lift()
        visor.focus_force()
        visor.after(60, cargar_actual)

    def _abrir_edicion(self, row_id: str, win_detalle: tk.Toplevel | None) -> None:
        reg = self._buscar_registro_por_row_id(row_id)
        if reg is None:
            self._mostrar_toast("El registro ya no existe", es_aviso=True)
            return

        padre = win_detalle if (win_detalle is not None and win_detalle.winfo_exists()) else self.root
        win_edit = tk.Toplevel(padre)
        win_edit.title(f"Editar: {reg.get('Nombre', '')} ({reg.get('ID_Persona', '')})")
        ancho_ed, alto_ed = 560, 520
        win_edit.configure(bg=BG_CARD)
        win_edit.transient(padre)
        posicionar_ventana_en_clic(win_edit, ancho_ed, alto_ed, padre, centrar_en_puntero=True)
        win_edit.grab_set()
        win_edit.bind("<Escape>", lambda _e: win_edit.destroy())

        frame = tk.Frame(win_edit, bg=BG_CARD, padx=16, pady=14)
        frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(frame, text=f"{reg.get('ID_Persona', '')} — {reg.get('Nombre', '')}", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, columnspan=3, sticky=tk.W, pady=(0, 10)
        )

        campos_editables = [
            ("Ubicacion", "Ubicación (de dónde es)"),
            ("Edad", "Edad / año / cumple"),
            ("Fecha", "Fecha"),
            ("Lugar", "Lugar (dónde se quedó)"),
            ("Contacto", "Contacto"),
            ("Dato", "Dato / notas"),
        ]
        vars_edit: dict[str, tk.StringVar] = {
            "Mapa": tk.StringVar(value=reg.get("Mapa", "")),
            "Notas_Ubicacion": tk.StringVar(value=reg.get("Notas_Ubicacion", "")),
        }
        estado_edad_edit = {"previo": None}

        def convertir_edad_edit(v_ed: tk.StringVar, v_fe: tk.StringVar | None):
            actual = v_ed.get().strip()
            if not actual:
                self._mostrar_toast("Escribe edad, año, MM-YYYY o DD-MM-YYYY", es_aviso=True)
                return
            f_ref = parsear_fecha(v_fe.get()) if v_fe is not None else None
            conv, nuevo_prev = alternar_edad_o_anio_con_memoria(actual, estado_edad_edit["previo"], f_ref)
            if conv == actual and nuevo_prev == estado_edad_edit["previo"]:
                return
            estado_edad_edit["previo"] = nuevo_prev
            v_ed.set(conv)

        btn_mapa_ed_ref: list[ttk.Button] = []

        def actualizar_boton_mapa_edit() -> None:
            if not btn_mapa_ed_ref:
                return
            raw_m = vars_edit["Mapa"].get().strip()
            notas_m = vars_edit["Notas_Ubicacion"].get().strip()
            tiene_m = bool(normalizar_url_mapa(raw_m) or extraer_coordenadas_texto(raw_m) or notas_m)
            btn_mapa_ed_ref[0].config(text="📍 Mapa ✓" if tiene_m else "📍 Mapa")

        sug_lug_ed_frame = tk.Frame(frame, bg=ACCENT_SOFT, highlightbackground="#B6D6F6", highlightthickness=1, padx=8, pady=5)
        sug_lug_ed_frame.grid(row=5, column=1, columnspan=2, sticky=tk.EW, pady=(0, 4))
        sug_lug_ed_frame.grid_remove()

        lb_sug_ed = tk.Listbox(
            sug_lug_ed_frame, height=3, bg="#FFFFFF", fg=TEXT_MAIN, selectbackground=ACCENT,
            selectforeground="#FFFFFF", highlightthickness=1, highlightbackground="#B6D6F6",
            relief=tk.FLAT, font=("Segoe UI", 8), activestyle="none",
        )
        lb_sug_ed.pack(fill=tk.X)

        estado_lug_ed = {"cands": [], "aplicando": False}
        filas_ed = {"Ubicacion": 1, "Edad": 2, "Fecha": 3, "Lugar": 4, "Contacto": 6, "Dato": 7}

        for clave, etiqueta in campos_editables:
            fila = filas_ed[clave]
            tk.Label(frame, text=f"{etiqueta}:", bg=BG_CARD, fg=TEXT_MUTED).grid(row=fila, column=0, sticky=tk.W, padx=(0, 10), pady=4)
            var = tk.StringVar(value=reg.get(clave, ""))
            vars_edit[clave] = var

            entry_ed = ttk.Entry(frame, textvariable=var, width=32)
            entry_ed.grid(row=fila, column=1, sticky=tk.EW, pady=4)

            if clave == "Lugar":
                def actualizar_sug_ed(event=None, v_l=var):
                    if estado_lug_ed["aplicando"]:
                        return
                    if event is not None and event.keysym in {"Return", "Escape", "Down", "Up", "Tab"}:
                        return
                    cands = self._buscar_sugerencias_lugar(v_l.get(), limite=5)
                    estado_lug_ed["cands"] = cands
                    lb_sug_ed.delete(0, tk.END)
                    if cands:
                        for c in cands:
                            lb_sug_ed.insert(tk.END, self._formatear_linea_sugerencia_lugar(c))
                        lb_sug_ed.selection_set(0)
                        sug_lug_ed_frame.grid()
                    else:
                        sug_lug_ed_frame.grid_remove()

                def aplicar_sug_ed(_e=None, v_l=var, v_m=vars_edit["Mapa"], v_n=vars_edit["Notas_Ubicacion"]):
                    sel = lb_sug_ed.curselection()
                    idx_s = sel[0] if sel else 0
                    cands = estado_lug_ed["cands"]
                    if 0 <= idx_s < len(cands):
                        it = cands[idx_s]
                        estado_lug_ed["aplicando"] = True
                        try:
                            v_l.set(it.get("lugar", ""))
                            if it.get("mapa"):
                                v_m.set(normalizar_url_mapa(it["mapa"]))
                            if it.get("notas"):
                                v_n.set(it["notas"])
                        finally:
                            estado_lug_ed["aplicando"] = False
                        sug_lug_ed_frame.grid_remove()
                        actualizar_boton_mapa_edit()

                entry_ed.bind("<KeyRelease>", actualizar_sug_ed)
                entry_ed.bind("<Down>", lambda _e: (lb_sug_ed.focus_set(), "break") if sug_lug_ed_frame.winfo_ismapped() else None)
                entry_ed.bind("<Escape>", lambda _e: sug_lug_ed_frame.grid_remove())
                lb_sug_ed.bind("<ButtonRelease-1>", aplicar_sug_ed)
                lb_sug_ed.bind("<Return>", aplicar_sug_ed)
                lb_sug_ed.bind("<Escape>", lambda _e: sug_lug_ed_frame.grid_remove())

                btn_mapa_ed = ttk.Button(frame, text="📍 Mapa", style="Soft.TButton")
                btn_mapa_ed.configure(
                    command=lambda v_m=vars_edit["Mapa"], v_n=vars_edit["Notas_Ubicacion"], v_l=var, parent=win_edit, b=btn_mapa_ed: self._abrir_popup_mapa(
                        v_m, parent, b, var_notas=v_n, var_lugar=v_l, al_guardar_callback=actualizar_boton_mapa_edit
                    )
                )
                btn_mapa_ed.grid(row=fila, column=2, padx=(6, 0), pady=4)
                btn_mapa_ed_ref.append(btn_mapa_ed)
                actualizar_boton_mapa_edit()
            elif clave == "Edad":
                ttk.Button(frame, text="Edad ↔ Año", style="Soft.TButton", command=lambda v_ed=var, v_fe=vars_edit.get("Fecha"): convertir_edad_edit(v_ed, v_fe)).grid(row=fila, column=2, padx=(6, 0), pady=4)
            elif clave == "Fecha":
                btn_cal_ed = ttk.Button(frame, text="Calendario", style="Soft.TButton")
                btn_cal_ed.configure(command=lambda v=var, b=btn_cal_ed: SelectorCalendario(win_edit, v, b))
                btn_cal_ed.grid(row=fila, column=2, padx=(6, 0), pady=4)
            elif clave == "Contacto":
                btn_con_ed = ttk.Button(frame, text="📇 Redes / Tel", style="Soft.TButton")
                btn_con_ed.configure(
                    command=lambda v_c=var, parent=win_edit, b=btn_con_ed: self._abrir_popup_contacto(
                        v_c, parent, b
                    )
                )
                btn_con_ed.grid(row=fila, column=2, padx=(6, 0), pady=4)

        fila_val = 8
        tk.Label(frame, text="Valoración (1-10):", bg=BG_CARD, fg=TEXT_MUTED).grid(row=fila_val, column=0, sticky=tk.W, padx=(0, 10), pady=4)
        var_val_edit = tk.StringVar(value=reg.get("Valoracion", ""))
        ttk.Combobox(frame, textvariable=var_val_edit, values=["", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10"], state="readonly", width=12).grid(row=fila_val, column=1, sticky=tk.W, pady=4)

        fila_rep = fila_val + 1
        tk.Label(frame, text="¿Repetirías?:", bg=BG_CARD, fg=TEXT_MUTED).grid(row=fila_rep, column=0, sticky=tk.W, padx=(0, 10), pady=4)
        rep_edit_box = tk.Frame(frame, bg=BG_CARD)
        rep_edit_box.grid(row=fila_rep, column=1, columnspan=2, sticky=tk.W, pady=4)
        var_rep_edit = tk.StringVar(value=reg.get("Repetirias", ""))
        for opcion in ("Sí", "No", "Quizás"):
            ttk.Radiobutton(rep_edit_box, text=opcion, variable=var_rep_edit, value=opcion).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(rep_edit_box, text="×", style="Soft.TButton", width=2, command=lambda: var_rep_edit.set("")).pack(side=tk.LEFT)

        fila_ksf = fila_rep + 1
        init_k, init_s, init_s_sub, init_f, init_f_sub = parsear_ksf_texto(reg.get("KSF", ""))
        var_k_edit = tk.BooleanVar(value=init_k)
        var_s_edit = tk.BooleanVar(value=init_s)
        var_s_sub_edit = tk.StringVar(value=init_s_sub)
        var_f_edit = tk.BooleanVar(value=init_f)
        var_f_sub_edit = tk.StringVar(value=init_f_sub)

        tk.Label(frame, text="KSF:", bg=BG_CARD, fg=TEXT_MUTED).grid(row=fila_ksf, column=0, sticky=tk.NW, padx=(0, 10), pady=6)
        ksf_edit_box = tk.Frame(frame, bg=BG_CARD)
        ksf_edit_box.grid(row=fila_ksf, column=1, columnspan=2, sticky=tk.W, pady=6)

        ttk.Checkbutton(ksf_edit_box, text="K", variable=var_k_edit).pack(anchor=tk.W)
        s_row = tk.Frame(ksf_edit_box, bg=BG_CARD)
        s_row.pack(anchor=tk.W, pady=(3, 0))
        ttk.Checkbutton(s_row, text="S", variable=var_s_edit).pack(side=tk.LEFT)
        cb_s_edit = ttk.Combobox(s_row, textvariable=var_s_sub_edit, values=["S", "SH", "SM"], state="readonly", width=6)
        cb_s_edit.pack(side=tk.LEFT, padx=(6, 0))
        cb_s_edit.bind("<<ComboboxSelected>>", lambda _e: var_s_edit.set(True))

        f_row = tk.Frame(ksf_edit_box, bg=BG_CARD)
        f_row.pack(anchor=tk.W, pady=(3, 0))
        ttk.Checkbutton(f_row, text="F", variable=var_f_edit).pack(side=tk.LEFT)
        cb_f_edit = ttk.Combobox(f_row, textvariable=var_f_sub_edit, values=["F", "FM", "FH"], state="readonly", width=6)
        cb_f_edit.pack(side=tk.LEFT, padx=(6, 0))
        cb_f_edit.bind("<<ComboboxSelected>>", lambda _e: var_f_edit.set(True))

        def guardar_cambios():
            actual = self._buscar_registro_por_row_id(row_id)
            if actual is None:
                win_edit.destroy()
                return
            estado_lug_ed["aplicando"] = True
            sug_lug_ed_frame.grid_remove()

            ubicacion_anterior = actual.get("Ubicacion", "")
            edad_anterior = actual.get("Edad", "")
            contacto_anterior = actual.get("Contacto", "")

            edad_limpia, fecha_limpia = self._normalizar_y_validar_edad_fecha(vars_edit["Edad"].get(), vars_edit["Fecha"].get())
            actual["Ubicacion"] = vars_edit["Ubicacion"].get().strip()
            actual["Edad"] = edad_limpia
            actual["Fecha"] = fecha_limpia
            actual["Lugar"] = limpiar_etiqueta_lugar(vars_edit["Lugar"].get())
            actual["Mapa"] = normalizar_url_mapa(vars_edit["Mapa"].get())
            actual["Notas_Ubicacion"] = vars_edit["Notas_Ubicacion"].get().strip()
            for clave in ("Contacto", "Dato"):
                actual[clave] = vars_edit[clave].get().strip()
            actual["Valoracion"] = var_val_edit.get().strip()
            actual["Repetirias"] = var_rep_edit.get().strip()
            actual["KSF"] = construir_ksf_texto(var_k_edit.get(), var_s_edit.get(), var_s_sub_edit.get(), var_f_edit.get(), var_f_sub_edit.get())

            pid_actual = (actual.get("ID_Persona") or "").strip().upper()
            cambio_ubicacion = actual["Ubicacion"] != ubicacion_anterior
            cambio_edad = actual["Edad"] != edad_anterior
            cambio_contacto = actual["Contacto"] != contacto_anterior
            sincronizadas = 0

            if pid_actual and (cambio_ubicacion or cambio_edad or cambio_contacto):
                otras = [r for r in self.registros if r.get("_row_id") != row_id and (r.get("ID_Persona") or "").strip().upper() == pid_actual]
                if otras and messagebox.askyesno(
                    "Sincronizar ficha",
                    f"{pid_actual} tiene {len(otras)} entrada(s) más.\n¿Quieres actualizar también Ubicación, Edad/cumple y Contacto en ellas?",
                    parent=win_edit,
                ):
                    for r_otra in otras:
                        if cambio_ubicacion:
                            r_otra["Ubicacion"] = actual["Ubicacion"]
                        if cambio_edad:
                            r_otra["Edad"] = actual["Edad"]
                        if cambio_contacto:
                            r_otra["Contacto"] = actual["Contacto"]
                        sincronizadas += 1

            self._invalidar_cache_conteo()
            self._sobrescribir_csv()
            self._actualizar_valores_filtro_id()
            self._refrescar_lista()
            msg = "Cambios guardados" + (f" (sincronizados en {sincronizadas} entrada(s) de {pid_actual})" if sincronizadas else "")
            self._mostrar_toast(msg)
            win_edit.destroy()
            if win_detalle is not None and win_detalle.winfo_exists():
                self._abrir_detalle(row_id, win_detalle)

        btns = tk.Frame(frame, bg=BG_CARD)
        btns.grid(row=fila_ksf + 1, column=0, columnspan=3, sticky=tk.EW, pady=(14, 0))
        ttk.Button(btns, text="Guardar cambios", style="Accent.TButton", command=guardar_cambios).pack(side=tk.LEFT)
        ttk.Button(btns, text="Cancelar", style="Soft.TButton", command=win_edit.destroy).pack(side=tk.RIGHT)
        frame.columnconfigure(1, weight=1)

    def _hacer_foto_principal(self, row_id: str, ruta_rel: str, win_detalle: tk.Toplevel) -> None:
        reg = self._buscar_registro_por_row_id(row_id)
        if reg is None:
            return
        fotos_lista = [p for p in (reg.get("Fotos") or "").split("|") if p]
        if ruta_rel in fotos_lista and fotos_lista[0] != ruta_rel:
            fotos_lista.remove(ruta_rel)
            fotos_lista.insert(0, ruta_rel)
            reg["Fotos"] = "|".join(fotos_lista)
            self._sobrescribir_csv()
            self._refrescar_lista()
            self._mostrar_toast(f"Foto principal: {Path(ruta_rel).name}")
            self._abrir_detalle(row_id, win_detalle)

    def _quitar_foto_de_ficha(self, row_id: str, ruta_rel: str, win_detalle: tk.Toplevel) -> None:
        reg = self._buscar_registro_por_row_id(row_id)
        if reg is None:
            return
        pid_objetivo = (reg.get("ID_Persona") or "").strip().upper()
        entradas_mismo_id = [r for r in self.registros if pid_objetivo and (r.get("ID_Persona") or "").strip().upper() == pid_objetivo]

        quitar_en_todas = False
        if len(entradas_mismo_id) > 1:
            respuesta = messagebox.askyesnocancel(
                "Quitar fotografía",
                f"¿Quieres quitar '{Path(ruta_rel).name}' de TODAS las entradas de {pid_objetivo}?\n\n"
                "• Sí: la quita de todas las entradas de esta persona.\n• No: la quita solo de esta entrada concreta.",
                parent=win_detalle,
            )
            if respuesta is None:
                return
            quitar_en_todas = bool(respuesta)
        elif not messagebox.askyesno("Quitar fotografía", f"¿Desvincular '{Path(ruta_rel).name}' de este registro?", parent=win_detalle):
            return

        for entrada in (entradas_mismo_id if quitar_en_todas else [reg]):
            entrada["Fotos"] = "|".join(p for p in (entrada.get("Fotos") or "").split("|") if p and p != ruta_rel)

        self._sobrescribir_csv()
        self._refrescar_lista()
        self._mostrar_toast(f"Foto desvinculada ({len(entradas_mismo_id if quitar_en_todas else [reg])} entrada(s))")
        self._abrir_detalle(row_id, win_detalle)

    def _abrir_detalle(self, row_id: str, ventana_previa: tk.Toplevel | None = None, widget_origen: tk.Misc | None = None) -> None:
        mantener_geo = None
        if ventana_previa is not None and ventana_previa.winfo_exists():
            mantener_geo = ventana_previa.geometry()
            ventana_previa.destroy()

        reg = self._buscar_registro_por_row_id(row_id)
        if reg is None:
            self._mostrar_toast("Registro no disponible", es_aviso=True)
            return

        win = tk.Toplevel(self.root)
        win.title(f"Ficha: {reg.get('Nombre', 'Registro')} ({reg.get('ID_Persona', '')})")
        win.minsize(420, 320)
        win.configure(bg=BG_APP)
        win.bind("<Escape>", lambda _e: win.destroy())

        if mantener_geo:
            win.geometry(mantener_geo)
        else:
            posicionar_ventana_en_clic(win, 780, 680, widget_origen, centrar_en_puntero=True)

        acciones = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=14, pady=10)
        acciones.pack(side=tk.BOTTOM, fill=tk.X)

        scroll_wrap = tk.Frame(win, bg=BG_APP)
        scroll_wrap.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        ficha_canvas = tk.Canvas(scroll_wrap, bg=BG_APP, highlightthickness=0)
        ficha_sb = ttk.Scrollbar(scroll_wrap, orient=tk.VERTICAL, command=ficha_canvas.yview)
        ficha_body = tk.Frame(ficha_canvas, bg=BG_APP)

        ficha_body.bind("<Configure>", lambda _e: ficha_canvas.configure(scrollregion=ficha_canvas.bbox("all")))
        ficha_win_id = ficha_canvas.create_window((0, 0), window=ficha_body, anchor="nw")
        ficha_canvas.bind("<Configure>", lambda e: ficha_canvas.itemconfigure(ficha_win_id, width=e.width))
        ficha_canvas.configure(yscrollcommand=ficha_sb.set)

        ficha_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ficha_sb.pack(side=tk.RIGHT, fill=tk.Y)

        entrada_scroll = (win, ficha_canvas)
        self._canvases_desplazables.append(entrada_scroll)

        def _al_cerrar_ficha(_e=None) -> None:
            if entrada_scroll in self._canvases_desplazables:
                self._canvases_desplazables.remove(entrada_scroll)

        win.bind("<Destroy>", _al_cerrar_ficha)

        entradas_mismo_id = self._entradas_de_persona(reg.get("ID_Persona", ""))
        if len(entradas_mismo_id) > 1:
            hist_frame = tk.Frame(ficha_body, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=8)
            hist_frame.pack(fill=tk.X, padx=14, pady=(12, 0))
            tk.Label(hist_frame, text=f"Historial de {reg.get('ID_Persona', '')} ({len(entradas_mismo_id)} entradas)", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).pack(anchor=tk.W, pady=(0, 4))

            for r_entry in entradas_mismo_id:
                fila_h = tk.Frame(hist_frame, bg=BG_CARD)
                fila_h.pack(fill=tk.X, pady=2)
                entry_rid = r_entry.get("_row_id", "")
                es_actual = entry_rid == row_id
                resumen = f"{'▶ ' if es_actual else '• '}{r_entry.get('Fecha') or 'Sin fecha'}"
                for extra_p in (
                    r_entry.get("Lugar") or "",
                    f"★{r_entry['Valoracion']}/10" if r_entry.get("Valoracion") else "",
                    f"Rep:{r_entry['Repetirias']}" if r_entry.get("Repetirias") else "",
                    f"[{r_entry['KSF']}]" if r_entry.get("KSF") else "",
                ):
                    if extra_p:
                        resumen += f" · {extra_p}"
                dato_h = r_entry.get("Dato") or ""
                if dato_h:
                    resumen += f" — {dato_h[:55]}{'...' if len(dato_h) > 55 else ''}"

                tk.Label(fila_h, text=resumen, bg=BG_CARD, font=("Segoe UI", 9, "bold" if es_actual else "normal"), fg=ACCENT if es_actual else TEXT_MAIN).pack(side=tk.LEFT, fill=tk.X, expand=True, anchor=tk.W)
                if not es_actual:
                    ttk.Button(fila_h, text="Abrir", style="Soft.TButton", command=lambda target_rid=entry_rid, parent_win=win: self._abrir_detalle(target_rid, parent_win)).pack(side=tk.RIGHT, padx=(6, 0))

        top = tk.Frame(ficha_body, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=14, pady=12)
        top.pack(fill=tk.X, padx=14, pady=(10, 0))

        campos_ficha = [
            ("ID_Persona", "ID_Persona"), ("Nombre", "Nombre"), ("Ubicacion", "Ubicación"),
            ("Edad", "Edad / Cumple"), ("Fecha", "Fecha"), ("Lugar", "Lugar (dónde se quedó)"),
            ("Mapa", "Enlace / coords mapa"), ("Notas_Ubicacion", "Notas de ubicación"),
            ("Contacto", "Contacto"), ("Dato", "Dato"), ("Valoracion", "Valoración (1-10)"),
            ("Repetirias", "¿Repetirías?"), ("KSF", "KSF"),
        ]

        edad_raw_ficha = reg.get("Edad", "")
        fecha_ref_ficha = parsear_fecha(reg.get("Fecha", ""))
        edad_mostrar_var = tk.StringVar(value=descripcion_detallada_edad_o_anio(edad_raw_ficha, fecha_ref_ficha))
        estado_edad_ficha = {"actual": edad_raw_ficha, "previo": None}

        def alternar_vista_edad_ficha():
            if not estado_edad_ficha["actual"]:
                return
            conv, nuevo_prev = alternar_edad_o_anio_con_memoria(estado_edad_ficha["actual"], estado_edad_ficha["previo"], fecha_ref_ficha)
            estado_edad_ficha["actual"] = conv
            estado_edad_ficha["previo"] = nuevo_prev
            edad_mostrar_var.set(f"{conv} años" if re.fullmatch(r"\d{1,3}", conv) else descripcion_detallada_edad_o_anio(conv, fecha_ref_ficha))

        tipo_edad_ficha, _fc, _ma, _an = parsear_cumpleanos_o_nacimiento(edad_raw_ficha)
        puede_alternar_ficha = tipo_edad_ficha in {"fecha", "mes_anio", "anio", "edad"}

        for row_idx, (clave, etiqueta) in enumerate(campos_ficha):
            valor = f"{reg[clave]} / 10" if (clave == "Valoracion" and reg.get(clave)) else (reg.get(clave, "") or "—")
            tk.Label(top, text=f"{etiqueta}:", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9, "bold")).grid(row=row_idx, column=0, sticky=tk.W, padx=(0, 10), pady=2)
            if clave == "Edad":
                tk.Label(top, textvariable=edad_mostrar_var, bg=BG_CARD, fg=TEXT_MAIN, wraplength=540, justify=tk.LEFT).grid(row=row_idx, column=1, sticky=tk.W, pady=2)
                if puede_alternar_ficha:
                    ttk.Button(top, text="Ver edad / año", style="Soft.TButton", command=alternar_vista_edad_ficha).grid(row=row_idx, column=2, padx=10)
            else:
                tk.Label(top, text=valor, bg=BG_CARD, fg=TEXT_MAIN, wraplength=540, justify=tk.LEFT).grid(row=row_idx, column=1, sticky=tk.W, pady=2)

        url_mapa_ficha = self._resolver_url_mapa(reg.get("Mapa") or reg.get("Lugar") or "")
        if url_mapa_ficha.startswith(("http://", "https://")):
            fila_boton_mapa = 6 if reg.get("Mapa") else 5
            ttk.Button(top, text="Abrir mapa", style="Soft.TButton", command=lambda u=url_mapa_ficha, parent=win: self._abrir_enlace_mapa(u, parent)).grid(row=fila_boton_mapa, column=2, padx=10)

        gal_frame = tk.Frame(ficha_body, bg=BG_CARD, highlightbackground=BORDER_SUBTLE, highlightthickness=1, padx=12, pady=10)
        gal_frame.pack(fill=tk.BOTH, expand=True, padx=14, pady=10)
        tk.Label(gal_frame, text="Fotografías del registro (clic sobre una foto para ampliarla)", bg=BG_CARD, fg=TEXT_MAIN, font=("Segoe UI", 9, "bold")).pack(anchor=tk.W, pady=(0, 8))

        fotos_lista = [p for p in reg.get("Fotos", "").split("|") if p]
        if not fotos_lista:
            tk.Label(gal_frame, text="Este registro no tiene fotografías.", bg=BG_CARD, fg=TEXT_MUTED).pack(pady=20)
        else:
            grid_fotos = tk.Frame(gal_frame, bg=BG_CARD)
            grid_fotos.pack(fill=tk.BOTH, expand=True)
            cols = 3
            for i, ruta_rel in enumerate(fotos_lista):
                mini = self._crear_miniatura(ruta_rel, (175, 175))
                celda = tk.Frame(grid_fotos, bg=BG_APP, highlightbackground=ACCENT if i == 0 else BORDER_SUBTLE, highlightthickness=2 if i == 0 else 1, padx=6, pady=6)
                celda.grid(row=i // cols, column=i % cols, padx=6, pady=6)
                lbl = tk.Label(celda, text=Path(ruta_rel).name if not mini else "", image=mini if mini else "", bg=BG_APP, cursor="hand2")
                lbl.pack()
                caption_txt = f"{Path(ruta_rel).name}  [Principal]" if i == 0 else Path(ruta_rel).name
                lbl_cap = tk.Label(celda, text=caption_txt, bg=BG_APP, fg=ACCENT if i == 0 else TEXT_MUTED, font=("Segoe UI", 8, "bold" if i == 0 else "normal"))
                lbl_cap.pack(pady=(3, 0))
                for w_foto in (lbl, lbl_cap):
                    w_foto.bind("<Button-1>", lambda _e, lista=fotos_lista, idx_f=i, parent=win: self._abrir_visor_foto(lista, idx_f, parent))

                foto_btns = tk.Frame(celda, bg=BG_APP)
                foto_btns.pack(pady=(4, 0))
                if i > 0:
                    ttk.Button(foto_btns, text="Hacer principal", style="Soft.TButton", command=lambda r_foto=ruta_rel, rid=row_id, parent=win: self._hacer_foto_principal(rid, r_foto, parent)).pack(side=tk.LEFT, padx=(0, 4))
                ttk.Button(foto_btns, text="Quitar foto", style="Soft.TButton", command=lambda r_foto=ruta_rel, rid=row_id, parent=win: self._quitar_foto_de_ficha(rid, r_foto, parent)).pack(side=tk.LEFT)

        def anadir_mas_fotos():
            actual = self._buscar_registro_por_row_id(row_id)
            if actual is None:
                return
            nuevas = filedialog.askopenfilenames(
                parent=win, title="Añadir más fotos a esta persona",
                filetypes=[("Imágenes", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("Todos", "*.*")],
            )
            if nuevas:
                pid_objetivo = (actual.get("ID_Persona") or "").strip().upper()
                copiadas = self._copiar_fotos_a_carpeta([Path(x) for x in nuevas], pid_objetivo or self._siguiente_id_persona(), actual.get("Fecha") or formatear_fecha_visible())
                entradas_afectadas = [r for r in self.registros if (r.get("ID_Persona") or "").strip().upper() == pid_objetivo] if pid_objetivo else [actual]
                for entrada in entradas_afectadas:
                    actuales = [p for p in (entrada.get("Fotos") or "").split("|") if p]
                    for foto_nueva in copiadas:
                        if foto_nueva not in actuales:
                            actuales.append(foto_nueva)
                    entrada["Fotos"] = "|".join(actuales)

                self._sobrescribir_csv()
                self._refrescar_lista()
                self._mostrar_toast(f"Añadidas {len(copiadas)} foto(s) en {len(entradas_afectadas)} entrada(s)")
                self._abrir_detalle(row_id, win)

        def borrar_registro():
            actual = self._buscar_registro_por_row_id(row_id)
            if actual is None:
                win.destroy()
                return
            if messagebox.askyesno("Confirmar", "¿Eliminar este registro de datos.csv?\n(Se creará antes una copia de seguridad automática)", parent=win):
                pid_borrado = (actual.get("ID_Persona") or "").strip().upper()
                self._hacer_copia_seguridad(silenciosa=True)
                self.registros = [r for r in self.registros if r.get("_row_id") != row_id]
                self._invalidar_cache_conteo()
                self._sobrescribir_csv()
                self._actualizar_valores_filtro_id()
                self._refrescar_lista()
                self._mostrar_toast("Registro eliminado (respaldo guardado)")
                restantes = self._entradas_de_persona(pid_borrado) if pid_borrado else []
                if restantes:
                    self._abrir_detalle(restantes[0]["_row_id"], win)
                else:
                    win.destroy()

        ttk.Button(acciones, text="Editar registro", style="Accent.TButton", command=lambda: self._abrir_edicion(row_id, win)).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(acciones, text="+ Nueva visita/entrada", style="Soft.TButton", command=lambda r_actual=reg, parent=win: self._preparar_nueva_entrada_desde_ficha(r_actual, parent)).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(acciones, text="+ Añadir más fotos", style="Soft.TButton", command=anadir_mas_fotos).pack(side=tk.LEFT)
        ttk.Button(acciones, text="Eliminar registro", style="Soft.TButton", command=borrar_registro).pack(side=tk.RIGHT)


if __name__ == "__main__":
    root = tk.Tk()
    AppRegistro(root)
    root.mainloop()
