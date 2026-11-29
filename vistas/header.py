import tkinter as tk
from datetime import datetime
from PIL import Image, ImageTk

FUENTE_UI = "Segoe UI"
FUENTE_BASE = "Arial"
COLOR_FONDO = "#F9C0CB"
COLOR_BLANCO = "#FFFFFF"
COLOR_TEXTO_OSCURO = "#4A2E35"


class LogoDulceriaHeader(tk.Frame):
    """Encabezado principal adaptable de Dulcería Algorrico."""

    def __init__(
        self,
        parent,
        usuario_activo="Usuario",
        comando_logout=None,
        logo_path="assets/logo_dulce.jpg",
        user_icon_path="assets/user_icon.png",
        *args,
        **kwargs,
    ):
        super().__init__(parent, bg=COLOR_FONDO, height=96, *args, **kwargs)
        self.pack_propagate(False)

        self.usuario_activo = usuario_activo
        self.comando_logout = comando_logout
        self.logo_path = logo_path
        self.user_icon_path = user_icon_path
        self._after_reloj = None
        self._cmd_notificaciones = None
        self._cmd_en_linea = None

        self._construir_ui()

    def _construir_ui(self):
        for widget in self.winfo_children():
            widget.destroy()

        frame_logo = tk.Frame(self, bg=COLOR_FONDO)
        frame_logo.pack(side="left", padx=15, pady=8)

        try:
            img = Image.open(self.logo_path)
            alto_deseado = 68
            ancho_original, alto_original = img.size
            ancho_deseado = int((ancho_original * alto_deseado) / alto_original)

            img = img.resize((ancho_deseado, alto_deseado), Image.Resampling.LANCZOS)
            self.logo_img = ImageTk.PhotoImage(img)

            tk.Label(frame_logo, image=self.logo_img, bg=COLOR_FONDO, bd=0).pack(side="left")
        except Exception:
            tk.Label(
                frame_logo,
                text="🍬 Algorrico",
                font=(FUENTE_BASE, 20, "bold"),
                bg=COLOR_FONDO,
                fg="#8E244D",
            ).pack(side="left")

        frame_usuario = tk.Frame(self, bg=COLOR_FONDO)
        frame_usuario.pack(side="right", padx=15, pady=12)

        # A) Icono de usuario (extremo derecho)
        try:
            user_img = Image.open(self.user_icon_path)
            user_img = user_img.resize((36, 36), Image.Resampling.LANCZOS)
            self.icon_user_img = ImageTk.PhotoImage(user_img)
            tk.Label(frame_usuario, image=self.icon_user_img, bg=COLOR_FONDO).pack(side="right", padx=(10, 0))
        except Exception:
            tk.Label(
                frame_usuario,
                text="👤",
                font=("Segoe UI Emoji", 20),
                bg=COLOR_FONDO,
            ).pack(side="right", padx=(10, 0))

        # B) Bloque vertical: Saludo arriba, Fecha y Hora completa abajo
        frame_info = tk.Frame(frame_usuario, bg=COLOR_FONDO)
        frame_info.pack(side="right", padx=(12, 4))

        self.lbl_saludo = tk.Label(
            frame_info,
            text=f"¡Hola de nuevo, {self.usuario_activo}!",
            font=(FUENTE_BASE, 10, "bold"),
            fg="#000000",
            bg=COLOR_FONDO,
            anchor="e",
        )
        self.lbl_saludo.pack(anchor="e")

        self.lbl_reloj = tk.Label(
            frame_info,
            text="",
            font=(FUENTE_UI, 9),
            fg=COLOR_TEXTO_OSCURO,
            bg=COLOR_FONDO,
            anchor="e",
        )
        self.lbl_reloj.pack(anchor="e", pady=(2, 0))

        # C) Botón de Cerrar Sesión
        if self.comando_logout:
            tk.Button(
                frame_usuario,
                text="Cerrar Sesión",
                bg="#D9534F",
                fg=COLOR_BLANCO,
                font=(FUENTE_BASE, 8, "bold"),
                activebackground="#C9302C",
                activeforeground=COLOR_BLANCO,
                relief="flat",
                cursor="hand2",
                padx=8,
                pady=4,
                command=self.comando_logout,
            ).pack(side="right", padx=(0, 10))

        # D) Controles de tiempo real para Administrador (campana + en línea)
        self.frame_admin_rt = tk.Frame(frame_usuario, bg=COLOR_FONDO)

        self.btn_notificaciones = tk.Button(
            self.frame_admin_rt,
            text="🔔 0",
            bg=COLOR_BLANCO,
            fg=COLOR_TEXTO_OSCURO,
            font=(FUENTE_UI, 9, "bold"),
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=4,
            command=self._clic_notificaciones,
        )
        self.btn_notificaciones.pack(side="right", padx=(0, 8))

        self.btn_en_linea = tk.Button(
            self.frame_admin_rt,
            text="🟢 1 en línea",
            bg="#EAFAF1",
            fg="#1E8449",
            font=(FUENTE_UI, 8, "bold"),
            relief="flat",
            cursor="hand2",
            padx=9,
            pady=4,
            command=self._clic_en_linea,
        )
        self.btn_en_linea.pack(side="right", padx=(0, 8))

        self.actualizar_reloj()

    def configurar_modo_admin(self, es_admin, comando_notificaciones=None, comando_en_linea=None):
        self._cmd_notificaciones = comando_notificaciones
        self._cmd_en_linea = comando_en_linea
        if es_admin:
            self.frame_admin_rt.pack(side="right", padx=(0, 4))
        else:
            self.frame_admin_rt.pack_forget()

    def _clic_notificaciones(self):
        if callable(self._cmd_notificaciones):
            self._cmd_notificaciones()

    def _clic_en_linea(self):
        if callable(self._cmd_en_linea):
            self._cmd_en_linea()

    def actualizar_notificaciones(self, conteo):
        if not hasattr(self, "btn_notificaciones") or not self.btn_notificaciones.winfo_exists():
            return
        total = max(0, int(conteo or 0))
        if total > 0:
            self.btn_notificaciones.config(
                text=f"🔔 {total} nuevo{'s' if total > 1 else ''}",
                bg="#C0392B",
                fg=COLOR_BLANCO,
                activebackground="#A93226",
                activeforeground=COLOR_BLANCO,
            )
        else:
            self.btn_notificaciones.config(
                text="🔔 0",
                bg=COLOR_BLANCO,
                fg=COLOR_TEXTO_OSCURO,
                activebackground="#F4F4F4",
                activeforeground=COLOR_TEXTO_OSCURO,
            )

    def actualizar_en_linea(self, cantidad):
        if not hasattr(self, "btn_en_linea") or not self.btn_en_linea.winfo_exists():
            return
        total = max(1, int(cantidad or 1))
        self.btn_en_linea.config(text=f"🟢 {total} en línea")

    def actualizar_usuario(self, nuevo_usuario):
        self.usuario_activo = nuevo_usuario
        if hasattr(self, "lbl_saludo"):
            self.lbl_saludo.config(text=f"¡Hola de nuevo, {self.usuario_activo}!")

    def actualizar_reloj(self):
        ahora = datetime.now()
        tiempo_formateado = f"📅 {ahora.strftime('%d/%m/%Y')}   ⏰ {ahora.strftime('%H:%M:%S')}"
        if hasattr(self, "lbl_reloj") and self.lbl_reloj.winfo_exists():
            self.lbl_reloj.config(text=tiempo_formateado)
            self._after_reloj = self.after(1000, self.actualizar_reloj)