    def _abrir_visor_foto(self, rutas_relativas: list[str], indice_inicial: int, padre: tk.Toplevel) -> None:
        if not rutas_relativas:
            self._mostrar_toast("No hay fotografías para ampliar", es_aviso=True)
            return

        visor = tk.Toplevel(padre)
        visor.title("Visor de fotografía")
        visor.geometry("900x700")
        visor.configure(bg="#12161C")
        visor.transient(padre)
        visor.lift()
        visor.focus_force()

        estado = {"idx": indice_inicial % len(rutas_relativas), "img_ref": None}

        top_bar = tk.Frame(visor, bg="#1B222C", height=44)
        top_bar.pack(fill=tk.X)
        lbl_nombre = tk.Label(top_bar, text="", bg="#1B222C", fg="#FFFFFF", font=("Segoe UI", 10, "bold"))
        lbl_nombre.pack(side=tk.LEFT, padx=14, pady=10)

        lbl_canvas = tk.Label(visor, bg="#12161C", fg="#CCCCCC", wraplength=840, justify=tk.CENTER)
        lbl_canvas.pack(fill=tk.BOTH, expand=True, padx=16, pady=12)

        def mostrar_actual():
            if not visor.winfo_exists():
                return
            idx = estado["idx"] % len(rutas_relativas)
            estado["idx"] = idx
            rel_raw = rutas_relativas[idx]
            ruta_abs = resolver_ruta_foto_segura(rel_raw)

            if ruta_abs is None:
                # Respaldo por si el CSV tenía una ruta antigua válida dentro de BASE_DIR
                candidata = (BASE_DIR / rel_raw.replace("\\", "/")).resolve()
                try:
                    candidata.relative_to(BASE_DIR.resolve())
                    ruta_abs = candidata if candidata.exists() else None
                except ValueError:
                    ruta_abs = None

            if ruta_abs is None:
                lbl_nombre.config(text=f"{idx + 1} / {len(rutas_relativas)} — Ruta no válida")
                lbl_canvas.config(image="", text=f"Ruta bloqueada o no válida: {rel_raw}")
                return

            lbl_nombre.config(text=f"{idx + 1} / {len(rutas_relativas)} — {ruta_abs.name}")
            if not ruta_abs.exists():
                lbl_canvas.config(image="", text=f"Archivo no encontrado: {ruta_abs}")
                return

            visor.update_idletasks()
            w_max = max(visor.winfo_width() - 40, 640)
            h_max = max(visor.winfo_height() - 110, 480)
            try:
                if HAS_PIL:
                    with Image.open(ruta_abs) as raw_img:
                        img = ImageOps.exif_transpose(raw_img).copy()
                    img.thumbnail((w_max, h_max))
                    photo = ImageTk.PhotoImage(img, master=visor)
                    estado["img_ref"] = photo
                    lbl_canvas.config(image=photo, text="")
                else:
                    photo = tk.PhotoImage(file=str(ruta_abs), master=visor)
                    estado["img_ref"] = photo
                    lbl_canvas.config(image=photo, text="")
            except Exception as exc:
                lbl_canvas.config(image="", text=f"No se pudo abrir la imagen:\n{exc}")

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
        visor.after(30, mostrar_actual)
