import os
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
import pymysql
from flask import Flask, jsonify, request, send_file, send_from_directory, session
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_connection
from pdf_generator import (
    generar_pdf_comprobante,
    generar_pdf_prestamo_completo,
    generar_pdf_resumen_plataforma,
)


class CustomJSONProvider(DefaultJSONProvider):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, (datetime, date)):
            return obj.strftime("%Y-%m-%d %H:%M:%S") if isinstance(obj, datetime) else obj.isoformat()
        return super().default(obj)


app = Flask(__name__, static_folder="static")
app.json = CustomJSONProvider(app)
CORS(app)

# Clave para firmar la cookie de sesión. En producción definir SECRET_KEY en el entorno.
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key-sistema-prestamos")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)


def sesion_iniciada():
    return "id_usuario" in session


def usuario_actual():
    """Devuelve el usuario autenticado con su saldo, sin exponer el hash."""
    if not sesion_iniciada():
        return None
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    u.id_usuario,
                    u.username,
                    CONCAT(u.nombres, ' ', u.apellidos) AS nombre_completo,
                    u.email,
                    u.rol,
                    u.clasificacion_riesgo,
                    b.saldo_disponible
                FROM usuarios u
                LEFT JOIN billeteras b ON b.id_usuario = u.id_usuario
                WHERE u.id_usuario = %s
                """,
                (session["id_usuario"],),
            )
            return cur.fetchone()
    finally:
        conn.close()


def id_actor_sesion():
    """None para ADMIN (ve todo); id del usuario autenticado para los demás roles."""
    if session.get("rol") == "ADMIN":
        return None
    return session["id_usuario"]


def sin_acceso(mensaje="No tienes permiso para consultar esta información"):
    return jsonify({"ok": False, "error": mensaje}), 403


@app.before_request
def exigir_sesion_en_api():
    """Protege la API: solo login y consulta de sesión quedan públicos."""
    if request.method == "OPTIONS":
        return None
    rutas_publicas = ("/api/login", "/api/sesion", "/api/registro")
    if request.path.startswith("/api/") and request.path not in rutas_publicas:
        if not sesion_iniciada():
            return jsonify({"ok": False, "error": "Debes iniciar sesión"}), 401
    return None


def manejar_error_sql(err):
    codigo = err.args[0] if len(err.args) > 0 else 500
    mensaje = err.args[1] if len(err.args) > 1 else str(err)
    return jsonify({"ok": False, "error": mensaje, "codigo_sql": codigo}), 400


# ==============================================================================
# 0. AUTENTICACIÓN (LOGIN, LOGOUT Y SESIÓN)
# ==============================================================================
@app.route("/api/login", methods=["POST"])
def iniciar_sesion():
    data = request.get_json(silent=True) or {}
    identificador = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not identificador or not password:
        return jsonify({"ok": False, "error": "Usuario/correo y contraseña son obligatorios"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    u.id_usuario,
                    u.username,
                    CONCAT(u.nombres, ' ', u.apellidos) AS nombre_completo,
                    u.nombres,
                    u.apellidos,
                    u.email,
                    u.password_hash,
                    u.rol,
                    u.clasificacion_riesgo,
                    b.saldo_disponible
                FROM usuarios u
                LEFT JOIN billeteras b ON b.id_usuario = u.id_usuario
                WHERE u.username = %s OR u.email = %s
                LIMIT 1
                """,
                (identificador, identificador),
            )
            usuario = cur.fetchone()
    finally:
        conn.close()

    try:
        clave_valida = bool(usuario) and check_password_hash(usuario["password_hash"], password)
    except (TypeError, ValueError):
        clave_valida = False

    if not clave_valida:
        return jsonify({"ok": False, "error": "Usuario o contraseña incorrectos"}), 401

    session.clear()
    session.permanent = True
    session["id_usuario"] = usuario["id_usuario"]
    session["username"] = usuario["username"]
    session["rol"] = usuario["rol"]

    usuario.pop("password_hash", None)
    return jsonify({
        "ok": True,
        "usuario": usuario,
        "mensaje": f"Bienvenido, {usuario['nombres']}",
    })


@app.route("/api/sesion", methods=["GET"])
def consultar_sesion():
    usuario = usuario_actual()
    if not usuario:
        return jsonify({"ok": False, "error": "Sin sesión activa"}), 401
    return jsonify({"ok": True, "usuario": usuario})


@app.route("/api/logout", methods=["POST"])
def cerrar_sesion():
    session.clear()
    return jsonify({"ok": True, "mensaje": "Sesión cerrada correctamente"})


