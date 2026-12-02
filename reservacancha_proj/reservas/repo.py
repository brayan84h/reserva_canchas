from reservacancha_proj.db import db_transaction, fetch_all_dicts, fetch_one_dict
from django.contrib.auth.hashers import make_password


class ReservaRepository:
    @staticmethod
    def listar_canchas_activas():
        sql = """
            SELECT c.id_cancha, c.nombre AS cancha_nombre, c.ubicacion_interna,
                   c.precio_hora, s.id_sucursal, s.nombre_sucursal, s.direccion,
                   t.nombre AS tipo_cancha
            FROM CANCHAS c
            JOIN SUCURSALES s ON c.id_sucursal = s.id_sucursal
            JOIN TIPOS_CANCHA t ON c.id_tipo_cancha = t.id_tipo_cancha
            WHERE c.activa = 1 AND s.activa = 1
            ORDER BY s.nombre_sucursal, c.nombre
        """
        with db_transaction() as cursor:
            cursor.execute(sql)
            return fetch_all_dicts(cursor)

    @staticmethod
    def obtener_horarios_disponibles(id_cancha, fecha_reserva):
        sql = """
            SELECT h.id_horario,
                   CONVERT(VARCHAR(5), h.hora_inicio, 108) AS inicio,
                   CONVERT(VARCHAR(5), h.hora_fin, 108) AS fin
            FROM HORARIOS h
            JOIN CANCHAS c ON h.id_sucursal = c.id_sucursal
            WHERE c.id_cancha = ?
              AND h.id_horario NOT IN (
                  SELECT r.id_horario
                  FROM RESERVAS r
                  JOIN ESTADOS_RESERVA er ON r.id_estado_reserva = er.id_estado_reserva
                  WHERE r.id_cancha = ?
                    AND r.fecha_reserva = ?
                    AND er.ocupa_horario = 1
              )
            ORDER BY h.hora_inicio
        """
        with db_transaction() as cursor:
            cursor.execute(sql, (id_cancha, id_cancha, fecha_reserva))
            return fetch_all_dicts(cursor)

    @staticmethod
    def crear_reserva(id_cliente, id_cancha, id_horario, fecha_reserva):
        with db_transaction() as cursor:
            cursor.execute(
                "SELECT precio_hora FROM CANCHAS WHERE id_cancha = ? AND activa = 1",
                (id_cancha,),
            )
            cancha = fetch_one_dict(cursor)
            if not cancha:
                raise ValueError("La cancha seleccionada no existe o está inactiva.")

            cursor.execute(
                "SELECT id_estado_reserva FROM ESTADOS_RESERVA WHERE nombre_estado = 'pendiente'"
            )
            estado = fetch_one_dict(cursor)
            if not estado:
                raise ValueError("No existe el estado 'pendiente' en ESTADOS_RESERVA.")

            sql_insert = """
                INSERT INTO RESERVAS (id_cliente, id_cancha, id_horario, id_estado_reserva, fecha_reserva, monto_acordado)
                OUTPUT INSERTED.id_reserva
                VALUES (?, ?, ?, ?, ?, ?)
            """
            cursor.execute(
                sql_insert,
                (
                    id_cliente,
                    id_cancha,
                    id_horario,
                    estado["id_estado_reserva"],
                    fecha_reserva,
                    cancha["precio_hora"],
                ),
            )
            id_reserva = cursor.fetchone()[0]

            cursor.execute(
                """
                INSERT INTO HISTORIAL_RESERVAS (
                    id_reserva, id_usuario_admin, id_estado_anterior, id_estado_nuevo,
                    fecha_nueva, id_horario_nuevo, motivo_cambio
                )
                VALUES (?, NULL, NULL, ?, ?, ?, ?)
                """,
                (
                    id_reserva,
                    estado["id_estado_reserva"],
                    fecha_reserva,
                    id_horario,
                    "Reserva creada por el cliente",
                ),
            )
            return id_reserva

    @staticmethod
    def listar_reservas_cliente(id_cliente):
        sql = """
            SELECT r.id_reserva,
                   s.nombre_sucursal,
                   c.nombre AS cancha,
                   r.fecha_reserva,
                   CONVERT(VARCHAR(5), h.hora_inicio, 108) AS hora_inicio,
                   CONVERT(VARCHAR(5), h.hora_fin, 108) AS hora_fin,
                   er.nombre_estado AS estado,
                   r.monto_acordado,
                   ISNULL(ec.total_pagado, 0) AS total_pagado,
                   ISNULL(ec.saldo_pendiente, r.monto_acordado) AS saldo_pendiente,
                   DATEDIFF(DAY, CAST(GETDATE() AS DATE), r.fecha_reserva) AS dias_anticipacion
            FROM RESERVAS r
            JOIN ESTADOS_RESERVA er ON r.id_estado_reserva = er.id_estado_reserva
            JOIN CANCHAS c ON r.id_cancha = c.id_cancha
            JOIN SUCURSALES s ON c.id_sucursal = s.id_sucursal
            JOIN HORARIOS h ON r.id_horario = h.id_horario
            LEFT JOIN dbo.vw_estado_cuenta_reservas ec ON r.id_reserva = ec.id_reserva
            WHERE r.id_cliente = ?
            ORDER BY r.fecha_reserva DESC, h.hora_inicio DESC
        """
        with db_transaction() as cursor:
            cursor.execute(sql, (id_cliente,))
            filas = fetch_all_dicts(cursor)
            for f in filas:
                f["puede_cancelar"] = (
                    f["estado"] in ("pendiente", "confirmada")
                    and f["dias_anticipacion"] >= 3
                )
            return filas

    @staticmethod
    def cancelar_reserva_cliente(id_reserva, id_cliente, motivo_cliente=""):
        with db_transaction() as cursor:
            cursor.execute(
                """
                SELECT r.id_estado_reserva, r.fecha_reserva, r.id_horario, er.nombre_estado,
                       DATEDIFF(DAY, CAST(GETDATE() AS DATE), r.fecha_reserva) AS dias_anticipacion
                FROM RESERVAS r
                JOIN ESTADOS_RESERVA er ON r.id_estado_reserva = er.id_estado_reserva
                WHERE r.id_reserva = ? AND r.id_cliente = ?
                """,
                (id_reserva, id_cliente),
            )
            actual = fetch_one_dict(cursor)
            if not actual:
                raise ValueError("La reserva no existe o no pertenece a tu cuenta.")
            if actual["nombre_estado"] == "cancelada":
                raise ValueError("Esta reserva ya se encuentra cancelada.")
            if actual["dias_anticipacion"] < 3:
                raise ValueError(
                    "Solo puedes cancelar con al menos 3 días de anticipación a la fecha de la reserva."
                )

            cursor.execute(
                "SELECT id_estado_reserva FROM ESTADOS_RESERVA WHERE nombre_estado = 'cancelada'"
            )
            est_cancelada = fetch_one_dict(cursor)
            if not est_cancelada:
                raise ValueError("No existe el estado 'cancelada' en ESTADOS_RESERVA.")

            cursor.execute(
                "UPDATE RESERVAS SET id_estado_reserva = ? WHERE id_reserva = ?",
                (est_cancelada["id_estado_reserva"], id_reserva),
            )

            motivo = motivo_cliente.strip() or "Cancelada por el cliente con anticipación reglamentaria"
            cursor.execute(
                """
                INSERT INTO HISTORIAL_RESERVAS (
                    id_reserva, id_usuario_admin, id_estado_anterior, id_estado_nuevo,
                    fecha_anterior, fecha_nueva, id_horario_anterior, id_horario_nuevo, motivo_cambio
                )
                VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    id_reserva,
                    actual["id_estado_reserva"],
                    est_cancelada["id_estado_reserva"],
                    actual["fecha_reserva"],
                    actual["fecha_reserva"],
                    actual["id_horario"],
                    actual["id_horario"],
                    motivo,
                ),
            )

    @staticmethod
    def registrar_pago_cliente(
        id_reserva,
        id_cliente,
        id_metodo_pago,
        monto,
        numero_autorizacion="",
        banco_emisor="",
        ultimos4="",
        titular_tarjeta="",
    ):
        with db_transaction() as cursor:
            cursor.execute(
                """
                SELECT r.id_reserva, ec.saldo_pendiente
                FROM RESERVAS r
                JOIN dbo.vw_estado_cuenta_reservas ec ON r.id_reserva = ec.id_reserva
                WHERE r.id_reserva = ? AND r.id_cliente = ?
                """,
                (id_reserva, id_cliente),
            )
            res = fetch_one_dict(cursor)
            if not res:
                raise ValueError("No se encontró la reserva asociada a tu cuenta.")
            if float(monto) <= 0:
                raise ValueError("El monto a pagar debe ser mayor a cero.")
            if float(monto) > float(res["saldo_pendiente"]):
                raise ValueError("El monto ingresado supera el saldo pendiente de la reserva.")

            cursor.execute(
                "SELECT id_estado_pago FROM ESTADOS_PAGO WHERE nombre_estado = 'Aprobado'"
            )
            estado_pago = fetch_one_dict(cursor)
            if not estado_pago:
                raise ValueError("No existe el estado 'Aprobado' en ESTADOS_PAGO.")

            id_comprobante = None
            ref_autorizacion = numero_autorizacion.strip()
            if ultimos4.strip():
                ref_autorizacion = (
                    f"TARJ-****{ultimos4.strip()[-4:]}"
                    + (f" ({titular_tarjeta.strip()})" if titular_tarjeta.strip() else "")
                    + (f" - {ref_autorizacion}" if ref_autorizacion else "")
                )

            if ref_autorizacion or banco_emisor.strip():
                cursor.execute(
                    """
                    INSERT INTO COMPROBANTES_PAGO (numero_autorizacion, banco_emisor)
                    OUTPUT INSERTED.id_comprobante
                    VALUES (?, ?)
                    """,
                    (ref_autorizacion or "PAGO-ONLINE", banco_emisor.strip() or None),
                )
                id_comprobante = cursor.fetchone()[0]

            cursor.execute(
                """
                INSERT INTO PAGOS (id_reserva, id_metodo_pago, id_estado_pago, id_comprobante, id_usuario_admin, monto)
                VALUES (?, ?, ?, ?, NULL, ?)
                """,
                (
                    id_reserva,
                    id_metodo_pago,
                    estado_pago["id_estado_pago"],
                    id_comprobante,
                    monto,
                ),
            )

    @staticmethod
    def listar_reservas_admin(id_sucursal=None):
        sql = """
            SELECT ec.id_reserva, ec.nombre_sucursal, ec.cancha, ec.cliente_nombre,
                   ec.fecha_reserva,
                   CONVERT(VARCHAR(5), ec.hora_inicio, 108) AS hora_inicio,
                   CONVERT(VARCHAR(5), ec.hora_fin, 108) AS hora_fin,
                   ec.estado, ec.monto_acordado, ec.total_pagado, ec.saldo_pendiente
            FROM dbo.vw_estado_cuenta_reservas ec
            JOIN RESERVAS r ON ec.id_reserva = r.id_reserva
            JOIN CANCHAS c ON r.id_cancha = c.id_cancha
        """
        params = []
        if id_sucursal is not None:
            sql += " WHERE c.id_sucursal = ?"
            params.append(id_sucursal)
        sql += " ORDER BY ec.fecha_reserva DESC, ec.hora_inicio DESC"

        with db_transaction() as cursor:
            cursor.execute(sql, params)
            return fetch_all_dicts(cursor)

    @staticmethod
    def listar_catalogos_admin():
        with db_transaction() as cursor:
            cursor.execute("SELECT id_estado_reserva, nombre_estado FROM ESTADOS_RESERVA WHERE activo = 1")
            estados = fetch_all_dicts(cursor)
            cursor.execute("SELECT id_metodo_pago, nombre FROM METODOS_PAGO WHERE activo = 1")
            metodos = fetch_all_dicts(cursor)
            return estados, metodos

    @staticmethod
    def cambiar_estado_reserva(id_reserva, id_admin, id_estado_nuevo, motivo):
        with db_transaction() as cursor:
            cursor.execute(
                "SELECT id_estado_reserva, fecha_reserva, id_horario FROM RESERVAS WHERE id_reserva = ?",
                (id_reserva,),
            )
            actual = fetch_one_dict(cursor)
            if not actual:
                raise ValueError("La reserva no existe.")

            cursor.execute(
                "UPDATE RESERVAS SET id_estado_reserva = ? WHERE id_reserva = ?",
                (id_estado_nuevo, id_reserva),
            )

            cursor.execute(
                """
                INSERT INTO HISTORIAL_RESERVAS (
                    id_reserva, id_usuario_admin, id_estado_anterior, id_estado_nuevo,
                    fecha_anterior, fecha_nueva, id_horario_anterior, id_horario_nuevo, motivo_cambio
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    id_reserva,
                    id_admin,
                    actual["id_estado_reserva"],
                    id_estado_nuevo,
                    actual["fecha_reserva"],
                    actual["fecha_reserva"],
                    actual["id_horario"],
                    actual["id_horario"],
                    motivo,
                ),
            )

    @staticmethod
    def obtener_historial_reserva(id_reserva):
        sql = """
            SELECT h.id_historial,
                   ISNULL(ea.nombre_estado, 'NUEVA') AS estado_anterior,
                   en.nombre_estado AS estado_nuevo,
                   h.motivo_cambio,
                   CONVERT(VARCHAR(19), h.fecha_cambio, 120) AS fecha_cambio,
                   CASE
                       WHEN h.id_usuario_admin IS NULL THEN 'Cliente'
                       ELSE 'Admin: ' + u.primer_nombre + ' ' + u.primer_apellido
                   END AS responsable
            FROM HISTORIAL_RESERVAS h
            LEFT JOIN ESTADOS_RESERVA ea ON h.id_estado_anterior = ea.id_estado_reserva
            JOIN ESTADOS_RESERVA en ON h.id_estado_nuevo = en.id_estado_reserva
            LEFT JOIN USUARIOS_ADMINISTRADORES u ON h.id_usuario_admin = u.id_usuario
            WHERE h.id_reserva = ?
            ORDER BY h.fecha_cambio DESC
        """
        with db_transaction() as cursor:
            cursor.execute(sql, (id_reserva,))
            return fetch_all_dicts(cursor)

    @staticmethod
    def registrar_pago(id_reserva, id_metodo_pago, monto, id_admin, numero_autorizacion="", banco_emisor=""):
        with db_transaction() as cursor:
            cursor.execute(
                "SELECT saldo_pendiente FROM dbo.vw_estado_cuenta_reservas WHERE id_reserva = ?",
                (id_reserva,),
            )
            estado_cta = fetch_one_dict(cursor)
            if not estado_cta:
                raise ValueError("Reserva no encontrada.")
            if float(monto) <= 0 or float(monto) > float(estado_cta["saldo_pendiente"]):
                raise ValueError("El monto del pago debe ser mayor a 0 y no exceder el saldo pendiente.")

            cursor.execute("SELECT id_estado_pago FROM ESTADOS_PAGO WHERE nombre_estado = 'Aprobado'")
            estado_pago = fetch_one_dict(cursor)

            id_comprobante = None
            if numero_autorizacion.strip():
                cursor.execute(
                    """
                    INSERT INTO COMPROBANTES_PAGO (numero_autorizacion, banco_emisor)
                    OUTPUT INSERTED.id_comprobante
                    VALUES (?, ?)
                    """,
                    (numero_autorizacion.strip(), banco_emisor.strip() or None),
                )
                id_comprobante = cursor.fetchone()[0]

            cursor.execute(
                """
                INSERT INTO PAGOS (id_reserva, id_metodo_pago, id_estado_pago, id_comprobante, id_usuario_admin, monto)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (id_reserva, id_metodo_pago, estado_pago["id_estado_pago"], id_comprobante, id_admin, monto),
            )

    @staticmethod
    def listar_clientes():
        sql = """
            SELECT id_cliente,
                   CONCAT(primer_nombre, ' ', ISNULL(segundo_nombre + ' ', ''), primer_apellido, ' ', ISNULL(segundo_apellido, '')) AS nombre_completo,
                   telefono, correo,
                   CONVERT(VARCHAR(10), fecha_registro, 120) AS fecha_registro
            FROM CLIENTES
            ORDER BY primer_nombre, primer_apellido
        """
        with db_transaction() as cursor:
            cursor.execute(sql)
            return fetch_all_dicts(cursor)

    @staticmethod
    def listar_canchas_por_sucursal(id_sucursal):
        sql = """
            SELECT c.id_cancha, c.nombre AS cancha_nombre, c.precio_hora, c.ubicacion_interna,
                   s.nombre_sucursal, t.nombre AS tipo_cancha
            FROM CANCHAS c
            JOIN SUCURSALES s ON c.id_sucursal = s.id_sucursal
            JOIN TIPOS_CANCHA t ON c.id_tipo_cancha = t.id_tipo_cancha
            WHERE c.activa = 1 AND s.activa = 1 AND c.id_sucursal = ?
            ORDER BY c.nombre
        """
        with db_transaction() as cursor:
            cursor.execute(sql, (id_sucursal,))
            return fetch_all_dicts(cursor)

    @staticmethod
    def crear_reserva_admin(
        id_admin,
        id_cancha,
        id_horario,
        fecha_reserva,
        id_cliente_existente=None,
        nuevo_cliente=None,
    ):
        with db_transaction() as cursor:
            if id_cliente_existente:
                id_cliente = int(id_cliente_existente)
            elif nuevo_cliente:
                correo = nuevo_cliente["correo"].strip().lower()
                cursor.execute("SELECT id_cliente FROM CLIENTES WHERE LOWER(correo) = ?", (correo,))
                if cursor.fetchone():
                    raise ValueError("Ya existe un cliente registrado con ese correo.")

                pwd_hash = make_password(nuevo_cliente.get("password") or "123456")
                cursor.execute(
                    """
                    INSERT INTO CLIENTES (
                        primer_nombre, segundo_nombre, primer_apellido, segundo_apellido,
                        telefono, correo, password_hash
                    )
                    OUTPUT INSERTED.id_cliente
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        nuevo_cliente["primer_nombre"].strip(),
                        nuevo_cliente.get("segundo_nombre", "").strip() or None,
                        nuevo_cliente["primer_apellido"].strip(),
                        nuevo_cliente.get("segundo_apellido", "").strip() or None,
                        nuevo_cliente["telefono"].strip(),
                        correo,
                        pwd_hash,
                    ),
                )
                id_cliente = cursor.fetchone()[0]
            else:
                raise ValueError("Debe seleccionar un cliente existente o ingresar los datos de un cliente nuevo.")

            cursor.execute(
                "SELECT precio_hora FROM CANCHAS WHERE id_cancha = ? AND activa = 1",
                (id_cancha,),
            )
            cancha = fetch_one_dict(cursor)
            if not cancha:
                raise ValueError("La cancha seleccionada no existe o está inactiva.")

            cursor.execute(
                "SELECT id_estado_reserva FROM ESTADOS_RESERVA WHERE nombre_estado = 'confirmada'"
            )
            estado = fetch_one_dict(cursor)
            if not estado:
                raise ValueError("No existe el estado 'confirmada' en ESTADOS_RESERVA.")

            cursor.execute(
                """
                INSERT INTO RESERVAS (id_cliente, id_cancha, id_horario, id_estado_reserva, fecha_reserva, monto_acordado)
                OUTPUT INSERTED.id_reserva
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    id_cliente,
                    id_cancha,
                    id_horario,
                    estado["id_estado_reserva"],
                    fecha_reserva,
                    cancha["precio_hora"],
                ),
            )
            id_reserva = cursor.fetchone()[0]

            cursor.execute(
                """
                INSERT INTO HISTORIAL_RESERVAS (
                    id_reserva, id_usuario_admin, id_estado_anterior, id_estado_nuevo,
                    fecha_nueva, id_horario_nuevo, motivo_cambio
                )
                VALUES (?, ?, NULL, ?, ?, ?, ?)
                """,
                (
                    id_reserva,
                    id_admin,
                    estado["id_estado_reserva"],
                    fecha_reserva,
                    id_horario,
                    "Reserva creada directamente desde administración",
                ),
            )
            return id_reserva

    @staticmethod
    def listar_empresas():
        sql = """
            SELECT e.id_empresa, e.nombre_fiscal, e.rtn_nit, e.correo_contacto,
                   COUNT(s.id_sucursal) AS total_sucursales
            FROM EMPRESAS e
            LEFT JOIN SUCURSALES s ON e.id_empresa = s.id_empresa
            GROUP BY e.id_empresa, e.nombre_fiscal, e.rtn_nit, e.correo_contacto
            ORDER BY e.nombre_fiscal
        """
        with db_transaction() as cursor:
            cursor.execute(sql)
            return fetch_all_dicts(cursor)

    @staticmethod
    def crear_empresa(nombre_fiscal, rtn_nit, correo_contacto):
        with db_transaction() as cursor:
            cursor.execute(
                "SELECT id_empresa FROM EMPRESAS WHERE rtn_nit = ?",
                (rtn_nit.strip(),),
            )
            if cursor.fetchone():
                raise ValueError("Ya existe una empresa registrada con ese RTN / NIT.")

            cursor.execute(
                """
                INSERT INTO EMPRESAS (nombre_fiscal, rtn_nit, correo_contacto)
                OUTPUT INSERTED.id_empresa
                VALUES (?, ?, ?)
                """,
                (nombre_fiscal.strip(), rtn_nit.strip(), correo_contacto.strip().lower()),
            )
            return cursor.fetchone()[0]

    @staticmethod
    def crear_sucursal(id_empresa, nombre_sucursal, direccion, telefono):
        with db_transaction() as cursor:
            cursor.execute(
                """
                INSERT INTO SUCURSALES (id_empresa, nombre_sucursal, direccion, telefono, activa)
                OUTPUT INSERTED.id_sucursal
                VALUES (?, ?, ?, ?, 1)
                """,
                (id_empresa, nombre_sucursal.strip(), direccion.strip(), telefono.strip()),
            )
            id_sucursal = cursor.fetchone()[0]

            bloques = [
                ("08:00:00", "09:00:00"),
                ("09:00:00", "10:00:00"),
                ("16:00:00", "17:00:00"),
                ("17:00:00", "18:00:00"),
                ("18:00:00", "19:00:00"),
                ("19:00:00", "20:00:00"),
            ]
            for ini, fin in bloques:
                cursor.execute(
                    "INSERT INTO HORARIOS (id_sucursal, hora_inicio, hora_fin) VALUES (?, ?, ?)",
                    (id_sucursal, ini, fin),
                )
            return id_sucursal

    @staticmethod
    def listar_sucursales_y_tipos():
        with db_transaction() as cursor:
            cursor.execute("""
                SELECT s.id_sucursal, s.nombre_sucursal, s.direccion, s.telefono, e.nombre_fiscal
                FROM SUCURSALES s
                JOIN EMPRESAS e ON s.id_empresa = e.id_empresa
                WHERE s.activa = 1
                ORDER BY e.nombre_fiscal, s.nombre_sucursal
            """)
            sucursales = fetch_all_dicts(cursor)

            cursor.execute("SELECT id_tipo_cancha, nombre FROM TIPOS_CANCHA ORDER BY nombre")
            tipos = fetch_all_dicts(cursor)
            return sucursales, tipos

    @staticmethod
    def listar_todas_las_canchas():
        sql = """
            SELECT c.id_cancha, c.nombre AS cancha_nombre, c.ubicacion_interna,
                   c.precio_hora, c.activa, s.nombre_sucursal, t.nombre AS tipo_cancha
            FROM CANCHAS c
            JOIN SUCURSALES s ON c.id_sucursal = s.id_sucursal
            JOIN TIPOS_CANCHA t ON c.id_tipo_cancha = t.id_tipo_cancha
            ORDER BY s.nombre_sucursal, c.nombre
        """
        with db_transaction() as cursor:
            cursor.execute(sql)
            return fetch_all_dicts(cursor)

    @staticmethod
    def crear_cancha(id_sucursal, id_tipo_cancha, nombre, ubicacion_interna, precio_hora):
        with db_transaction() as cursor:
            cursor.execute(
                """
                INSERT INTO CANCHAS (id_sucursal, id_tipo_cancha, nombre, ubicacion_interna, precio_hora, activa)
                OUTPUT INSERTED.id_cancha
                VALUES (?, ?, ?, ?, ?, 1)
                """,
                (id_sucursal, id_tipo_cancha, nombre.strip(), ubicacion_interna.strip() or None, precio_hora),
            )
            return cursor.fetchone()[0]

    # ==================== MÉTODOS DE ELIMINACIÓN (SUPER ADMIN) ====================
    @staticmethod
    def eliminar_reserva(id_reserva):
        with db_transaction() as cursor:
            cursor.execute("DELETE FROM PAGOS WHERE id_reserva = ?", (id_reserva,))
            cursor.execute("DELETE FROM HISTORIAL_RESERVAS WHERE id_reserva = ?", (id_reserva,))
            cursor.execute("DELETE FROM RESERVAS WHERE id_reserva = ?", (id_reserva,))
            if cursor.rowcount == 0:
                raise ValueError("La reserva no existe o ya fue eliminada.")

    @staticmethod
    def eliminar_cliente(id_cliente):
        with db_transaction() as cursor:
            cursor.execute("SELECT COUNT(*) FROM RESERVAS WHERE id_cliente = ?", (id_cliente,))
            total_res = cursor.fetchone()[0]
            if total_res > 0:
                raise ValueError(
                    f"No se puede eliminar el cliente porque tiene {total_res} reserva(s) asociada(s). Elimina primero sus reservas."
                )
            cursor.execute("DELETE FROM CLIENTES WHERE id_cliente = ?", (id_cliente,))
            if cursor.rowcount == 0:
                raise ValueError("El cliente no existe o ya fue eliminado.")

    @staticmethod
    def eliminar_empresa(id_empresa):
        with db_transaction() as cursor:
            cursor.execute("SELECT COUNT(*) FROM SUCURSALES WHERE id_empresa = ?", (id_empresa,))
            total_suc = cursor.fetchone()[0]
            if total_suc > 0:
                raise ValueError(
                    f"No se puede eliminar la empresa porque tiene {total_suc} sucursal(es) registrada(s)."
                )
            cursor.execute("DELETE FROM EMPRESAS WHERE id_empresa = ?", (id_empresa,))
            if cursor.rowcount == 0:
                raise ValueError("La empresa no existe o ya fue eliminada.")