import tkinter as tk
import threading
from tkinter import ttk, messagebox, simpledialog
from vistas import estilos

MSG_EXITO = "Éxito"
MSG_ERROR = "Error"
MSG_AVISO = "Aviso"
MSG_SOLO_UNO = "Solo puedes seleccionar 1 producto a la vez."


class PanelInventario(tk.Frame):
    def __init__(self, parent, controlador):
        super().__init__(parent, bg=estilos.FONDO)
        self.controlador = controlador
        self.es_admin = (controlador.rol_actual == "Administrador")

        barra = tk.Frame(self, bg="#3A8D96", height=40)
        barra.pack(fill="x", pady=(10, 4))

        frame_filtros = tk.Frame(self, bg="#3A8D96")
        frame_filtros.pack(fill="x", pady=4)

        tk.Label(frame_filtros, text="BUSCAR (Inicio):", bg="#3A8D96", fg="white", font=("Arial", 9, "bold")).pack(side="left", padx=10)
        self.e_buscar = tk.Entry(frame_filtros, width=30)
        self.e_buscar.pack(side="left", padx=5, pady=4)
        self.e_buscar.bind("<KeyRelease>", lambda e: self.notificar_filtros())

        tk.Label(frame_filtros, text="ESTADO:", bg="#3A8D96", fg="white", font=("Arial", 9, "bold")).pack(side="left", padx=(15, 5))
        self.cmb_estado = ttk.Combobox(frame_filtros, values=["Todos", "AGOTADO", "BAJO", "OK"], state="readonly", width=12)
        self.cmb_estado.set("Todos")
        self.cmb_estado.pack(side="left", padx=5)
        self.cmb_estado.bind("<<ComboboxSelected>>", lambda e: self.notificar_filtros())

        if self.es_admin:
            tk.Button(barra, text="+ NUEVO PRODUCTO", bg="#27AE60", fg="white", relief="flat", cursor="hand2", command=self.abrir_formulario_nuevo).pack(side="left", padx=5, pady=4)
            tk.Button(barra, text="EDITAR SELECCIONADO", bg="#2980B9", fg="white", relief="flat", cursor="hand2", command=self.editar_seleccionado).pack(side="left", padx=5, pady=4)
            tk.Button(barra, text="ELIMINAR SELECCIONADO", bg="#C0392B", fg="white", relief="flat", cursor="hand2", command=self.eliminar_seleccionado).pack(side="left", padx=5, pady=4)

        tk.Button(barra, text="REGISTRAR MERMA", bg="#E74C3C", fg="white", relief="flat", cursor="hand2", command=self.abrir_merma).pack(side="right", padx=10, pady=4)
        tk.Button(barra, text="VER MERMAS", bg="#8E44AD", fg="white", relief="flat", cursor="hand2", command=self.ver_historial_mermas).pack(side="right", padx=(0, 6), pady=4)

        columnas = ("SEL", "ID", "PRODUCTO", "PRECIO", "STOCK", "STOCK MÍN.", "ESTADO")
        self.tabla = ttk.Treeview(self, columns=columnas, show="headings")

        self.tabla.heading("SEL", text="[ ]")
        self.tabla.column("SEL", width=40, anchor="center")

        anchos = {"ID": 55, "PRODUCTO": 320, "PRECIO": 90, "STOCK": 80, "STOCK MÍN.": 90, "ESTADO": 95}
        for c in columnas[1:]:
            self.tabla.heading(c, text=c)
            self.tabla.column(c, anchor="w" if c == "PRODUCTO" else "center", width=anchos[c])

        self.tabla.tag_configure("agotado", background="#FADBD8", foreground="#922B21")
        self.tabla.tag_configure("bajo", background="#FCF3CF", foreground="#9A7D0A")
        self.tabla.tag_configure("ok", background="#FFFFFF", foreground="#222222")

        self.tabla.pack(fill="both", expand=True, padx=20, pady=10)
        self.tabla.bind("<ButtonRelease-1>", self.toggle_sel)
        self.notificar_filtros()

    def toggle_sel(self, event):
        item = self.tabla.identify_row(event.y)
        if item:
            vals = list(self.tabla.item(item, "values"))
            vals[0] = "☑" if vals[0] == "☐" else "☐"
            self.tabla.item(item, values=vals)

    def obtener_seleccionados(self):
        return [self.tabla.item(i)["values"] for i in self.tabla.get_children() if self.tabla.item(i)["values"][0] == "☑"]

    def _validar_unico_seleccionado(self, mensaje_vacio):
        sel = self.obtener_seleccionados()
        if not sel:
            messagebox.showwarning(MSG_AVISO, mensaje_vacio)
            return None
        if len(sel) > 1:
            messagebox.showwarning(MSG_AVISO, MSG_SOLO_UNO)
            return None
        return sel[0]

    def notificar_filtros(self):
        datos = self.controlador.obtener_inventario_filtrado(self.e_buscar.get().lower(), "Todas", "Todas")
        filtro_estado = self.cmb_estado.get()

        for f in self.tabla.get_children():
            self.tabla.delete(f)

        for p in datos:
            stock = int(p["stock"])
            minimo = int(p.get("stock_minimo") or 5)
            if stock == 0:
                estado, tag = "AGOTADO", "agotado"
            elif stock <= minimo:
                estado, tag = "BAJO", "bajo"
            else:
                estado, tag = "OK", "ok"

            if filtro_estado != "Todos" and estado != filtro_estado:
                continue

            self.tabla.insert(
                "",
                "end",
                values=("☐", p["id_producto"], p["nombre"], f"${p['precio']:.2f}", stock, minimo, estado),
                tags=(tag,),
            )

    def abrir_merma(self):
     item = self._validar_unico_seleccionado("Marca la casilla de 1 producto.")
     if not item:
         return

     id_prod, nombre = item[1], item[2]
     cant = simpledialog.askinteger("Merma", f"¿Unidades de '{nombre}' perdidas/dañadas?", minvalue=1)
     if not cant or cant <= 0:
         return
     motivo = simpledialog.askstring(
         "Motivo de merma",
         f"Motivo de la merma para '{nombre}':",
         initialvalue="Producto dañado / caducado",
     )
     if motivo is None:
         return
     ok, msg = self.controlador.registrar_merma(id_prod, cant, motivo.strip() or "Merma manual")
     if ok:
         messagebox.showinfo(MSG_EXITO, msg)
         self.notificar_filtros()
     else:
         messagebox.showerror(MSG_ERROR, msg)

    def ver_historial_mermas(self):
        modal = tk.Toplevel(self)
        modal.title("Historial de Mermas Registradas")
        modal.geometry("760x440")
        modal.configure(bg=estilos.FONDO)
        modal.transient(self.winfo_toplevel())

        tk.Label(
            modal,
            text="HISTORIAL DE MERMAS Y AJUSTES NEGATIVOS",
            bg="#8E44AD",
            fg="white",
            font=("Arial", 11, "bold"),
            pady=8,
        ).pack(fill="x")

        cols = ("ID", "FECHA", "PRODUCTO", "MERMA", "STOCK RESULT.", "MOTIVO")
        tabla = ttk.Treeview(modal, columns=cols, show="headings")
        anchos = {"ID": 55, "FECHA": 140, "PRODUCTO": 220, "MERMA": 70, "STOCK RESULT.": 95, "MOTIVO": 160}
        for c in cols:
            tabla.heading(c, text=c)
            tabla.column(c, width=anchos[c], anchor="w" if c in ("PRODUCTO", "MOTIVO") else "center")
        tabla.pack(fill="both", expand=True, padx=12, pady=10)
        tabla.insert("", "end", values=("", "", "Cargando historial de mermas...", "", "", ""))

        def worker():
            filas = self.controlador.obtener_historial_mermas()
            if modal.winfo_exists():
                modal.after(0, lambda: pintar(filas))

        def pintar(filas):
            if not modal.winfo_exists():
                return
            for i in tabla.get_children():
                tabla.delete(i)
            if not filas:
                tabla.insert("", "end", values=("", "", "No hay mermas registradas.", "", "", ""))
                return
            for f in filas:
                fh = f.get("fecha")
                fh_txt = fh.strftime("%d/%m/%Y %H:%M") if hasattr(fh, "strftime") else str(fh or "")
                tabla.insert(
                    "",
                    "end",
                    values=(f["id"], fh_txt, f["producto"], f"-{f['unidades']}", f["stock_despues"], f["motivo"]),
                )

        threading.Thread(target=worker, daemon=True).start()

    def _producto_por_id(self, id_prod):
        return next((p for p in self.controlador.modelo.inventario if int(p["id_producto"]) == int(id_prod)), None)

    def editar_seleccionado(self):
        item = self._validar_unico_seleccionado("Marca la casilla del producto que deseas editar.")
        if not item:
            return
        prod = self._producto_por_id(item[1])
        if prod:
            self.abrir_formulario(prod)

    def eliminar_seleccionado(self):
        item = self._validar_unico_seleccionado("Marca la casilla del producto a dar de baja.")
        if not item:
            return

        id_prod, nombre = item[1], item[2]
        if not messagebox.askyesno("Confirmar", f"¿Dar de baja '{nombre}'?\nEl producto quedará inactivo."):
            return
        ok, msg = self.controlador.eliminar_producto(id_prod)
        if ok:
            messagebox.showinfo(MSG_EXITO, msg)
            self.notificar_filtros()
        else:
            messagebox.showerror(MSG_ERROR, msg)

    def abrir_formulario_nuevo(self):
        self.abrir_formulario(None)

    def _agregar_campo_texto(self, modal, entradas, label, key, val=""):
        tk.Label(modal, text=label, anchor="w").pack(fill="x", padx=15, pady=(6, 0))
        e = tk.Entry(modal)
        e.insert(0, str(val))
        e.pack(fill="x", padx=15)
        entradas[key] = ("entry", e)

    def _agregar_combo(self, modal, entradas, label, key, opciones, id_sel=None):
        tk.Label(modal, text=label, anchor="w").pack(fill="x", padx=15, pady=(6, 0))
        cmb = ttk.Combobox(modal, values=[o["nombre"] for o in opciones], state="readonly")
        if id_sel:
            for i, o in enumerate(opciones):
                if o["id"] == id_sel:
                    cmb.current(i)
                    break
        elif opciones:
            cmb.current(0)
        cmb.pack(fill="x", padx=15)
        entradas[key] = ("combo", cmb, opciones)

    def abrir_formulario(self, producto):
        es_nuevo = producto is None
        modal = tk.Toplevel(self)
        modal.title("Nuevo Producto" if es_nuevo else "Editar Producto")
        modal.geometry("420x640")
        modal.grab_set()

        p = producto or {}

        marcas = self.controlador.obtener_marcas()
        categorias = self.controlador.obtener_categorias()
        unidades = self.controlador.obtener_unidades()
        proveedores = self.controlador.obtener_proveedores()
        entradas = {}

        self._agregar_campo_texto(modal, entradas, "Código de barras:", "codigo_barras", p.get("codigo_barras", ""))
        self._agregar_campo_texto(modal, entradas, "Nombre del dulce:", "nombre_dulce", p.get("nombre", ""))
        self._agregar_campo_texto(modal, entradas, "Precio venta (IVA incluido):", "precio_venta", p.get("precio", ""))
        self._agregar_campo_texto(modal, entradas, "Stock actual:", "stock_actual", p.get("stock", 0))
        self._agregar_campo_texto(modal, entradas, "Stock mínimo:", "stock_minimo", p.get("stock_minimo", 5))

        self._agregar_combo(modal, entradas, "Marca:", "id_marca", marcas, p.get("id_marca"))
        self._agregar_combo(modal, entradas, "Categoría:", "id_categoria", categorias, p.get("id_categoria"))
        self._agregar_combo(modal, entradas, "Unidad:", "id_unidad", unidades, p.get("id_unidad"))
        self._agregar_combo(modal, entradas, "Proveedor:", "id_proveedor", proveedores, p.get("id_proveedor"))

        tk.Button(
            modal, text="GUARDAR", bg="#27AE60", fg="white", font=("Arial", 11, "bold"),
            command=lambda: self._procesar_guardado(modal, es_nuevo, producto, entradas),
        ).pack(pady=18, fill="x", padx=15)

    def _parsear_entry(self, key, val):
        raw = val.strip()
        if key == "precio_venta":
            return float(raw) if raw else 0.0
        if key in ("stock_minimo", "stock_actual"):
            return int(raw) if raw else 0
        return raw

    def _parsear_combo(self, info):
        idx = info[1].current()
        return info[2][idx]["id"] if idx >= 0 else None

    def _extraer_datos_formulario(self, entradas):
        datos = {}
        for key, info in entradas.items():
            if info[0] == "entry":
                datos[key] = self._parsear_entry(key, info[1].get())
            else:
                datos[key] = self._parsear_combo(info)
        return datos

    def _procesar_guardado(self, modal, es_nuevo, producto, entradas):
        try:
            datos = self._extraer_datos_formulario(entradas)
            if es_nuevo:
                ok, msg = self.controlador.crear_producto(datos)
            else:
                ok, msg = self.controlador.actualizar_producto(producto["id_producto"], datos)

            if ok:
                messagebox.showinfo(MSG_EXITO, msg)
                modal.destroy()
                self.notificar_filtros()
            else:
                messagebox.showerror(MSG_ERROR, msg)
        except ValueError:
            messagebox.showerror("Datos inválidos", "Revisa que el precio, el stock actual y el stock mínimo sean números válidos.")