def _campo_texto(data, clave, etiqueta, maximo, patron=None):
    """Valida un campo del registro sin confiar en validación del navegador."""
    valor = data.get(clave)
    if not isinstance(valor, str):
        valor = "" if valor is None else str(valor)
    valor = valor.strip()
    if not valor:
        raise ValueError(f"{etiqueta} es obligatorio")
    if len(valor) > maximo:
        raise ValueError(f"{etiqueta} es demasiado largo")
    if patron and not patron.fullmatch(valor):
        raise ValueError(f"{etiqueta} no tiene un formato válido")
    return valor


@app.route("/api/registro", methods=["POST"])
def registrar_usuario():
    data = request.get_json(silent=True) or {}

    patron_usuario = re.compile(r"[A-Za-z0-9._-]{3,50}")
    patron_email = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
    patron_telefono = re.compile(r"[0-9+()\-\s]{7,20}")
    patron_cedula = re.compile(r"[A-Za-z0-9-]{4,25}")

    try:
        username = _campo_texto(data, "username", "El usuario", 50, patron_usuario)
        nombres = _campo_texto(data, "nombres", "Los nombres", 100)
        apellidos = _campo_texto(data, "apellidos", "Los apellidos", 100)
        telefono = _campo_texto(data, "numero_telefonico", "El teléfono", 20, patron_telefono)
        email = _campo_texto(data, "email", "El correo", 120, patron_email)
        cedula = _campo_texto(data, "numero_cedula", "La cédula", 25, patron_cedula)
        nacionalidad = _campo_texto(data, "nacionalidad", "La nacionalidad", 50)
        direccion = _campo_texto(data, "direccion", "La dirección", 500)

        rol = _campo_texto(data, "rol", "El tipo de cuenta", 20)
        if rol not in ("SOLICITANTE", "INVERSIONISTA"):
            raise ValueError("Selecciona un tipo de cuenta válido")

        password = data.get("password")
        confirmacion = data.get("confirmar_password")
        if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
            raise ValueError("La contraseña debe tener entre 8 y 128 caracteres")
        if password != confirmacion:
            raise ValueError("Las contraseñas no coinciden")
    except ValueError as err:
        return jsonify({"ok": False, "error": str(err)}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM usuarios WHERE username = %s OR email = %s LIMIT 1",
                (username, email),
            )
            if cur.fetchone():
                return jsonify({"ok": False, "error": "El usuario o el correo ya está registrado"}), 409

            cur.execute(
                "SELECT 1 FROM verificaciones WHERE numero_cedula = %s LIMIT 1",
                (cedula,),
            )
            if cur.fetchone():
                return jsonify({"ok": False, "error": "La cédula ya está registrada"}), 409

        password_hash = generate_password_hash(password, method="pbkdf2:sha256:1000000")

        conn.begin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO usuarios
                        (username, nombres, apellidos, numero_telefonico, email,
                         password_hash, rol, clasificacion_riesgo)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, 'B')
                    """,
                    (username, nombres, apellidos, telefono, email, password_hash, rol),
                )
                id_usuario = cur.lastrowid

                # La verificación queda pendiente hasta que se carguen los documentos.
                cur.execute(
                    """
                    INSERT INTO verificaciones
                        (id_usuario, estado_verificacion, numero_cedula, nacionalidad,
                         direccion, img_documento, img_domicilio, img_biometrico)
                    VALUES (%s, 'PENDIENTE', %s, %s, %s, '', '', '')
                    """,
                    (id_usuario, cedula, nacionalidad, direccion),
                )
            conn.commit()
        except pymysql.err.IntegrityError as err:
            conn.rollback()
            if err.args and err.args[0] == 1062:
                return jsonify({"ok": False, "error": "El usuario, correo o cédula ya está registrado"}), 409
            return manejar_error_sql(err)
        except pymysql.MySQLError as err:
            conn.rollback()
            return manejar_error_sql(err)
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()

    session.clear()
    session.permanent = True
    session["id_usuario"] = id_usuario
    session["username"] = username
    session["rol"] = rol

    return jsonify({
        "ok": True,
        "usuario": usuario_actual(),
        "mensaje": "Cuenta creada. Tu verificación de identidad queda pendiente.",
    }), 201


# ==============================================================================
# RUTA PRINCIPAL (FRONTEND WEB)
# ==============================================================================
@app.route("/")
def landing():
    return send_from_directory("static", "landing.html")


@app.route("/app")
def aplicacion():
    return send_from_directory("static", "index.html")


# ==============================================================================
# 1. USUARIOS, ROLES Y MÉTODOS DE PAGO DE LA PLATAFORMA
# ==============================================================================
@app.route("/api/usuarios", methods=["GET"])
def listar_usuarios():
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # El administrador ve todos; cada usuario solo se ve a sí mismo.
            filtro = "" if session.get("rol") == "ADMIN" else "WHERE u.id_usuario = %s"
            params = () if session.get("rol") == "ADMIN" else (session["id_usuario"],)
            cur.execute(
                f"""
                SELECT 
                    u.id_usuario,
                    u.username,
                    CONCAT(u.nombres, ' ', u.apellidos) AS nombre_completo,
                    u.email,
                    u.rol,
                    u.clasificacion_riesgo,
                    b.id_billetera,
                    b.saldo_disponible
                FROM usuarios u
                LEFT JOIN billeteras b ON u.id_usuario = b.id_usuario
                {filtro}
                ORDER BY u.id_usuario ASC
                """,
                params,
            )
            usuarios = cur.fetchall()
        return jsonify({"ok": True, "usuarios": usuarios})
    finally:
        conn.close()


@app.route("/api/usuarios/<int:id_usuario>/metodos-pago", methods=["GET"])
def listar_metodos_usuario(id_usuario):
    if session.get("rol") != "ADMIN" and id_usuario != session["id_usuario"]:
        return jsonify({"ok": False, "error": "Solo puedes consultar tus propios métodos de pago"}), 403

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT 
                    mpu.id_metodo_usuario,
                    mpu.id_usuario,
                    mp.id_metodo_plataforma,
                    mp.nombre AS plataforma,
                    mp.tipo,
                    mpu.detalles,
                    mpu.es_principal
                FROM metodos_pago_usuario mpu
                INNER JOIN metodos_plataforma mp 
                    ON mpu.id_metodo_plataforma = mp.id_metodo_plataforma
                WHERE mpu.id_usuario = %s AND mp.activo = TRUE
                """,
                (id_usuario,),
            )
            metodos = cur.fetchall()
        return jsonify({"ok": True, "metodos": metodos})
    finally:
        conn.close()


