import contextlib
import time
from modelos.conexion import conectar_bd
from seguridad import verificar_password

SEGUNDOS_CACHE_INVENTARIO = 30
ERR_DUPLICATE_ENTRY = "Duplicate entry"
ERR_CONEXION_BD = "No se pudo conectar a la base de datos."
ERR_CODIGO_OBLIGATORIO = "El código de barras es obligatorio."
PLATAFORMA_ESCRITORIO = "Escritorio"
ROL_CAJERO = "Cajero"


def _a_int(dic, clave):
    valor = dic.get(clave) if dic else None
    return int(valor) if valor is not None else 0


def _a_float(dic, clave):
    valor = dic.get(clave) if dic else None
    return float(valor) if valor is not None else 0.0


class ModeloDulceria:
    def __init__(self):
        self.conexion_bd = conectar_bd
        self.ticket_actual = []
        self._cache_inventario = None
        self._cache_inventario_hora = 0.0
        self._cache_roles = {}

    def _cerrar_seguro(self, conexion, cursor=None):
        if cursor:
            with contextlib.suppress(Exception):
                cursor.close()
        if conexion:
            with contextlib.suppress(Exception):
                if getattr(conexion, "in_transaction", False):
                    conexion.rollback()
            with contextlib.suppress(Exception):
                conexion.close()

    def _ejecutar_consulta(
        self, query, parametros=None, fetch=False, fetchall=False, invalidar_cache=True
    ):
        conexion = conectar_bd()
        if not conexion:
            return None
        cursor = None
        try:
            cursor = conexion.cursor(dictionary=True, buffered=True)
            cursor.execute(query, parametros or ())
            if fetch:
                return cursor.fetchone()
            if fetchall:
                return cursor.fetchall()
            conexion.commit()
            if invalidar_cache:
                self.invalidar_inventario()
            return cursor.lastrowid or True
        except Exception:
            with contextlib.suppress(Exception):
                conexion.rollback()
            raise
        finally:
            self._cerrar_seguro(conexion, cursor)

    def validar_usuario(self, username, password):
        query = """
            SELECT u.id_usuario, u.id_rol, u.password_hash, u.username,
                   COALESCE(r.nombre_rol, 'Cajero') AS nombre_rol
            FROM usuarios u
            LEFT JOIN roles r ON u.id_rol = r.id_rol
            WHERE u.username = %s AND u.estado = 'activo'
        """
        resultado = self._ejecutar_consulta(query, (username.strip(),), fetch=True)
        if resultado and verificar_password(password, resultado["password_hash"]):
            self._cache_roles[resultado["id_rol"]] = resultado["nombre_rol"]
            return resultado
        return None

    def obtener_rol(self, id_rol):
        if id_rol in self._cache_roles:
            return self._cache_roles[id_rol]
        resultado = self._ejecutar_consulta(
            "SELECT nombre_rol FROM roles WHERE id_rol = %s", (id_rol,), fetch=True
        )
        rol = resultado["nombre_rol"] if resultado else ROL_CAJERO
        self._cache_roles[id_rol] = rol
        return rol

    def invalidar_inventario(self):
        self._cache_inventario = None

    @property
    def inventario(self):
        vencido = (time.monotonic() - self._cache_inventario_hora) > SEGUNDOS_CACHE_INVENTARIO
        if self._cache_inventario is None or vencido:
            self._cache_inventario = self._consultar_inventario()
            self._cache_inventario_hora = time.monotonic()
        return self._cache_inventario

    def _consultar_inventario(self):
        query = """
            SELECT p.id_producto, p.codigo_barras, p.nombre_dulce AS nombre,
                   m.nombre_marca AS marca, c.nombre_categoria AS categoria,
                   p.precio_venta AS precio, p.stock_minimo,
                   p.id_marca, p.id_categoria, p.id_unidad, p.id_proveedor,
                   COALESCE(mi.stock_resultante, 0) AS stock_actual
            FROM productos p
            LEFT JOIN marcas m ON p.id_marca = m.id_marca
            LEFT JOIN categorias c ON p.id_categoria = c.id_categoria
            LEFT JOIN (
                SELECT m1.id_producto, m1.stock_resultante
                FROM movimientos_inventario m1
                INNER JOIN (
                    SELECT id_producto, MAX(id_movimiento_inventario) AS max_id
                    FROM movimientos_inventario
                    GROUP BY id_producto
                ) m2 ON m1.id_movimiento_inventario = m2.max_id
            ) mi ON p.id_producto = mi.id_producto
            WHERE p.estado = 'activo'
            ORDER BY p.nombre_dulce
        """
        filas = self._ejecutar_consulta(query, fetchall=True) or []
        for f in filas:
            f["precio"] = float(f["precio"])
            f["stock"] = int(f["stock_actual"])
        return filas

    # ---------------- Notificaciones de Corte y Presencia en Línea ----------------
    def registrar_notificacion_corte(
        self,
        id_corte_caja,
        numero_caja,
        nombre_cajero,
        monto_inicial,
        monto_esperado,
        monto_real,
        plataforma=PLATAFORMA_ESCRITORIO,
        observaciones=None,
    ):
        inicial = round(float(monto_inicial or 0.0), 2)
        esperado = round(float(monto_esperado or 0.0), 2)
        real = round(float(monto_real or 0.0), 2)
        diferencia = round(real - esperado, 2)

        if abs(diferencia) < 0.005:
            diferencia = 0.0
            estado = "CORRECTO"
        elif diferencia < 0:
            estado = "FALTANTE"
        else:
            estado = "SOBRANTE"

        query = """
            INSERT INTO notificaciones_corte
                (id_corte_caja, numero_caja, nombre_cajero, plataforma,
                 monto_inicial, monto_esperado, monto_real, diferencia,
                 estado, observaciones, leida)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0)
        """
        return self._ejecutar_consulta(
            query,
            (
                id_corte_caja,
                str(numero_caja or "N/D"),
                str(nombre_cajero or ROL_CAJERO),
                plataforma,
                inicial,
                esperado,
                real,
                diferencia,
                estado,
                observaciones,
            ),
            invalidar_cache=False,
        )

    def contar_notificaciones_pendientes(self):
        try:
            fila = self._ejecutar_consulta(
                "SELECT COUNT(*) AS total FROM notificaciones_corte WHERE leida = 0",
                fetch=True,
            )
            return _a_int(fila, "total")
        except Exception:
            return 0

    def obtener_notificaciones_pendientes(self, limite=30):
        try:
            filas = (
                self._ejecutar_consulta(
                    """
                    SELECT id_notificacion, id_corte_caja, numero_caja, nombre_cajero,
                           plataforma, monto_inicial, monto_esperado, monto_real,
                           diferencia, estado, observaciones, fecha_cierre
                    FROM notificaciones_corte
                    WHERE leida = 0
                    ORDER BY fecha_cierre DESC, id_notificacion DESC
                    LIMIT %s
                    """,
                    (int(limite),),
                    fetchall=True,
                )
                or []
            )
            for f in filas:
                for campo in ("monto_inicial", "monto_esperado", "monto_real", "diferencia"):
                    f[campo] = round(_a_float(f, campo), 2)
            return filas
        except Exception:
            return []

    def marcar_notificacion_leida(self, id_notificacion):
        try:
            self._ejecutar_consulta(
                "UPDATE notificaciones_corte SET leida = 1 WHERE id_notificacion = %s",
                (int(id_notificacion),),
                invalidar_cache=False,
            )
            return True
        except Exception:
            return False

    def registrar_actividad_usuario(self, id_usuario, plataforma=PLATAFORMA_ESCRITORIO):
        if not id_usuario:
            return
        with contextlib.suppress(Exception):
            self._ejecutar_consulta(
                """
                UPDATE usuarios
                SET ultima_actividad = NOW(), plataforma_actual = %s
                WHERE id_usuario = %s
                """,
                (plataforma, int(id_usuario)),
                invalidar_cache=False,
            )

    def obtener_usuarios_en_linea(self, ventana_segundos=90):
        try:
            return (
                self._ejecutar_consulta(
                    """
                    SELECT u.id_usuario, u.username,
                           COALESCE(r.nombre_rol, 'Cajero') AS rol,
                           COALESCE(u.plataforma_actual, 'Escritorio') AS plataforma,
                           u.ultima_actividad
                    FROM usuarios u
                    LEFT JOIN roles r ON u.id_rol = r.id_rol
                    WHERE u.estado = 'activo'
                      AND u.ultima_actividad >= (NOW() - INTERVAL %s SECOND)
                    ORDER BY u.ultima_actividad DESC
                    """,
                    (int(ventana_segundos),),
                    fetchall=True,
                )
                or []
            )
        except Exception:
            return []

    # ---------------- CRUD de Productos (Con Stock Actual) ----------------
    def crear_producto(self, datos):
        codigo = str(datos.get("codigo_barras") or "").strip()
        if not codigo:
            return False, ERR_CODIGO_OBLIGATORIO

        con = conectar_bd()
        if not con:
            return False, ERR_CONEXION_BD
        cur = None
        try:
            cur = con.cursor()
            cur.execute("""
                INSERT INTO productos
                (codigo_barras, nombre_dulce, precio_venta, stock_minimo, estado,
                 id_marca, id_categoria, id_unidad, id_proveedor)
                VALUES (%s, %s, %s, %s, 'activo', %s, %s, %s, %s)
            """, (
                codigo,
                datos["nombre_dulce"],
                datos["precio_venta"],
                datos.get("stock_minimo", 5),
                datos.get("id_marca"),
                datos.get("id_categoria"),
                datos.get("id_unidad"),
                datos.get("id_proveedor"),
            ))
            id_nuevo = cur.lastrowid
            stock_inicial = int(datos.get("stock_actual", 0))
            if stock_inicial > 0:
                cur.execute("""
                    INSERT INTO movimientos_inventario (tipo, cantidad, stock_resultante, id_producto)
                    VALUES ('entrada', %s, %s, %s)
                """, (stock_inicial, stock_inicial, id_nuevo))

            con.commit()
            self.invalidar_inventario()
            return True, f"Producto creado exitosamente con stock inicial de {stock_inicial} unidades."
        except Exception as e:
            con.rollback()
            if ERR_DUPLICATE_ENTRY in str(e):
                return False, f"Ya existe un producto con el código de barras '{codigo}'."
            return False, f"Error al crear el producto: {e}"
        finally:
            self._cerrar_seguro(con, cur)

    def actualizar_producto(self, id_producto, datos):
        codigo = str(datos.get("codigo_barras") or "").strip()
        if not codigo:
            return False, ERR_CODIGO_OBLIGATORIO

        con = conectar_bd()
        if not con:
            return False, ERR_CONEXION_BD
        cur = None
        try:
            cur = con.cursor(dictionary=True)
            cur.execute("""
                UPDATE productos
                SET codigo_barras=%s, nombre_dulce=%s, precio_venta=%s, stock_minimo=%s,
                    id_marca=%s, id_categoria=%s, id_unidad=%s, id_proveedor=%s
                WHERE id_producto=%s
            """, (
                codigo,
                datos["nombre_dulce"],
                datos["precio_venta"],
                datos.get("stock_minimo", 5),
                datos.get("id_marca"),
                datos.get("id_categoria"),
                datos.get("id_unidad"),
                datos.get("id_proveedor"),
                id_producto,
            ))

            if "stock_actual" in datos:
                self._ajustar_stock_cursor(cur, id_producto, int(datos["stock_actual"]))

            con.commit()
            self.invalidar_inventario()
            return True, "Producto y existencias actualizados exitosamente."
        except Exception as e:
            con.rollback()
            if ERR_DUPLICATE_ENTRY in str(e):
                return False, f"Ya existe otro producto con el código de barras '{codigo}'."
            return False, f"Error al actualizar el producto: {e}"
        finally:
            self._cerrar_seguro(con, cur)

    @staticmethod
    def _ajustar_stock_cursor(cur, id_producto, nuevo_stock):
        cur.execute("""
            SELECT stock_resultante
            FROM movimientos_inventario
            WHERE id_producto = %s
            ORDER BY id_movimiento_inventario DESC
            LIMIT 1
        """, (id_producto,))
        fila = cur.fetchone()
        stock_previo = _a_int(fila, "stock_resultante")
        diferencia = nuevo_stock - stock_previo
        if diferencia != 0:
            cur.execute("""
                INSERT INTO movimientos_inventario (tipo, cantidad, stock_resultante, id_producto)
                VALUES ('ajuste', %s, %s, %s)
            """, (diferencia, nuevo_stock, id_producto))

    # ---------------- Catálogos ----------------
    def obtener_marcas(self):
        query = "SELECT id_marca AS id, nombre_marca AS nombre FROM marcas ORDER BY nombre_marca"
        return self._ejecutar_consulta(query, fetchall=True) or []

    def obtener_categorias(self):
        query = "SELECT id_categoria AS id, nombre_categoria AS nombre FROM categorias ORDER BY nombre_categoria"
        return self._ejecutar_consulta(query, fetchall=True) or []

    def obtener_unidades(self):
        query = "SELECT id_unidad AS id, nombre_unidad AS nombre FROM unidades ORDER BY nombre_unidad"
        return self._ejecutar_consulta(query, fetchall=True) or []

    def eliminar_producto(self, id_producto):
        con = conectar_bd()
        cur = None
        try:
            cur = con.cursor(dictionary=True)
            cur.execute("""
                SELECT stock_resultante
                FROM movimientos_inventario
                WHERE id_producto=%s
                ORDER BY id_movimiento_inventario DESC
                LIMIT 1
            """, (id_producto,))
            res = cur.fetchone()
            stock_actual = _a_int(res, "stock_resultante")

            if stock_actual > 0:
                cur.execute("""
                    INSERT INTO movimientos_inventario (tipo, cantidad, stock_resultante, id_producto)
                    VALUES ('ajuste', %s, 0, %s)
                """, (-stock_actual, id_producto))

            cur.execute("UPDATE productos SET estado='inactivo' WHERE id_producto=%s", (id_producto,))
            con.commit()
            self.invalidar_inventario()
            return True, "Producto eliminado y stock ajustado a 0 correctamente."
        except Exception as e:
            con.rollback()
            return False, f"Error al eliminar producto: {e}"
        finally:
            self._cerrar_seguro(con, cur)

    def registrar_merma(self, id_producto, cantidad, motivo="Merma manual"):
        con = conectar_bd()
        cur = None
        try:
            cur = con.cursor(dictionary=True)
            cur.execute("""
                SELECT stock_resultante
                FROM movimientos_inventario
                WHERE id_producto=%s
                ORDER BY id_movimiento_inventario DESC
                LIMIT 1
            """, (id_producto,))
            res = cur.fetchone()
            stock_actual = _a_int(res, "stock_resultante")
            if cantidad > stock_actual:
                return False, "No puedes mermar más de lo que tienes en stock."

            nuevo_stock = stock_actual - cantidad
            texto_motivo = (motivo or "Merma manual").strip()
            try:
                cur.execute("""
                    INSERT INTO movimientos_inventario (tipo, cantidad, stock_resultante, observaciones, id_producto)
                    VALUES ('ajuste', %s, %s, %s, %s)
                """, (-cantidad, nuevo_stock, texto_motivo, id_producto))
            except Exception:
                cur.execute("""
                    INSERT INTO movimientos_inventario (tipo, cantidad, stock_resultante, id_producto)
                    VALUES ('ajuste', %s, %s, %s)
                """, (-cantidad, nuevo_stock, id_producto))

            con.commit()
            self.invalidar_inventario()
            return True, f"Merma registrada correctamente ({motivo})."
        except Exception as e:
            con.rollback()
            return False, str(e)
        finally:
            self._cerrar_seguro(con, cur)

    def obtener_historial_mermas(self, limite=100):
        base_select = """
            SELECT mi.id_movimiento_inventario AS id,
                   mi.fecha_hora_movimiento AS fecha,
                   p.nombre_dulce AS producto,
                   ABS(mi.cantidad) AS unidades,
                   mi.stock_resultante AS stock_despues,
                   {col_motivo} AS motivo
            FROM movimientos_inventario mi
            JOIN productos p ON mi.id_producto = p.id_producto
            WHERE mi.tipo = 'ajuste' AND mi.cantidad < 0
            ORDER BY mi.id_movimiento_inventario DESC
            LIMIT %s
        """
        try:
            query = base_select.format(col_motivo="COALESCE(mi.observaciones, 'Merma / Ajuste negativo')")
            return self._ejecutar_consulta(query, (int(limite),), fetchall=True) or []
        except Exception:
            query = base_select.format(col_motivo="'Merma / Ajuste negativo'")
            return self._ejecutar_consulta(query, (int(limite),), fetchall=True) or []

    # ---------------- Carrito y Cálculo con IVA Incluido ----------------
    def agregar_al_ticket(self, nombre_producto, cantidad):
        prod = next((p for p in self.inventario if p["nombre"] == nombre_producto), None)
        if not prod:
            return "no_encontrado"
        item = next((i for i in self.ticket_actual if i["producto"] == nombre_producto), None)
        cant_actual = item["cantidad"] if item else 0
        if (cant_actual + cantidad) > prod["stock"]:
            return "stock_insuficiente"
        if item:
            item["cantidad"] += cantidad
            item["subtotal"] = round(item["cantidad"] * prod["precio"], 2)
        else:
            self.ticket_actual.append({
                "id_producto": prod["id_producto"],
                "producto": nombre_producto,
                "cantidad": cantidad,
                "precio_unitario": prod["precio"],
                "subtotal": round(prod["precio"] * cantidad, 2),
            })
        return True

    def calcular_total(self):
        return round(sum(float(i["subtotal"]) for i in self.ticket_actual), 2)

    def calcular_desglose(self):
        total = round(sum(float(i["subtotal"]) for i in self.ticket_actual), 2)
        subtotal = round(total / 1.16, 2)
        iva = round(total - subtotal, 2)
        return subtotal, iva, total

    def actualizar_cantidad_ticket(self, nombre_producto, delta):
        item = next((i for i in self.ticket_actual if i["producto"] == nombre_producto), None)
        if not item:
            return False, "El artículo no está en el carrito."

        nueva_cantidad = int(item["cantidad"]) + int(delta)
        if nueva_cantidad <= 0:
            self.ticket_actual.remove(item)
            return True, "eliminado"

        if delta > 0:
            prod = next((p for p in self.inventario if p["nombre"] == nombre_producto), None)
            if not prod or nueva_cantidad > prod["stock"]:
                disponible = prod["stock"] if prod else 0
                return False, f"Stock máximo alcanzado ({disponible} disponibles)."

        item["cantidad"] = nueva_cantidad
        item["subtotal"] = round(nueva_cantidad * float(item["precio_unitario"]), 2)
        return True, "ok"

    def quitar_del_ticket(self, nombre_producto):
        for i, item in enumerate(self.ticket_actual):
            if item["producto"] == nombre_producto:
                self.ticket_actual.pop(i)
                return True
        return False

    # ---------------- Reportes por Año / Mes / Día ----------------
    def _clausula_fecha(self, columna, anio=None, mes=None, dia=None):
        condiciones, params = [], []
        if anio:
            condiciones.append(f"YEAR({columna}) = %s")
            params.append(int(anio))
        if mes:
            condiciones.append(f"MONTH({columna}) = %s")
            params.append(int(mes))
        if dia:
            condiciones.append(f"DAY({columna}) = %s")
            params.append(int(dia))
        where_extra = (" AND " + " AND ".join(condiciones)) if condiciones else ""
        return where_extra, params

    def obtener_anios_disponibles(self):
        filas = self._ejecutar_consulta("""
            SELECT DISTINCT YEAR(fecha_hora) AS anio FROM ventas
            UNION
            SELECT DISTINCT YEAR(fecha_hora_apartado) AS anio FROM apartados
            ORDER BY anio DESC
        """, fetchall=True) or []
        return [str(f["anio"]) for f in filas if f.get("anio")]

    def _consultar_datos_reporte(self, anio, mes, dia):
        where_v, params_v = self._clausula_fecha("v.fecha_hora", anio, mes, dia)
        where_a, params_a = self._clausula_fecha("a.fecha_hora_apartado", anio, mes, dia)
        where_pa, params_pa = self._clausula_fecha("pa.fecha_hora", anio, mes, dia)
        where_f, params_f = self._clausula_fecha("f.fecha_hora_emision", anio, mes, dia)
        where_m, params_m = self._clausula_fecha("mi.fecha_hora_movimiento", anio, mes, dia)

        con = conectar_bd()
        cur = None
        try:
            cur = con.cursor(dictionary=True, buffered=True)

            cur.execute(f"""
                SELECT p.nombre_dulce,
                       SUM(dv.cantidad) AS unidades_vendidas,
                       SUM(dv.subtotal) AS ingresos_totales,
                       COALESCE((
                           SELECT dpp.costo_unitario
                           FROM detalles_pedidos_proveedores dpp
                           WHERE dpp.id_producto = p.id_producto
                           ORDER BY dpp.id_detalle_pedido_proveedor DESC
                           LIMIT 1
                       ), 0) AS costo_unitario
                FROM ventas v
                JOIN detalles_ventas dv ON v.id_venta = dv.id_venta
                JOIN productos p ON dv.id_producto = p.id_producto
                WHERE 1=1 {where_v}
                GROUP BY p.id_producto, p.nombre_dulce
                ORDER BY ingresos_totales DESC
            """, tuple(params_v))
            lista = cur.fetchall()

            cur.execute(f"""
                SELECT COUNT(*) AS num_ventas,
                       COALESCE(SUM(v.subtotal + v.impuesto), 0) AS total_con_iva
                FROM ventas v
                WHERE 1=1 {where_v}
            """, tuple(params_v))
            res_ventas = cur.fetchone()

            cur.execute(f"""
                SELECT COUNT(*) AS total_apartados,
                       SUM(CASE WHEN a.estado = 'pendiente' THEN 1 ELSE 0 END) AS pendientes,
                       SUM(CASE WHEN a.estado = 'liquidado' THEN 1 ELSE 0 END) AS liquidados,
                       SUM(CASE WHEN a.estado = 'cancelado' THEN 1 ELSE 0 END) AS cancelados
                FROM apartados a
                WHERE 1=1 {where_a}
            """, tuple(params_a))
            res_apartados = cur.fetchone()

            cur.execute(f"""
                SELECT COALESCE(SUM(pa.monto), 0) AS cobrado_apartados
                FROM pagos_apartados pa
                WHERE 1=1 {where_pa}
            """, tuple(params_pa))
            res_pagos_ap = cur.fetchone()

            cur.execute(f"""
                SELECT COUNT(*) AS num_facturas
                FROM facturas f
                WHERE 1=1 {where_f}
            """, tuple(params_f))
            res_facturas = cur.fetchone()

            cur.execute(f"""
                SELECT COALESCE(SUM(ABS(mi.cantidad)), 0) AS mermas
                FROM movimientos_inventario mi
                WHERE mi.tipo = 'ajuste' AND mi.cantidad < 0 {where_m}
            """, tuple(params_m))
            res_mermas = cur.fetchone()

            return {
                "lista": lista or [],
                "ventas": res_ventas or {},
                "apartados": res_apartados or {},
                "pagos_ap": res_pagos_ap or {},
                "facturas": res_facturas or {},
                "mermas": res_mermas or {},
            }
        finally:
            self._cerrar_seguro(con, cur)

    @staticmethod
    def _procesar_detalle_reporte(lista):
        ingreso_total = 0.0
        costo_total = 0.0
        dulces_vendidos = 0
        for prod in lista:
            uds = _a_int(prod, "unidades_vendidas")
            ing = _a_float(prod, "ingresos_totales")
            c_unit = _a_float(prod, "costo_unitario")
            costo_prod = round(uds * c_unit, 2)
            ganancia = round(ing - costo_prod, 2)

            prod["unidades_vendidas"] = uds
            prod["ingresos_totales"] = round(ing, 2)
            prod["costo_unitario"] = round(c_unit, 2)
            prod["ganancia_neta"] = ganancia
            prod["ganancia_bruta"] = ganancia
            prod["producto"] = prod["nombre_dulce"]

            dulces_vendidos += uds
            ingreso_total += ing
            costo_total += costo_prod
        return ingreso_total, costo_total, dulces_vendidos

    def obtener_reporte_ganancias(self, anio=None, mes=None, dia=None):
        datos = self._consultar_datos_reporte(anio, mes, dia)
        lista = datos["lista"]
        ingreso_total, costo_total, dulces_vendidos = self._procesar_detalle_reporte(lista)

        res_ventas = datos["ventas"]
        res_apartados = datos["apartados"]
        res_pagos_ap = datos["pagos_ap"]
        res_facturas = datos["facturas"]
        res_mermas = datos["mermas"]

        return {
            "ingreso_total": round(ingreso_total, 2),
            "costo_total": round(costo_total, 2),
            "utilidad_bruta": round(ingreso_total - costo_total, 2),
            "num_ventas": _a_int(res_ventas, "num_ventas"),
            "total_cobrado_ventas": round(_a_float(res_ventas, "total_con_iva"), 2),
            "dulces_vendidos": dulces_vendidos,
            "num_apartados": _a_int(res_apartados, "total_apartados"),
            "apartados_pendientes": _a_int(res_apartados, "pendientes"),
            "apartados_liquidados": _a_int(res_apartados, "liquidados"),
            "apartados_cancelados": _a_int(res_apartados, "cancelados"),
            "ingresos_apartados": round(_a_float(res_pagos_ap, "cobrado_apartados"), 2),
            "num_facturas": _a_int(res_facturas, "num_facturas"),
            "mermas_unidades": _a_int(res_mermas, "mermas"),
            "detalle": lista,
        }

    def obtener_datos_grafica(self, anio=None, mes=None, dia=None, caja_filtro=None):
        where_v, params = self._clausula_fecha("v.fecha_hora", anio, mes, dia)
        query = f"""
            SELECT ca.numero_caja, SUM(dv.subtotal) AS ingresos_totales
            FROM ventas v
            JOIN detalles_ventas dv ON v.id_venta = dv.id_venta
            JOIN cortes_caja c ON v.id_corte_caja = c.id_corte_caja
            JOIN cajas ca ON c.id_caja = ca.id_caja
            WHERE 1=1 {where_v}
        """
        if caja_filtro and caja_filtro != "Todas":
            query += " AND ca.numero_caja = %s"
            params.append(caja_filtro)
        query += " GROUP BY ca.numero_caja ORDER BY ca.numero_caja ASC"
        return self._ejecutar_consulta(query, tuple(params), fetchall=True) or []

    # ---------------- Proveedores y Pedidos ----------------
    def obtener_proveedores(self):
        return self._ejecutar_consulta(
            "SELECT id_proveedor AS id, empresa AS nombre, telefono, correo FROM proveedores ORDER BY empresa",
            fetchall=True,
        ) or []

    def obtener_productos_proveedor(self, id_proveedor):
        return self._ejecutar_consulta("""
            SELECT p.id_producto AS id, p.nombre_dulce AS nombre, p.precio_venta,
                   COALESCE((SELECT costo_unitario FROM detalles_pedidos_proveedores dpp
                             WHERE dpp.id_producto = p.id_producto
                             ORDER BY id_detalle_pedido_proveedor DESC LIMIT 1),
                            p.precio_venta * 0.6) AS costo
            FROM productos p WHERE p.id_proveedor = %s AND p.estado = 'activo'
        """, (id_proveedor,), fetchall=True) or []

    def obtener_pedidos_activos(self):
        return self._ejecutar_consulta("""
            SELECT pp.id_pedido_proveedor AS id_pedido,
                   prov.empresa AS proveedor,
                   GROUP_CONCAT(CONCAT(p.nombre_dulce, ' (x', dpp.cantidad, ')') SEPARATOR ', ') AS productos,
                   SUM(dpp.cantidad) AS total_piezas,
                   pp.estado,
                   (pp.subtotal + pp.impuesto) AS total
            FROM pedidos_proveedores pp
            JOIN proveedores prov ON pp.id_proveedor = prov.id_proveedor
            JOIN detalles_pedidos_proveedores dpp ON pp.id_pedido_proveedor = dpp.id_pedido_proveedor
            JOIN productos p ON dpp.id_producto = p.id_producto
            WHERE pp.estado = 'solicitado'
            GROUP BY pp.id_pedido_proveedor, prov.empresa, pp.estado, pp.subtotal, pp.impuesto
            ORDER BY pp.id_pedido_proveedor DESC
        """, fetchall=True) or []

    def recibir_pedido_proveedor(self, id_pedido):
        con = conectar_bd()
        if not con:
            return False, ERR_CONEXION_BD
        cur = None
        try:
            cur = con.cursor(dictionary=True)
            cur.execute("SELECT estado FROM pedidos_proveedores WHERE id_pedido_proveedor = %s FOR UPDATE", (id_pedido,))
            pedido = cur.fetchone()
            if not pedido:
                return False, f"No se encontró el pedido #{id_pedido}."
            if pedido["estado"] != "solicitado":
                return False, f"El pedido #{id_pedido} ya se encuentra en estado '{pedido['estado']}'."

            cur.execute("""
                SELECT id_producto, cantidad, id_detalle_pedido_proveedor
                FROM detalles_pedidos_proveedores
                WHERE id_pedido_proveedor = %s
            """, (id_pedido,))
            detalles = cur.fetchall()
            if not detalles:
                return False, f"El pedido #{id_pedido} no tiene productos registrados."

            piezas_recibidas = 0
            for det in detalles:
                cant = int(det["cantidad"])
                cur.execute("""
                    SELECT stock_resultante
                    FROM movimientos_inventario
                    WHERE id_producto = %s
                    ORDER BY id_movimiento_inventario DESC
                    LIMIT 1
                    FOR UPDATE
                """, (det["id_producto"],))
                r = cur.fetchone()
                stock_actual = _a_int(r, "stock_resultante")
                cur.execute("""
                    INSERT INTO movimientos_inventario (tipo, cantidad, stock_resultante, id_producto, id_detalle_pedido_proveedor)
                    VALUES ('entrada', %s, %s, %s, %s)
                """, (cant, stock_actual + cant, det["id_producto"], det["id_detalle_pedido_proveedor"]))
                piezas_recibidas += cant

            cur.execute("UPDATE pedidos_proveedores SET estado='recibido' WHERE id_pedido_proveedor=%s", (id_pedido,))
            con.commit()
            self.invalidar_inventario()
            return True, f"Pedido #{id_pedido} recibido correctamente. Se sumaron {piezas_recibidas} piezas al inventario."
        except Exception as e:
            con.rollback()
            return False, f"Error al recibir mercancía: {e}"
        finally:
            self._cerrar_seguro(con, cur)

    def eliminar_proveedor(self, id_proveedor):
        try:
            self._ejecutar_consulta(
                "DELETE FROM proveedores WHERE id_proveedor = %s",
                (id_proveedor,),
                invalidar_cache=False,
            )
            return True
        except Exception as e:
            print(f"Error al eliminar proveedor: {e}")
            return False

    def crear_proveedor(self, empresa, telefono, correo):
        query = "INSERT INTO proveedores (empresa, telefono, correo) VALUES (%s, %s, %s)"
        try:
            self._ejecutar_consulta(
                query,
                (empresa.strip(), telefono.strip() or None, correo.strip() or None),
                invalidar_cache=False,
            )
            return True, "Proveedor registrado correctamente."
        except Exception as e:
            if ERR_DUPLICATE_ENTRY in str(e):
                return False, f"Ya existe un proveedor registrado con el nombre '{empresa}'."
            return False, f"Error al registrar proveedor: {e}"

    def actualizar_proveedor(self, id_proveedor, empresa, telefono, correo):
        query = "UPDATE proveedores SET empresa=%s, telefono=%s, correo=%s WHERE id_proveedor=%s"
        try:
            self._ejecutar_consulta(
                query,
                (empresa.strip(), telefono.strip() or None, correo.strip() or None, id_proveedor),
                invalidar_cache=False,
            )
            return True, "Proveedor actualizado correctamente."
        except Exception as e:
            if ERR_DUPLICATE_ENTRY in str(e):
                return False, f"Ya existe otro proveedor con el nombre '{empresa}'."
            return False, f"Error al actualizar proveedor: {e}"

    # ---------------- Apartados y Turnos de Caja ----------------
    def obtener_apartados(self):
        return self._ejecutar_consulta("""
            SELECT a.id_apartado,
                   a.nombre_cliente AS nombre,
                   DATE_FORMAT(a.fecha_entrega, '%d/%m/%Y') AS fecha,
                   a.estado,
                   GROUP_CONCAT(CONCAT(p.nombre_dulce, ' (x', da.cantidad, ')') SEPARATOR ', ') AS producto,
                   SUM(da.cantidad) AS unidades,
                   a.subtotal,
                   a.impuesto,
                   COALESCE((SELECT SUM(pa.monto) FROM pagos_apartados pa
                             WHERE pa.id_apartado = a.id_apartado), 0) AS pagado
            FROM apartados a
            JOIN detalles_apartados da ON a.id_apartado = da.id_apartado
            JOIN productos p ON da.id_producto = p.id_producto
            GROUP BY a.id_apartado, a.nombre_cliente, a.fecha_entrega, a.estado, a.subtotal, a.impuesto
            ORDER BY FIELD(a.estado, 'pendiente', 'liquidado', 'cancelado'), a.fecha_entrega ASC
        """, fetchall=True) or []

    def abrir_o_recuperar_turno(self, id_usuario, id_caja):
        con = conectar_bd()
        cur = None
        try:
            cur = con.cursor(dictionary=True, buffered=True)
            cur.execute(
                """SELECT id_corte_caja FROM cortes_caja
                   WHERE id_usuario = %s AND estado = 'abierto'
                   ORDER BY id_corte_caja DESC LIMIT 1""",
                (int(id_usuario),),
            )
            existente = cur.fetchone()
            if existente and existente.get("id_corte_caja"):
                return int(existente["id_corte_caja"])

            cur.execute(
                "INSERT INTO cortes_caja (fondo_inicial, id_usuario, id_caja) VALUES (500.00, %s, %s)",
                (int(id_usuario), int(id_caja)),
            )
            nuevo_id = int(cur.lastrowid or 0)
            con.commit()

            if nuevo_id <= 0:
                cur.execute(
                    """SELECT id_corte_caja FROM cortes_caja
                       WHERE id_usuario = %s AND estado = 'abierto'
                       ORDER BY id_corte_caja DESC LIMIT 1""",
                    (int(id_usuario),),
                )
                fila = cur.fetchone()
                nuevo_id = _a_int(fila, "id_corte_caja")

            if nuevo_id <= 0:
                raise RuntimeError("No se pudo obtener el ID del turno de caja recién creado.")
            return nuevo_id
        except Exception:
            with contextlib.suppress(Exception):
                con.rollback()
            raise
        finally:
            self._cerrar_seguro(con, cur)

    def validar_o_recuperar_turno_activo(self, id_turno_actual, id_usuario):
        if id_turno_actual and not isinstance(id_turno_actual, bool):
            fila = self._ejecutar_consulta(
                "SELECT id_corte_caja FROM cortes_caja WHERE id_corte_caja = %s",
                (int(id_turno_actual),),
                fetch=True,
            )
            if fila:
                return int(fila["id_corte_caja"])

        if id_usuario:
            abierto = self._ejecutar_consulta(
                """SELECT id_corte_caja FROM cortes_caja
                   WHERE id_usuario = %s AND estado = 'abierto'
                   ORDER BY id_corte_caja DESC LIMIT 1""",
                (int(id_usuario),),
                fetch=True,
            )
            if abierto:
                return int(abierto["id_corte_caja"])
        return None

    def obtener_resumen_turno_db(self, id_corte_caja):
        if not id_corte_caja:
            return {}
        fila = self._ejecutar_consulta("""
            SELECT
                cc.id_corte_caja,
                cc.fecha_hora_inicio,
                cc.fondo_inicial,
                ca.numero_caja,
                (SELECT COUNT(*) FROM ventas WHERE id_corte_caja = cc.id_corte_caja) AS num_ventas,
                (SELECT COALESCE(SUM(subtotal + impuesto), 0) FROM ventas WHERE id_corte_caja = cc.id_corte_caja) AS total_ventas,
                (SELECT COALESCE(SUM(CASE WHEN id_metodo_pago = 1 THEN monto ELSE 0 END), 0) FROM pagos_ventas WHERE id_corte_caja = cc.id_corte_caja) AS ef_v,
                (SELECT COALESCE(SUM(CASE WHEN id_metodo_pago IN (2, 3) THEN monto ELSE 0 END), 0) FROM pagos_ventas WHERE id_corte_caja = cc.id_corte_caja) AS tj_v,
                (SELECT COUNT(*) FROM apartados WHERE id_corte_caja = cc.id_corte_caja) AS num_apartados,
                (SELECT COALESCE(SUM(CASE WHEN id_metodo_pago = 1 THEN monto ELSE 0 END), 0) FROM pagos_apartados WHERE id_corte_caja = cc.id_corte_caja) AS ef_a,
                (SELECT COALESCE(SUM(CASE WHEN id_metodo_pago IN (2, 3) THEN monto ELSE 0 END), 0) FROM pagos_apartados WHERE id_corte_caja = cc.id_corte_caja) AS tj_a
            FROM cortes_caja cc
            JOIN cajas ca ON cc.id_caja = ca.id_caja
            WHERE cc.id_corte_caja = %s
        """, (id_corte_caja,), fetch=True) or {}

        fondo = _a_float(fila, "fondo_inicial")
        ef_v = _a_float(fila, "ef_v")
        tj_v = _a_float(fila, "tj_v")
        ef_a = _a_float(fila, "ef_a")
        tj_a = _a_float(fila, "tj_a")

        return {
            "id_corte_caja": id_corte_caja,
            "numero_caja": fila.get("numero_caja", "N/D"),
            "fecha_hora_inicio": fila.get("fecha_hora_inicio"),
            "fondo_inicial": round(fondo, 2),
            "num_ventas": _a_int(fila, "num_ventas"),
            "total_ventas": round(_a_float(fila, "total_ventas"), 2),
            "num_apartados": _a_int(fila, "num_apartados"),
            "efectivo_ventas": round(ef_v, 2),
            "tarjeta_ventas": round(tj_v, 2),
            "efectivo_apartados": round(ef_a, 2),
            "tarjeta_apartados": round(tj_a, 2),
            "total_efectivo_cobrado": round(ef_v + ef_a, 2),
            "total_tarjeta_cobrado": round(tj_v + tj_a, 2),
            "efectivo_esperado": round(fondo + ef_v + ef_a, 2),
        }