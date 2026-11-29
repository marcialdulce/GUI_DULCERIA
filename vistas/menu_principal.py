import threading
import tkinter as tk
from tkinter import messagebox
from vistas import estilos
from vistas.panel_inicio import PanelInicio
from vistas.panel_ventas import PanelVentas
from vistas.panel_cobros import PanelCobros
from vistas.panel_tickets import PanelTickets
from vistas.panel_inventario import PanelInventario
from vistas.panel_apartados import PanelApartados
from vistas.panel_historial import PanelHistorial
from vistas.panel_proveedores import PanelProveedores
from vistas.panel_cierre_caja import PanelCierreCaja
from vistas.header import LogoDulceriaHeader
from vistas.panel_reportes import PanelReportes
from vistas.componentes_ux import (
    ToastNotificacion,
    VentanaNotificacionesAdmin,
    VentanaUsuariosEnLinea,
)

SECCION_COBROS = "COBROS Y PAGOS"
MS_SONDEO_ADMIN = 6000
MS_LATIDO_ONLINE = 30000


class MenuPrincipal(tk.Frame):
    def __init__(self, parent, controlador):
        super().__init__(parent, bg=estilos.FONDO)
        self.controlador = controlador
        self.rol_actual = None
        self.usuario_actual = ""
        self.opciones_actuales = []

        self._after_sondeo = None
        self._after_latido = None
        self._sondeo_en_curso = False
        self._ultimo_conteo_notif = 0
        self._ventana_notif = None

        self.header = LogoDulceriaHeader(
            parent=self,
            usuario_activo="",
            comando_logout=self.controlador.cerrar_sesion,
            logo_path="assets/logo_dulce.jpg",
            user_icon_path="assets/user_icon.png",
        )
        self.header.pack(fill="x")

        self.menu = tk.Frame(self, bg=estilos.ROSA_MENU, height=42)
        self.menu.pack(fill="x")
        self.menu.pack_propagate(False)

        self.contenido = tk.Frame(self, bg=estilos.FONDO)
        self.contenido.pack(fill="both", expand=True)
        self.botones_menu = {}

    def _detener_monitoreo(self):
        if self._after_sondeo is not None:
            try:
                self.after_cancel(self._after_sondeo)
            except Exception:
                pass
            self._after_sondeo = None
        if self._after_latido is not None:
            try:
                self.after_cancel(self._after_latido)
            except Exception:
                pass
            self._after_latido = None

    def configurar_acceso(self, usuario, rol, opciones_permitidas, notifs_iniciales=0):
        self._detener_monitoreo()
        self.usuario_actual = usuario
        self.rol_actual = rol
        self.opciones_actuales = opciones_permitidas
        self._ultimo_conteo_notif = int(notifs_iniciales or 0)

        es_admin = bool(usuario and rol == "Administrador")
        if usuario:
            self.header.actualizar_usuario(f"{usuario} ({rol})")
        self.header.configurar_modo_admin(
            es_admin,
            comando_notificaciones=self.abrir_panel_notificaciones,
            comando_en_linea=self.abrir_usuarios_en_linea,
        )

        for widget in self.menu.winfo_children():
            widget.destroy()
        self.botones_menu.clear()

        for opcion in opciones_permitidas:
            boton = tk.Button(
                self.menu,
                text=opcion,
                bg=estilos.ROSA_MENU,
                fg=estilos.BLANCO,
                activebackground=estilos.ROSA_MENU_ACTIVO,
                activeforeground=estilos.BLANCO,
                bd=0,
                relief="flat",
                font=("Arial", 9, "bold"),
                cursor="hand2",
                command=lambda op=opcion: self.mostrar_seccion(op),
            )
            boton.pack(side="left", fill="both", expand=True)
            self.botones_menu[opcion] = boton

        if opciones_permitidas:
            self.mostrar_seccion(opciones_permitidas[0])

        if usuario:
            self._programar_latido()

        if es_admin:
            self.header.actualizar_notificaciones(self._ultimo_conteo_notif)
            self._programar_sondeo_admin(inmediato=True)
            if self._ultimo_conteo_notif > 0:
                self.after(350, self.abrir_panel_notificaciones)

    def _programar_latido(self):
        if not self.usuario_actual:
            return
        threading.Thread(target=self.controlador.registrar_actividad_escritorio, daemon=True).start()
        self._after_latido = self.after(MS_LATIDO_ONLINE, self._programar_latido)

    def _programar_sondeo_admin(self, inmediato=False):
        if self.rol_actual != "Administrador" or not self.usuario_actual:
            return
        espera = 1500 if inmediato else MS_SONDEO_ADMIN
        self._after_sondeo = self.after(espera, self._ejecutar_sondeo_admin)

    def _ejecutar_sondeo_admin(self):
        if self.rol_actual != "Administrador" or not self.usuario_actual:
            return
        if self._sondeo_en_curso:
            self._programar_sondeo_admin()
            return

        self._sondeo_en_curso = True

        def worker():
            try:
                conteo = self.controlador.contar_notificaciones_pendientes()
                en_linea = len(self.controlador.obtener_usuarios_en_linea())
                reciente = None
                if conteo > self._ultimo_conteo_notif:
                    lista = self.controlador.obtener_notificaciones_pendientes()
                    reciente = lista[0] if lista else None
                if self.winfo_exists():
                    self.after(0, lambda: self._aplicar_sondeo_admin(conteo, en_linea, reciente))
            except Exception:
                if self.winfo_exists():
                    self.after(0, self._finalizar_sondeo_error)

        threading.Thread(target=worker, daemon=True).start()

    def _finalizar_sondeo_error(self):
        self._sondeo_en_curso = False
        self._programar_sondeo_admin()

    def _aplicar_sondeo_admin(self, conteo, en_linea, reciente):
        self._sondeo_en_curso = False
        if self.rol_actual != "Administrador" or not self.usuario_actual:
            return

        subio = conteo > self._ultimo_conteo_notif
        self._ultimo_conteo_notif = conteo
        self.header.actualizar_notificaciones(conteo)
        self.header.actualizar_en_linea(en_linea)

        if subio and reciente:
            ToastNotificacion(self, reciente, on_click=self.abrir_panel_notificaciones)
            if self._ventana_notif and self._ventana_notif.winfo_exists():
                self._ventana_notif.cargar_notificaciones()

        self._programar_sondeo_admin()

    def abrir_panel_notificaciones(self):
        if self._ventana_notif and self._ventana_notif.winfo_exists():
            self._ventana_notif.lift()
            self._ventana_notif.cargar_notificaciones()
            return

        def al_actualizar(nuevo_total):
            self._ultimo_conteo_notif = nuevo_total
            self.header.actualizar_notificaciones(nuevo_total)

        self._ventana_notif = VentanaNotificacionesAdmin(
            self,
            self.controlador,
            on_actualizado=al_actualizar,
        )

    def abrir_usuarios_en_linea(self):
        VentanaUsuariosEnLinea(self, self.controlador)

    def mostrar_seccion(self, opcion):
        if opcion not in self.opciones_actuales:
            messagebox.showerror("Acceso restringido", "Tu cuenta no tiene permiso para abrir esta sección.")
            return

        for nombre, boton in self.botones_menu.items():
            boton.config(bg=estilos.ROSA_MENU_ACTIVO if nombre == opcion else estilos.ROSA_MENU)

        for widget in self.contenido.winfo_children():
            widget.destroy()

        paneles = {
            "INICIO": lambda: PanelInicio(self.contenido, self.controlador, self.mostrar_seccion),
            "NUEVA VENTA": lambda: PanelVentas(self.contenido, self.controlador, ir_a_cobros=lambda: self.mostrar_seccion(SECCION_COBROS)),
            "PUNTO DE VENTA": lambda: PanelVentas(self.contenido, self.controlador, modo_punto_venta=True, ir_a_cobros=lambda: self.mostrar_seccion(SECCION_COBROS)),
            "COBROS Y PAGOS": lambda: PanelCobros(self.contenido, self.controlador),
            "INVENTARIO": lambda: PanelInventario(self.contenido, self.controlador),
            "APARTADOS": lambda: PanelApartados(self.contenido, self.controlador),
            "PROVEEDORES": lambda: PanelProveedores(self.contenido, self.controlador),
            "HISTORIAL": lambda: PanelHistorial(self.contenido, self.controlador),
            "HISTORIAL DE VENTAS": lambda: PanelHistorial(self.contenido, self.controlador),
            "TICKETS": lambda: PanelTickets(self.contenido, self.controlador),
            "CIERRE DE CAJA": lambda: PanelCierreCaja(self.contenido, self.controlador),
            "REPORTES": lambda: PanelReportes(self.contenido, self.controlador),
        }

        generador_panel = paneles.get(opcion)
        if generador_panel:
            panel = generador_panel()
            panel.pack(fill="both", expand=True)