# ==============================================================================
# 2. BILLETERA DIGITAL Y MOVIMIENTOS (CON FILTROS)
# ==============================================================================
@app.route("/api/billetera/<int:id_usuario>", methods=["GET"])
def consultar_billetera(id_usuario):
    if session.get("rol") != "ADMIN" and id_usuario != session["id_usuario"]:
        return jsonify({"ok": False, "error": "Solo puedes consultar tu propia billetera"}), 403

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT b.*, CONCAT(u.nombres, ' ', u.apellidos) AS nombre_usuario, u.rol
                FROM billeteras b
                INNER JOIN usuarios u ON b.id_usuario = u.id_usuario
                WHERE b.id_usuario = %s
                """,
                (id_usuario,),
            )
            billetera = cur.fetchone()
        if not billetera:
            return jsonify({"ok": False, "error": "Billetera no encontrada"}), 404
        return jsonify({"ok": True, "billetera": billetera})
    finally:
        conn.close()


@app.route("/api/billetera/recargar", methods=["POST"])
def recargar_billetera():
    data = request.get_json(silent=True) or {}
    # Un usuario normal solo puede recargar su propia billetera; el admin puede indicar otra.
    id_usuario = (data.get("id_usuario") if session.get("rol") == "ADMIN" else None) or session["id_usuario"]
    monto = data.get("monto")
    id_metodo_usuario = data.get("id_metodo_usuario") or None
    concepto = data.get("concepto") or "Recarga de saldo a billetera digital"

    if not id_usuario or not monto or float(monto) <= 0:
        return jsonify({"ok": False, "error": "Usuario y monto mayor a 0 son obligatorios"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # El trigger trg_transacciones_after_insert actualiza saldo y registra movimiento
            cur.execute(
                """
                INSERT INTO transacciones (id_usuario, id_metodo_usuario, tipo_operacion, monto, concepto)
                VALUES (%s, %s, 'RECARGA_BILLETERA', %s, %s)
                """,
                (id_usuario, id_metodo_usuario, monto, concepto),
            )
            id_tx = cur.lastrowid
        return jsonify({"ok": True, "id_transaccion": id_tx, "mensaje": "Saldo recargado correctamente"})
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


@app.route("/api/billetera/movimientos", methods=["GET"])
def listar_movimientos_billetera():
    id_usuario = request.args.get("id_usuario")
    # Los usuarios no administradores solo ven sus propios movimientos.
    if session.get("rol") != "ADMIN":
        id_usuario = session["id_usuario"]
    monto_min = request.args.get("monto_min")
    fecha_inicio = request.args.get("fecha_inicio")
    fecha_fin = request.args.get("fecha_fin")
    tipo_efecto = request.args.get("tipo_efecto")
    tipo_operacion = request.args.get("tipo_operacion")

    sql = "SELECT * FROM vw_historial_movimientos_billetera WHERE 1=1"
    params = []

    if id_usuario:
        sql += " AND id_usuario = %s"
        params.append(id_usuario)
    if monto_min:
        sql += " AND monto >= %s"
        params.append(monto_min)
    if fecha_inicio:
        sql += " AND DATE(fecha_movimiento) >= %s"
        params.append(fecha_inicio)
    if fecha_fin:
        sql += " AND DATE(fecha_movimiento) <= %s"
        params.append(fecha_fin)
    if tipo_efecto:
        sql += " AND tipo_efecto = %s"
        params.append(tipo_efecto)
    if tipo_operacion:
        sql += " AND tipo_operacion = %s"
        params.append(tipo_operacion)

    sql += " ORDER BY fecha_movimiento DESC, id_movimiento DESC"

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            movimientos = cur.fetchall()
        return jsonify({"ok": True, "movimientos": movimientos})
    finally:
        conn.close()


# ==============================================================================
# 3. SOLICITUDES DE PRÉSTAMO, INVERSIONES Y APROBACIÓN CON TRANSACCIÓN
# ==============================================================================
@app.route("/api/solicitudes/pendientes", methods=["GET"])
def listar_solicitudes_pendientes():
    # El mercado de solicitudes abiertas es para quien puede financiarlas o aprobarlas.
    if session.get("rol") == "SOLICITANTE":
        return sin_acceso("Las solicitudes abiertas están disponibles para inversionistas y administradores")

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM vw_solicitudes_pendientes ORDER BY fecha_solicitud DESC")
            solicitudes = cur.fetchall()
        return jsonify({"ok": True, "solicitudes": solicitudes})
    finally:
        conn.close()


@app.route("/api/solicitudes", methods=["GET"])
def listar_historial_solicitudes():
    id_solicitante = request.args.get("id_solicitante")
    estado = request.args.get("estado")
    monto_min = request.args.get("monto_min")
    fecha_inicio = request.args.get("fecha_inicio")
    fecha_fin = request.args.get("fecha_fin")

    sql = """
        SELECT 
            sp.*,
            CONCAT(u.nombres, ' ', u.apellidos) AS nombre_solicitante,
            u.clasificacion_riesgo
        FROM solicitudes_prestamo sp
        INNER JOIN usuarios u ON sp.id_solicitante = u.id_usuario
        WHERE 1=1
    """
    params = []

    # El filtro que llega del cliente solo lo respeta el administrador.
    id_actor = id_actor_sesion()
    if id_actor is not None:
        # Cada usuario ve sus propias solicitudes o las que ha financiado.
        sql += """ AND (
            sp.id_solicitante = %s
            OR sp.id_solicitud IN (
                SELECT id_solicitud FROM financiamientos WHERE id_inversionista = %s
            )
        )"""
        params.extend([id_actor, id_actor])
    elif id_solicitante:
        sql += " AND sp.id_solicitante = %s"
        params.append(id_solicitante)
    if estado and estado != "TODOS":
        sql += " AND sp.estado = %s"
        params.append(estado)
    if monto_min:
        sql += " AND sp.monto_solicitado >= %s"
        params.append(monto_min)
    if fecha_inicio:
        sql += " AND DATE(sp.fecha_solicitud) >= %s"
        params.append(fecha_inicio)
    if fecha_fin:
        sql += " AND DATE(sp.fecha_solicitud) <= %s"
        params.append(fecha_fin)

    sql += " ORDER BY sp.fecha_solicitud DESC"

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            solicitudes = cur.fetchall()
        return jsonify({"ok": True, "solicitudes": solicitudes})
    finally:
        conn.close()


@app.route("/api/solicitudes/<int:id_solicitud>", methods=["GET"])
def detalle_solicitud(id_solicitud):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT sp.*, CONCAT(u.nombres, ' ', u.apellidos) AS nombre_solicitante, u.clasificacion_riesgo
                FROM solicitudes_prestamo sp
                INNER JOIN usuarios u ON sp.id_solicitante = u.id_usuario
                WHERE sp.id_solicitud = %s
                """,
                (id_solicitud,),
            )
            solicitud = cur.fetchone()
            if not solicitud:
                return jsonify({"ok": False, "error": "Solicitud no encontrada"}), 404

            id_actor = id_actor_sesion()
            if id_actor is not None:
                cur.execute(
                    """SELECT 1 FROM financiamientos
                       WHERE id_solicitud = %s AND id_inversionista = %s LIMIT 1""",
                    (id_solicitud, id_actor),
                )
                if solicitud["id_solicitante"] != id_actor and not cur.fetchone():
                    return sin_acceso("Solo puedes ver tus préstamos o los que hayas financiado")

            cur.execute(
                """
                SELECT f.*, CONCAT(u.nombres, ' ', u.apellidos) AS nombre_inversionista
                FROM financiamientos f
                INNER JOIN usuarios u ON f.id_inversionista = u.id_usuario
                WHERE f.id_solicitud = %s
                ORDER BY f.fecha_financiamiento ASC
                """,
                (id_solicitud,),
            )
            financiamientos = cur.fetchall()

            cur.execute(
                "SELECT * FROM cuotas WHERE id_solicitud = %s ORDER BY numero_cuota ASC",
                (id_solicitud,),
            )
            cuotas = cur.fetchall()

        return jsonify({
            "ok": True,
            "solicitud": solicitud,
            "financiamientos": financiamientos,
            "cuotas": cuotas,
        })
    finally:
        conn.close()


