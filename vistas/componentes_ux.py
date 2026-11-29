import contextlib
import threading
import time
import tkinter as tk
from tkinter import ttk
from vistas import estilos

FUENTE_UI = "Segoe UI"
COLOR_MARCA = "#C2284E"
COLOR_BLANCO = "#FFFFFF"
COLOR_FONDO_CARD = COLOR_BLANCO
COLOR_VERDE = "#27AE60"
COLOR_ROJO = "#C0392B"
COLOR_AMBAR = "#D68910"

PLATAFORMA_ESCRITORIO = "Escritorio"
ESTADO_CORRECTO = "CORRECTO"
ESTADO_FALTANTE = "FALTANTE"
ESTADO_SOBRANTE = "SOBRANTE"


class DialogoCargando(tk.Toplevel):
    """Modal compacto con barra animada que no congela la interfaz."""

    def __init__(self, parent, titulo="Procesando", mensaje="Espere un momento..."):
        raiz = parent.winfo_toplevel()
        super().__init__(raiz)
        self.overrideredirect(True)
        self.transient(raiz)
        self.configure(bg=COLOR_MARCA)
        self.protocol("WM_DELETE_WINDOW", lambda: None)

        marco = tk.Frame(self, bg=COLOR_FONDO_CARD, padx=26, pady=22)
        marco.pack(fill="both", expand=True, padx=2, pady=2)

        tk.Label(
            marco,
            text=titulo,
            font=(FUENTE_UI, 12, "bold"),
            fg=COLOR_MARCA,
            bg=COLOR_FONDO_CARD,
        ).pack(pady=(0, 6))

        self.lbl_mensaje = tk.Label(
            marco,
            text=mensaje,
            font=(FUENTE_UI, 10),
            fg="#4A2E35",
            bg=COLOR_FONDO_CARD,
            wraplength=300,
            justify="center",
        )
        self.lbl_mensaje.pack(pady=(0, 14))

        self.barra = ttk.Progressbar(marco, mode="indeterminate", length=280)
        self.barra.pack(pady=(0, 6))
        self.barra.start(12)

        tk.Label(
            marco,
            text="Conectando con Dulcería Algorrico...",
            font=(FUENTE_UI, 8),
            fg="#888888",
            bg=COLOR_FONDO_CARD,
        ).pack()

        self.update_idletasks()
        ancho = max(350, self.winfo_reqwidth())
        alto = max(145, self.winfo_reqheight())
        px = raiz.winfo_rootx() + (raiz.winfo_width() // 2) - (ancho // 2)
        py = raiz.winfo_rooty() + (raiz.winfo_height() // 2) - (alto // 2)
        self.geometry(f"{ancho}x{alto}+{max(0, px)}+{max(0, py)}")

        with contextlib.suppress(tk.TclError):
            self.grab_set()

    def cerrar(self):
        with contextlib.suppress(Exception):
            self.barra.stop()
        with contextlib.suppress(Exception):
            self.grab_release()
        if self.winfo_exists():
            self.destroy()


def ejecutar_con_carga(parent, titulo, mensaje, tarea_fn, min_segundos=0.8):
    """Ejecuta tarea_fn en segundo plano manteniendo la barra animada visible."""
    dlg = DialogoCargando(parent, titulo=titulo, mensaje=mensaje)
    estado = {"resultado": None, "error": None}

    def worker():
        inicio = time.monotonic()
        try:
            estado["resultado"] = tarea_fn()
        except Exception as exc:
            estado["error"] = exc
        finally:
            transcurrido = time.monotonic() - inicio
            if transcurrido < min_segundos:
                time.sleep(min_segundos - transcurrido)
            with contextlib.suppress(Exception):
                dlg.after(0, dlg.cerrar)

    threading.Thread(target=worker, daemon=True).start()
    parent.winfo_toplevel().wait_window(dlg)
    return estado["resultado"], estado["error"]


class ToastNotificacion(tk.Toplevel):
    """Aviso discreto en la esquina inferior derecha cuando llega un cierre en tiempo real."""

    def __init__(self, parent, notificacion, on_click=None, duracion_ms=7000):
        raiz = parent.winfo_toplevel()
        super().__init__(raiz)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.on_click = on_click

        estado = str(notificacion.get("estado", ESTADO_CORRECTO)).upper()
        if estado == ESTADO_FALTANTE:
            color_acento = COLOR_ROJO
            etiqueta = f"FALTANTE: -${abs(float(notificacion.get('diferencia', 0))):,.2f}"
        elif estado == ESTADO_SOBRANTE:
            color_acento = COLOR_AMBAR
            etiqueta = f"SOBRANTE: +${abs(float(notificacion.get('diferencia', 0))):,.2f}"
        else:
            color_acento = COLOR_VERDE
            etiqueta = "CORTE CORRECTO ($0.00)"

        self.configure(bg=color_acento)
        contenedor = tk.Frame(self, bg=COLOR_BLANCO, padx=14, pady=10, cursor="hand2")
        contenedor.pack(fill="both", expand=True, padx=(6, 2), pady=2)

        lbl1 = tk.Label(
            contenedor,
            text="🔔 Nuevo cierre de caja registrado",
            font=(FUENTE_UI, 9, "bold"),
            fg=color_acento,
            bg=COLOR_BLANCO,
            anchor="w",
        )
        lbl1.pack(fill="x")

        caja = notificacion.get("numero_caja", "N/D")
        cajero = notificacion.get("nombre_cajero", "Cajero")
        plat = notificacion.get("plataforma", PLATAFORMA_ESCRITORIO)
        lbl2 = tk.Label(
            contenedor,
            text=f"{caja} ({plat}) • {cajero}\n{etiqueta} — Clic para abrir",
            font=(FUENTE_UI, 9),
            fg="#333333",
            bg=COLOR_BLANCO,
            justify="left",
            anchor="w",
        )
        lbl2.pack(fill="x", pady=(3, 0))

        for w in (contenedor, lbl1, lbl2):
            w.bind("<Button-1>", self._al_hacer_clic)

        self.update_idletasks()
        ancho = 330
        alto = max(84, self.winfo_reqheight())
        x = raiz.winfo_rootx() + raiz.winfo_width() - ancho - 24
        y = raiz.winfo_rooty() + raiz.winfo_height() - alto - 28
        self.geometry(f"{ancho}x{alto}+{max(0, x)}+{max(0, y)}")

        self.after(duracion_ms, self._cerrar_seguro)

    def _al_hacer_clic(self, _event=None):
        self._cerrar_seguro()
        if callable(self.on_click):
            self.on_click()

    def _cerrar_seguro(self):
        if self.winfo_exists():
            self.destroy()


class VentanaNotificacionesAdmin(tk.Toplevel):
    """Panel de notificaciones de cierres de caja: al abrir un mensaje desaparece de pendientes."""

    def __init__(self, parent, controlador, on_actualizado=None):
        raiz = parent.winfo_toplevel()
        super().__init__(raiz)
        self.controlador = controlador
        self.on_actualizado = on_actualizado
        self.title("Notificaciones de Cierres de Caja")
        self.configure(bg=estilos.FONDO)
        self.transient(raiz)

        ancho, alto = 620, 480
        x = raiz.winfo_rootx() + (raiz.winfo_width() // 2) - (ancho // 2)
        y = raiz.winfo_rooty() + (raiz.winfo_height() // 2) - (alto // 2)
        self.geometry(f"{ancho}x{alto}+{max(0, x)}+{max(0, y)}")

        encabezado = tk.Frame(self, bg=COLOR_MARCA, height=52)
        encabezado.pack(fill="x")
        encabezado.pack_propagate(False)

        self.lbl_titulo = tk.Label(
            encabezado,
            text="🔔 Cierres de Caja Pendientes",
            font=(FUENTE_UI, 12, "bold"),
            fg=COLOR_BLANCO,
            bg=COLOR_MARCA,
        )
        self.lbl_titulo.pack(side="left", padx=16)

        tk.Button(
            encabezado,
            text="Actualizar",
            bg="#F4D03F",
            fg="#000000",
            font=(FUENTE_UI, 9, "bold"),
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=4,
            command=self.cargar_notificaciones,
        ).pack(side="right", padx=14)

        tk.Label(
            self,
            text="Haz clic en un mensaje para revisar el detalle completo del corte. Al abrirlo se marcará como leído.",
            font=(FUENTE_UI, 9),
            fg="#555555",
            bg=estilos.FONDO,
        ).pack(fill="x", padx=16, pady=(10, 6))

        contenedor_scroll = tk.Frame(self, bg=estilos.FONDO)
        contenedor_scroll.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self.canvas = tk.Canvas(contenedor_scroll, bg=estilos.FONDO, highlightthickness=0)
        sb = ttk.Scrollbar(contenedor_scroll, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.frame_lista = tk.Frame(self.canvas, bg=estilos.FONDO)
        self.win_id = self.canvas.create_window((0, 0), window=self.frame_lista, anchor="nw")
        self.frame_lista.bind(
            "<Configure>",
            lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfig(self.win_id, width=e.width),
        )

        self.cargar_notificaciones()

    def cargar_notificaciones(self):
        for w in self.frame_lista.winfo_children():
            w.destroy()
        tk.Label(
            self.frame_lista,
            text="Consultando cierres pendientes...",
            font=(FUENTE_UI, 10, "italic"),
            fg="#666666",
            bg=estilos.FONDO,
        ).pack(pady=30)

        def worker():
            datos = self.controlador.obtener_notificaciones_pendientes()
            if self.winfo_exists():
                self.after(0, lambda: self._pintar_lista(datos))

        threading.Thread(target=worker, daemon=True).start()

    def _pintar_lista(self, notificaciones):
        if not self.winfo_exists():
            return
        for w in self.frame_lista.winfo_children():
            w.destroy()

        total = len(notificaciones)
        self.lbl_titulo.config(text=f"🔔 Cierres de Caja Pendientes ({total})")
        if callable(self.on_actualizado):
            self.on_actualizado(total)

        if not notificaciones:
            tk.Label(
                self.frame_lista,
                text="No tienes notificaciones pendientes por revisar.",
                font=(FUENTE_UI, 11),
                fg="#666666",
                bg=estilos.FONDO,
            ).pack(pady=50)
            return

        for notif in notificaciones:
            self._crear_tarjeta_notif(notif)

    def _crear_tarjeta_notif(self, notif):
        estado = str(notif.get("estado", ESTADO_CORRECTO)).upper()
        dif = float(notif.get("diferencia") or 0.0)
        if estado == ESTADO_FALTANTE:
            color_borde, fondo_badge, txt_badge = COLOR_ROJO, "#FDEDEC", f"⚠ FALTANTE (-${abs(dif):,.2f})"
        elif estado == ESTADO_SOBRANTE:
            color_borde, fondo_badge, txt_badge = COLOR_AMBAR, "#FEF9E7", f"ℹ SOBRANTE (+${abs(dif):,.2f})"
        else:
            color_borde, fondo_badge, txt_badge = COLOR_VERDE, "#EAFAF1", "✔ CORRECTO ($0.00)"

        borde = tk.Frame(self.frame_lista, bg=color_borde)
        borde.pack(fill="x", pady=5, padx=4)

        card = tk.Frame(borde, bg=COLOR_BLANCO, padx=12, pady=10, cursor="hand2")
        card.pack(fill="x", padx=(5, 1), pady=1)

        fila_top = tk.Frame(card, bg=COLOR_BLANCO)
        fila_top.pack(fill="x")

        fecha = notif.get("fecha_cierre")
        fecha_txt = fecha.strftime("%d/%m/%Y %H:%M") if hasattr(fecha, "strftime") else str(fecha or "")
        titulo_txt = (
            f"{notif.get('numero_caja', 'N/D')}  •  "
            f"Cajero: {notif.get('nombre_cajero', 'N/D')}  "
            f"({notif.get('plataforma', PLATAFORMA_ESCRITORIO)})"
        )

        tk.Label(
            fila_top,
            text=titulo_txt,
            font=(FUENTE_UI, 10, "bold"),
            fg="#222222",
            bg=COLOR_BLANCO,
        ).pack(side="left")

        tk.Label(
            fila_top,
            text=txt_badge,
            font=(FUENTE_UI, 9, "bold"),
            fg=color_borde,
            bg=fondo_badge,
            padx=8,
            pady=2,
        ).pack(side="right")

        fila_bot = tk.Frame(card, bg=COLOR_BLANCO)
        fila_bot.pack(fill="x", pady=(6, 0))

        tk.Label(
            fila_bot,
            text=(
                f"Fondo inicial: ${float(notif.get('monto_inicial', 0)):,.2f}   |   "
                f"Reportado: ${float(notif.get('monto_real', 0)):,.2f}   |   {fecha_txt}"
            ),
            font=(FUENTE_UI, 9),
            fg="#555555",
            bg=COLOR_BLANCO,
        ).pack(side="left")

        tk.Button(
            fila_bot,
            text="Abrir mensaje",
            bg=COLOR_MARCA,
            fg=COLOR_BLANCO,
            font=(FUENTE_UI, 8, "bold"),
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=3,
            command=lambda n=notif: self._abrir_detalle_y_desaparecer(n),
        ).pack(side="right")

    def _abrir_detalle_y_desaparecer(self, notif):
        # Marca como leída de inmediato para que desaparezca de pendientes al abrirse
        id_notif = notif["id_notificacion"]
        threading.Thread(
            target=self.controlador.marcar_notificacion_leida,
            args=(id_notif,),
            daemon=True,
        ).start()

        detalle = tk.Toplevel(self)
        detalle.title(f"Detalle de Corte #{notif.get('id_corte_caja', '')}")
        detalle.configure(bg=COLOR_BLANCO)
        detalle.transient(self)
        detalle.grab_set()

        estado = str(notif.get("estado", ESTADO_CORRECTO)).upper()
        dif = float(notif.get("diferencia") or 0.0)
        if estado == ESTADO_FALTANTE:
            color_est, fondo_est = COLOR_ROJO, "#FDEDEC"
            resumen_est = f"FALTANTE EN CAJA: -${abs(dif):,.2f}"
        elif estado == ESTADO_SOBRANTE:
            color_est, fondo_est = COLOR_AMBAR, "#FEF9E7"
            resumen_est = f"SOBRANTE EN CAJA: +${abs(dif):,.2f}"
        else:
            color_est, fondo_est = COLOR_VERDE, "#EAFAF1"
            resumen_est = "CORTE CORRECTO (SIN DIFERENCIAS)"

        tk.Label(
            detalle,
            text=f"Reporte de Cierre — {notif.get('numero_caja', 'N/D')}",
            font=(FUENTE_UI, 13, "bold"),
            fg=COLOR_MARCA,
            bg=COLOR_BLANCO,
        ).pack(pady=(16, 4))

        fecha = notif.get("fecha_cierre")
        fecha_txt = fecha.strftime("%d/%m/%Y %H:%M:%S") if hasattr(fecha, "strftime") else str(fecha or "")

        banner = tk.Frame(detalle, bg=fondo_est, highlightbackground=color_est, highlightthickness=1)
        banner.pack(fill="x", padx=22, pady=10)
        tk.Label(
            banner,
            text=resumen_est,
            font=(FUENTE_UI, 11, "bold"),
            fg=color_est,
            bg=fondo_est,
            pady=8,
        ).pack()

        tabla = tk.Frame(detalle, bg=COLOR_BLANCO)
        tabla.pack(fill="x", padx=26, pady=6)

        filas = [
            ("Corte #:", str(notif.get("id_corte_caja", "N/D"))),
            ("Cajero:", str(notif.get("nombre_cajero", "N/D"))),
            ("Origen / Plataforma:", str(notif.get("plataforma", PLATAFORMA_ESCRITORIO))),
            ("Fecha y hora:", fecha_txt),
            ("Cantidad inicial (Fondo):", f"${float(notif.get('monto_inicial', 0)):,.2f}"),
            ("Monto correcto esperado:", f"${float(notif.get('monto_esperado', 0)):,.2f}"),
            ("Efectivo reportado:", f"${float(notif.get('monto_real', 0)):,.2f}"),
        ]

        for idx, (k, v) in enumerate(filas):
            tk.Label(tabla, text=k, font=(FUENTE_UI, 9, "bold"), fg="#555555", bg=COLOR_BLANCO).grid(
                row=idx, column=0, sticky="w", pady=3
            )
            tk.Label(tabla, text=v, font=(FUENTE_UI, 9), fg="#222222", bg=COLOR_BLANCO).grid(
                row=idx, column=1, sticky="e", pady=3
            )
        tabla.grid_columnconfigure(1, weight=1)

        tk.Button(
            detalle,
            text="ENTENDIDO (CERRAR)",
            bg=COLOR_MARCA,
            fg=COLOR_BLANCO,
            font=(FUENTE_UI, 9, "bold"),
            relief="flat",
            cursor="hand2",
            padx=18,
            pady=7,
            command=detalle.destroy,
        ).pack(pady=(14, 16))

        detalle.update_idletasks()
        ancho = max(440, detalle.winfo_reqwidth() + 24)
        alto = max(430, detalle.winfo_reqheight() + 10)
        x = self.winfo_rootx() + (self.winfo_width() // 2) - (ancho // 2)
        y = self.winfo_rooty() + (self.winfo_height() // 2) - (alto // 2)
        detalle.geometry(f"{ancho}x{alto}+{max(0, x)}+{max(0, y)}")

        # Recarga la lista para que el mensaje desaparezca enseguida
        self.after(250, self.cargar_notificaciones)


class VentanaUsuariosEnLinea(tk.Toplevel):
    """Muestra qué usuarios están conectados actualmente desde Escritorio, Web o Móvil."""

    def __init__(self, parent, controlador):
        raiz = parent.winfo_toplevel()
        super().__init__(raiz)
        self.controlador = controlador
        self.title("Usuarios en línea")
        self.configure(bg=estilos.FONDO)
        self.transient(raiz)

        ancho, alto = 380, 300
        x = raiz.winfo_rootx() + (raiz.winfo_width() // 2) - (ancho // 2)
        y = raiz.winfo_rooty() + (raiz.winfo_height() // 2) - (alto // 2)
        self.geometry(f"{ancho}x{alto}+{max(0, x)}+{max(0, y)}")

        tk.Label(
            self,
            text="🟢 Sesiones activas en tiempo real",
            font=(FUENTE_UI, 11, "bold"),
            fg="#1E8449",
            bg=estilos.FONDO,
        ).pack(pady=(14, 8))

        self.lista = tk.Frame(self, bg=estilos.FONDO)
        self.lista.pack(fill="both", expand=True, padx=16, pady=4)

        tk.Button(
            self,
            text="Cerrar",
            bg=COLOR_MARCA,
            fg=COLOR_BLANCO,
            font=(FUENTE_UI, 9, "bold"),
            relief="flat",
            cursor="hand2",
            padx=16,
            pady=5,
            command=self.destroy,
        ).pack(pady=(6, 12))

        self._cargar()

    def _cargar(self):
        tk.Label(self.lista, text="Consultando...", bg=estilos.FONDO, fg="#666666").pack(pady=20)

        def worker():
            activos = self.controlador.obtener_usuarios_en_linea()
            if self.winfo_exists():
                self.after(0, lambda: self._pintar(activos))

        threading.Thread(target=worker, daemon=True).start()

    def _pintar(self, activos):
        if not self.winfo_exists():
            return
        for w in self.lista.winfo_children():
            w.destroy()

        if not activos:
            tk.Label(
                self.lista, text="No hay otros usuarios activos ahora.", bg=estilos.FONDO, fg="#666666"
            ).pack(pady=20)
            return

        for u in activos:
            fila = tk.Frame(self.lista, bg=COLOR_BLANCO, bd=1, relief="solid", padx=10, pady=7)
            fila.pack(fill="x", pady=4)
            tk.Label(
                fila,
                text=f"● {u.get('username', '')} ({u.get('rol', '')})",
                font=(FUENTE_UI, 9, "bold"),
                fg="#1E8449",
                bg=COLOR_BLANCO,
            ).pack(side="left")
            tk.Label(
                fila,
                text=u.get("plataforma", PLATAFORMA_ESCRITORIO),
                font=(FUENTE_UI, 8, "bold"),
                fg="#3A8D96",
                bg="#EAF2F8",
                padx=6,
                pady=2,
            ).pack(side="right")