@app.route("/api/solicitudes", methods=["POST"])
def crear_solicitud():
    if session.get("rol") != "SOLICITANTE":
        return jsonify({"ok": False, "error": "Solo los usuarios con rol SOLICITANTE pueden crear solicitudes"}), 403

    data = request.get_json(silent=True) or {}
    # El solicitante de la sesión es el dueño de la solicitud, sin importar lo que envíe el cliente.
    id_solicitante = session["id_usuario"]
    monto_solicitado = data.get("monto_solicitado")
    plazo_meses = data.get("plazo_meses")
    proposito = data.get("proposito")

    if not all([id_solicitante, monto_solicitado, plazo_meses, proposito]):
        return jsonify({"ok": False, "error": "Todos los campos de la solicitud son obligatorios"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # trg_solicitudes_before_insert calcula tasa_interes y monto_total_pagar dinámicamente
            cur.execute(
                """
                INSERT INTO solicitudes_prestamo (id_solicitante, monto_solicitado, plazo_meses, proposito)
                VALUES (%s, %s, %s, %s)
                """,
                (id_solicitante, monto_solicitado, plazo_meses, proposito),
            )
            id_sol = cur.lastrowid
        return jsonify({
            "ok": True,
            "id_solicitud": id_sol,
            "mensaje": "Solicitud creada con tasa calculada según clasificación de riesgo",
        })
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


@app.route("/api/inversiones", methods=["GET"])
def listar_inversiones():
    id_inversionista = request.args.get("id_inversionista")
    id_solicitud = request.args.get("id_solicitud")
    monto_min = request.args.get("monto_min")
    fecha_inicio = request.args.get("fecha_inicio")
    fecha_fin = request.args.get("fecha_fin")

    sql = """
        SELECT 
            f.id_financiamiento,
            f.id_solicitud,
            sp.codigo_contrato,
            sp.proposito AS proposito_prestamo,
            sp.estado AS estado_prestamo,
            sp.tasa_interes,
            f.id_inversionista,
            CONCAT(u.nombres, ' ', u.apellidos) AS nombre_inversionista,
            f.monto_invertido,
            f.porcentaje_participacion,
            f.estado AS estado_financiamiento,
            f.fecha_financiamiento,
            COALESCE(SUM(d.importe_neto), 0.00) AS total_pagos_recibidos
        FROM financiamientos f
        INNER JOIN solicitudes_prestamo sp ON f.id_solicitud = sp.id_solicitud
        INNER JOIN usuarios u ON f.id_inversionista = u.id_usuario
        LEFT JOIN distribuciones d ON f.id_financiamiento = d.id_financiamiento
        WHERE 1=1
    """
    params = []

    id_actor = id_actor_sesion()
    if id_actor is not None:
        sql += " AND f.id_inversionista = %s"
        params.append(id_actor)
    elif id_inversionista:
        sql += " AND f.id_inversionista = %s"
        params.append(id_inversionista)
    if id_solicitud:
        sql += " AND f.id_solicitud = %s"
        params.append(id_solicitud)
    if monto_min:
        sql += " AND f.monto_invertido >= %s"
        params.append(monto_min)
    if fecha_inicio:
        sql += " AND DATE(f.fecha_financiamiento) >= %s"
        params.append(fecha_inicio)
    if fecha_fin:
        sql += " AND DATE(f.fecha_financiamiento) <= %s"
        params.append(fecha_fin)

    sql += """
        GROUP BY 
            f.id_financiamiento, f.id_solicitud, sp.codigo_contrato, sp.proposito,
            sp.estado, sp.tasa_interes, f.id_inversionista, u.nombres, u.apellidos,
            f.monto_invertido, f.porcentaje_participacion, f.estado, f.fecha_financiamiento
        ORDER BY f.fecha_financiamiento DESC
    """

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            inversiones = cur.fetchall()
        return jsonify({"ok": True, "inversiones": inversiones})
    finally:
        conn.close()


@app.route("/api/financiamientos", methods=["POST"])
def registrar_financiamiento():
    if session.get("rol") != "INVERSIONISTA":
        return jsonify({"ok": False, "error": "Solo los usuarios con rol INVERSIONISTA pueden financiar solicitudes"}), 403

    data = request.get_json(silent=True) or {}
    id_solicitud = data.get("id_solicitud")
    # El inversionista de la sesión es quien invierte, sin importar lo que envíe el cliente.
    id_inversionista = session["id_usuario"]
    monto_invertido = data.get("monto_invertido")

    if not all([id_solicitud, id_inversionista, monto_invertido]):
        return jsonify({"ok": False, "error": "Solicitud, inversionista y monto son obligatorios"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Triggers validan saldo disponible, porcentaje de participación y actualizan monto_cubierto
            cur.execute(
                """
                INSERT INTO financiamientos (id_solicitud, id_inversionista, monto_invertido)
                VALUES (%s, %s, %s)
                """,
                (id_solicitud, id_inversionista, monto_invertido),
            )
            id_fin = cur.lastrowid
        return jsonify({"ok": True, "id_financiamiento": id_fin, "mensaje": "Inversión registrada exitosamente"})
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


@app.route("/api/solicitudes/<int:id_solicitud>/aprobar", methods=["POST"])
def aprobar_prestamo(id_solicitud):
    if session.get("rol") != "ADMIN":
        return jsonify({"ok": False, "error": "Solo el administrador puede aprobar préstamos"}), 403

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.callproc("sp_aprobar_prestamo", (id_solicitud,))
        return jsonify({
            "ok": True,
            "mensaje": "Préstamo aprobado, saldos transferidos y cronograma de cuotas generado",
        })
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


# ==============================================================================
# 4. PAGOS DE CUOTAS, HISTORIAL DE PAGOS REALIZADOS Y RECIBIDOS
# ==============================================================================
@app.route("/api/solicitudes/<int:id_solicitud>/pagar", methods=["POST"])
def pagar_cuotas(id_solicitud):
    data = request.get_json(silent=True) or {}
    monto_pago = data.get("monto_pago")

    if not monto_pago or float(monto_pago) <= 0:
        return jsonify({"ok": False, "error": "Debe indicar un monto de pago mayor a 0"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id_solicitante FROM solicitudes_prestamo WHERE id_solicitud = %s",
                (id_solicitud,),
            )
            solicitud = cur.fetchone()
            if not solicitud:
                return jsonify({"ok": False, "error": "Solicitud no encontrada"}), 404
            if session.get("rol") != "ADMIN" and solicitud["id_solicitante"] != session["id_usuario"]:
                return jsonify({
                    "ok": False,
                    "error": "Solo el solicitante dueño del préstamo puede pagar sus cuotas",
                }), 403

            cur.callproc("sp_pagar_cuotas", (id_solicitud, monto_pago))
        return jsonify({
            "ok": True,
            "mensaje": "Pago aplicado a cuotas y distribuido proporcionalmente a los inversionistas",
        })
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


@app.route("/api/pagos/realizados", methods=["GET"])
def listar_pagos_realizados():
    id_solicitud = request.args.get("id_solicitud")
    id_solicitante = request.args.get("id_solicitante")
    monto_min = request.args.get("monto_min")
    fecha_inicio = request.args.get("fecha_inicio")
    fecha_fin = request.args.get("fecha_fin")

    sql = """
        SELECT 
            t.id_transaccion,
            t.id_solicitud,
            sp.codigo_contrato,
            t.id_usuario AS id_solicitante,
            CONCAT(u.nombres, ' ', u.apellidos) AS nombre_solicitante,
            t.monto AS monto_pagado,
            t.concepto,
            t.fecha AS fecha_pago,
            GROUP_CONCAT(
                CONCAT('Cuota #', c.numero_cuota, ' ($', dpc.monto_aplicado, ')')
                ORDER BY c.numero_cuota ASC SEPARATOR ', '
            ) AS cuotas_cubiertas
        FROM transacciones t
        INNER JOIN solicitudes_prestamo sp ON t.id_solicitud = sp.id_solicitud
        INNER JOIN usuarios u ON t.id_usuario = u.id_usuario
        LEFT JOIN detalle_pago_cuotas dpc ON t.id_transaccion = dpc.id_transaccion
        LEFT JOIN cuotas c ON dpc.id_cuota = c.id_cuota
        WHERE t.tipo_operacion = 'PAGO_CUOTA'
    """
    params = []

    id_actor = id_actor_sesion()
    if id_actor is not None:
        sql += " AND t.id_usuario = %s"
        params.append(id_actor)
    elif id_solicitante:
        sql += " AND t.id_usuario = %s"
        params.append(id_solicitante)
    if id_solicitud:
        sql += " AND t.id_solicitud = %s"
        params.append(id_solicitud)
    if monto_min:
        sql += " AND t.monto >= %s"
        params.append(monto_min)
    if fecha_inicio:
        sql += " AND DATE(t.fecha) >= %s"
        params.append(fecha_inicio)
    if fecha_fin:
        sql += " AND DATE(t.fecha) <= %s"
        params.append(fecha_fin)

    sql += """
        GROUP BY t.id_transaccion, t.id_solicitud, sp.codigo_contrato, t.id_usuario,
                 u.nombres, u.apellidos, t.monto, t.concepto, t.fecha
        ORDER BY t.fecha DESC
    """

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            pagos = cur.fetchall()
        return jsonify({"ok": True, "pagos": pagos})
    finally:
        conn.close()


@app.route("/api/pagos/recibidos", methods=["GET"])
def listar_pagos_recibidos():
    id_inversionista = request.args.get("id_inversionista")
    id_financiamiento = request.args.get("id_financiamiento")
    id_solicitud = request.args.get("id_solicitud")
    monto_min = request.args.get("monto_min")
    fecha_inicio = request.args.get("fecha_inicio")
    fecha_fin = request.args.get("fecha_fin")

    sql = """
        SELECT 
            d.id_distribucion,
            d.id_transaccion,
            d.id_financiamiento,
            f.id_solicitud,
            sp.codigo_contrato,
            f.id_inversionista,
            CONCAT(u.nombres, ' ', u.apellidos) AS nombre_inversionista,
            d.importe_bruto,
            d.descuento_comision,
            d.importe_neto,
            d.fecha_distribucion
        FROM distribuciones d
        INNER JOIN financiamientos f ON d.id_financiamiento = f.id_financiamiento
        INNER JOIN solicitudes_prestamo sp ON f.id_solicitud = sp.id_solicitud
        INNER JOIN usuarios u ON f.id_inversionista = u.id_usuario
        WHERE 1=1
    """
    params = []

    id_actor = id_actor_sesion()
    if id_actor is not None:
        sql += " AND f.id_inversionista = %s"
        params.append(id_actor)
    elif id_inversionista:
        sql += " AND f.id_inversionista = %s"
        params.append(id_inversionista)
    if id_financiamiento:
        sql += " AND d.id_financiamiento = %s"
        params.append(id_financiamiento)
    if id_solicitud:
        sql += " AND f.id_solicitud = %s"
        params.append(id_solicitud)
    if monto_min:
        sql += " AND d.importe_neto >= %s"
        params.append(monto_min)
    if fecha_inicio:
        sql += " AND DATE(d.fecha_distribucion) >= %s"
        params.append(fecha_inicio)
    if fecha_fin:
        sql += " AND DATE(d.fecha_distribucion) <= %s"
        params.append(fecha_fin)

    sql += " ORDER BY d.fecha_distribucion DESC"

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            distribuciones = cur.fetchall()
        return jsonify({"ok": True, "distribuciones": distribuciones})
    finally:
        conn.close()


# ==============================================================================
# 5. VISTA DE REPORTES Y DESCARGA DE LOS 3 FORMATOS PDF
# ==============================================================================
@app.route("/api/reportes/datos", methods=["GET"])
def consultar_datos_reportes():
    categoria = request.args.get("categoria")
    monto_min = request.args.get("monto_min")
    fecha_inicio = request.args.get("fecha_inicio")
    fecha_fin = request.args.get("fecha_fin")
    id_actor = request.args.get("id_actor")

    sql = "SELECT * FROM vw_reportes_plataforma WHERE 1=1"
    params = []

    # El parámetro id_actor del cliente solo lo usa el administrador.
    actor = id_actor_sesion()
    if actor is not None:
        sql += " AND id_actor = %s"
        params.append(actor)
    elif id_actor:
        sql += " AND id_actor = %s"
        params.append(id_actor)
    if categoria and categoria != "TODOS":
        sql += " AND categoria_reporte = %s"
        params.append(categoria)
    if monto_min:
        sql += " AND monto_transaccion >= %s"
        params.append(monto_min)
    if fecha_inicio:
        sql += " AND fecha_dia >= %s"
        params.append(fecha_inicio)
    if fecha_fin:
        sql += " AND fecha_dia <= %s"
        params.append(fecha_fin)

    sql += " ORDER BY fecha_operacion DESC"

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            registros = cur.fetchall()
        return jsonify({"ok": True, "registros": registros})
    finally:
        conn.close()


# PDF 1: Préstamo completo con sus inversionistas y cronograma
@app.route("/api/pdf/prestamo/<int:id_solicitud>", methods=["GET"])
def descargar_pdf_prestamo(id_solicitud):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT sp.*, CONCAT(u.nombres, ' ', u.apellidos) AS nombre_solicitante, u.clasificacion_riesgo
                FROM solicitudes_prestamo sp
                INNER JOIN usuarios u ON sp.id_solicitante = u.id_usuario
                WHERE sp.id_solicitud = %s
                """,
                (id_solicitud,),
            )
            solicitud = cur.fetchone()
            if not solicitud:
                return jsonify({"ok": False, "error": "Solicitud no encontrada"}), 404

            id_actor = id_actor_sesion()
            if id_actor is not None:
                cur.execute(
                    """SELECT 1 FROM financiamientos
                       WHERE id_solicitud = %s AND id_inversionista = %s LIMIT 1""",
                    (id_solicitud, id_actor),
                )
                if solicitud["id_solicitante"] != id_actor and not cur.fetchone():
                    return sin_acceso("Solo puedes descargar tus préstamos o los que hayas financiado")

            cur.execute(
                """
                SELECT f.*, CONCAT(u.nombres, ' ', u.apellidos) AS nombre_inversionista
                FROM financiamientos f
                INNER JOIN usuarios u ON f.id_inversionista = u.id_usuario
                WHERE f.id_solicitud = %s
                ORDER BY f.fecha_financiamiento ASC
                """,
                (id_solicitud,),
            )
            inversionistas = cur.fetchall()

            cur.execute(
                "SELECT * FROM cuotas WHERE id_solicitud = %s ORDER BY numero_cuota ASC",
                (id_solicitud,),
            )
            cuotas = cur.fetchall()

        pdf_buffer = generar_pdf_prestamo_completo(solicitud, inversionistas, cuotas)
        return send_file(
            pdf_buffer,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"prestamo_{id_solicitud}_completo.pdf",
        )
    finally:
        conn.close()


# PDF 2: Comprobante individual de movimiento o pago
@app.route("/api/pdf/comprobante/<int:id_transaccion>", methods=["GET"])
def descargar_pdf_comprobante(id_transaccion):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM vw_historial_movimientos_billetera WHERE id_transaccion = %s LIMIT 1",
                (id_transaccion,),
            )
            movimiento = cur.fetchone()

        if not movimiento:
            return jsonify({"ok": False, "error": "Movimiento o comprobante no encontrado"}), 404

        id_actor = id_actor_sesion()
        if id_actor is not None and movimiento["id_usuario"] != id_actor:
            return sin_acceso("Solo puedes descargar tus propios comprobantes")

        pdf_buffer = generar_pdf_comprobante(movimiento)
        return send_file(
            pdf_buffer,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"comprobante_tx_{id_transaccion}.pdf",
        )
    finally:
        conn.close()


# PDF 3: Resumen filtrado de pagos, inversiones, comisiones y préstamos
@app.route("/api/pdf/resumen", methods=["GET"])
def descargar_pdf_resumen():
    categoria = request.args.get("categoria", "TODOS")
    monto_min = request.args.get("monto_min")
    fecha_inicio = request.args.get("fecha_inicio")
    fecha_fin = request.args.get("fecha_fin")

    sql = "SELECT * FROM vw_reportes_plataforma WHERE 1=1"
    params = []
    etiquetas = [f"Categoría: {categoria}"]

    actor = id_actor_sesion()
    if actor is not None:
        sql += " AND id_actor = %s"
        params.append(actor)
        etiquetas.append(f"Solo mis operaciones")

    if categoria and categoria != "TODOS":
        sql += " AND categoria_reporte = %s"
        params.append(categoria)
    else:
        sql += " AND categoria_reporte IN ('PRESTAMO', 'INVERSION', 'PAGO_SOLICITANTE', 'DISTRIBUCION_Y_COMISION')"

    if monto_min:
        sql += " AND monto_transaccion >= %s"
        params.append(monto_min)
        etiquetas.append(f"Monto >= ${monto_min}")
    if fecha_inicio:
        sql += " AND fecha_dia >= %s"
        params.append(fecha_inicio)
        etiquetas.append(f"Desde: {fecha_inicio}")
    if fecha_fin:
        sql += " AND fecha_dia <= %s"
        params.append(fecha_fin)
        etiquetas.append(f"Hasta: {fecha_fin}")

    sql += " ORDER BY fecha_operacion DESC"

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            registros = cur.fetchall()

        pdf_buffer = generar_pdf_resumen_plataforma(registros, " | ".join(etiquetas))
        return send_file(
            pdf_buffer,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=f"resumen_{categoria.lower()}.pdf",
        )
    finally:
        conn.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)