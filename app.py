import os
import re
import secrets
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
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
app.json.ensure_ascii = False
_cors_origins = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5000,http://127.0.0.1:5000").split(",")
    if o.strip()
]
CORS(app, supports_credentials=True, origins=_cors_origins)

# Clave para firmar la cookie de sesión. En producción definir SECRET_KEY en el entorno.
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    # Los documentos KYC se guardan fuera de /static: solo se sirven por API.
    KYC_UPLOAD_FOLDER=os.getenv(
        "KYC_UPLOAD_FOLDER",
        os.path.join(os.path.abspath(os.path.dirname(__file__)), "uploads", "verificaciones"),
    ),
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
)

_AUTH_ATTEMPTS = defaultdict(list)


def _rate_limit_auth(clave, max_intentos=15, ventana_seg=60):
    ahora = time.monotonic()
    recientes = [t for t in _AUTH_ATTEMPTS[clave] if ahora - t < ventana_seg]
    if len(recientes) >= max_intentos:
        _AUTH_ATTEMPTS[clave] = recientes
        return False
    recientes.append(ahora)
    _AUTH_ATTEMPTS[clave] = recientes
    return True


def _parse_monto_positivo(valor):
    try:
        monto = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not monto.is_finite() or monto <= 0:
        return None
    return monto


def _parse_limit(default=500, maximo=2000):
    raw = request.args.get("limit")
    if raw is None or raw == "":
        return default
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return default
    return max(1, min(val, maximo))


def _kyc_aprobado(cur, id_usuario):
    cur.execute(
        "SELECT estado_verificacion FROM verificaciones WHERE id_usuario = %s LIMIT 1",
        (id_usuario,),
    )
    fila = cur.fetchone()
    return bool(fila and fila["estado_verificacion"] == "APROBADA")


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




@app.route("/api/solicitudes/<int:id_solicitud>", methods=["DELETE"])
def cancelar_solicitud(id_solicitud):
    """Cancelar una solicitud de préstamo (solo el solicitante)"""
    rol = session.get("rol")
    id_usuario = session.get("id_usuario")

    if rol != "SOLICITANTE":
        return jsonify({"ok": False, "error": "Solo los solicitantes pueden cancelar solicitudes"}), 403

    conn = get_connection()
    try:
        conn.begin()
        try:
            with conn.cursor() as cur:
                # Verificar que la solicitud pertenece al usuario y bloquear fila
                cur.execute(
                    "SELECT id_solicitante, estado FROM solicitudes_prestamo WHERE id_solicitud = %s FOR UPDATE",
                    (id_solicitud,),
                )
                row = cur.fetchone()
                if not row:
                    conn.rollback()
                    return jsonify({"ok": False, "error": "Solicitud no encontrada"}), 404
                if row["id_solicitante"] != id_usuario:
                    conn.rollback()
                    return jsonify({"ok": False, "error": "No puedes cancelar solicitudes de otros usuarios"}), 403
                if row["estado"] not in ("PENDIENTE", "EN_FINANCIAMIENTO"):
                    conn.rollback()
                    return jsonify({
                        "ok": False,
                        "error": f"No se puede cancelar una solicitud en estado {row['estado']}. Solo se permiten solicitudes PENDIENTE o EN_FINANCIAMIENTO",
                    }), 400

                # Reembolsar a inversionistas que ya hayan tenido débito FINANCIAMIENTO en esta solicitud
                cur.execute(
                    """
                    SELECT id_usuario, COALESCE(SUM(monto), 0) AS total_debitado
                    FROM transacciones
                    WHERE id_solicitud = %s AND tipo_operacion = 'FINANCIAMIENTO'
                    GROUP BY id_usuario
                    """,
                    (id_solicitud,),
                )
                for deb in cur.fetchall():
                    if deb["total_debitado"] and deb["total_debitado"] > 0:
                        cur.execute(
                            """
                            INSERT INTO transacciones (id_usuario, id_solicitud, tipo_operacion, monto, concepto)
                            VALUES (%s, %s, 'RECARGA_BILLETERA', %s, %s)
                            """,
                            (
                                deb["id_usuario"],
                                id_solicitud,
                                deb["total_debitado"],
                                f"Reembolso por cancelación de solicitud #{id_solicitud}",
                            ),
                        )

                # Liberar financiamientos comprometidos si la solicitud estaba en financiamiento
                cur.execute(
                    "UPDATE financiamientos SET estado = 'CANCELADO_SIN_SALDO' WHERE id_solicitud = %s AND estado = 'COMPROMETIDO'",
                    (id_solicitud,),
                )
                # Cancelar la solicitud - ponerla en estado CANCELADO
                cur.execute(
                    "UPDATE solicitudes_prestamo SET estado = 'CANCELADO', monto_cubierto = 0.00 WHERE id_solicitud = %s",
                    (id_solicitud,),
                )
            conn.commit()
            return jsonify({"ok": True, "mensaje": "Solicitud cancelada exitosamente"})
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()

@app.errorhandler(413)
def manejador_archivo_demasiado_grande(err):
    return jsonify({"ok": False, "error": "Los archivos son demasiado grandes (máx. 8 MB por imagen)"}), 413


# ==============================================================================
# 0. AUTENTICACIÓN (LOGIN, LOGOUT Y SESIÓN)
# ==============================================================================
@app.route("/api/login", methods=["POST"])
def iniciar_sesion():
    if not _rate_limit_auth(f"login:{request.remote_addr}"):
        return jsonify({"ok": False, "error": "Demasiados intentos. Espera un minuto."}), 429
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
    if not _rate_limit_auth(f"registro:{request.remote_addr}"):
        return jsonify({"ok": False, "error": "Demasiados intentos de registro. Espera un minuto."}), 429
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
# 0.5 VERIFICACIÓN DE IDENTIDAD (KYC)
# ==============================================================================
CAMPOS_KYC = ("documento", "domicilio", "biometrico")
EXTENSIONES_KYC = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
TAMANO_MAX_KYC = 8 * 1024 * 1024


def _raiz_kyc():
    return Path(app.config["KYC_UPLOAD_FOLDER"]).resolve()


def _ruta_absoluta_kyc(relativa):
    """Resuelve una ruta de la BD y comprueba que siga dentro de la carpeta KYC."""
    if not relativa:
        return None
    raiz = _raiz_kyc()
    ruta = (raiz / relativa).resolve()
    try:
        ruta.relative_to(raiz)
    except ValueError:
        return None
    return ruta


def _validar_imagen_kyc(archivo):
    """Valida extensión, firma de imagen y tamaño antes de tocar el disco."""
    if archivo is None or not archivo.filename:
        raise ValueError("Debes seleccionar los tres documentos")

    extension = Path(archivo.filename).suffix.lower()
    if extension not in EXTENSIONES_KYC:
        raise ValueError("Formato no admitido. Usa imágenes JPG, PNG o WEBP")

    cabecera = archivo.stream.read(12)
    archivo.stream.seek(0)
    if extension in (".jpg", ".jpeg"):
        valida = cabecera[:3] == b"\xff\xd8\xff"
    elif extension == ".png":
        valida = cabecera.startswith(b"\x89PNG\r\n\x1a\n")
    else:
        valida = cabecera[:4] == b"RIFF" and cabecera[8:12] == b"WEBP"
    if not valida:
        raise ValueError("Uno de los archivos no es una imagen válida")

    archivo.stream.seek(0, os.SEEK_END)
    tamano = archivo.stream.tell()
    archivo.stream.seek(0)
    if tamano == 0 or tamano > TAMANO_MAX_KYC:
        raise ValueError("Cada imagen debe pesar menos de 8 MB")
    return extension


def _documento_kyc_disponible(relativa):
    ruta = _ruta_absoluta_kyc(relativa)
    return bool(ruta and ruta.is_file())


def _verificacion_publica(fila):
    if not fila:
        return None
    datos = dict(fila)
    datos["documentos"] = {
        campo: _documento_kyc_disponible(datos.get(f"img_{campo}")) for campo in CAMPOS_KYC
    }
    for campo in CAMPOS_KYC:
        datos.pop(f"img_{campo}", None)
    return datos


def _obtener_verificacion(id_usuario, id_verificacion=None):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            where = "id_usuario = %s" if id_verificacion is None else "id_verificacion = %s"
            identificador = id_usuario if id_verificacion is None else id_verificacion
            cur.execute(
                f"""
                SELECT id_verificacion, id_usuario, estado_verificacion,
                       fecha_verificacion, numero_cedula, nacionalidad, direccion,
                       img_documento, img_domicilio, img_biometrico
                FROM verificaciones WHERE {where}
                """,
                (identificador,),
            )
            return cur.fetchone()
    finally:
        conn.close()


@app.route("/api/verificacion", methods=["GET"])
def consultar_verificacion():
    fila = _obtener_verificacion(session["id_usuario"])
    return jsonify({"ok": True, "verificacion": _verificacion_publica(fila)})


@app.route("/api/verificacion/documentos", methods=["POST"])
def subir_documentos_verificacion():
    id_usuario = session["id_usuario"]
    actual = _obtener_verificacion(id_usuario)
    if not actual:
        return jsonify({"ok": False, "error": "No hay un expediente de verificación para este usuario"}), 404
    if actual["estado_verificacion"] == "APROBADA":
        return jsonify({"ok": False, "error": "Tu identidad ya fue verificada"}), 409

    try:
        extensiones = {campo: _validar_imagen_kyc(request.files.get(campo)) for campo in CAMPOS_KYC}
    except ValueError as err:
        return jsonify({"ok": False, "error": str(err)}), 400

    destino_dir = _raiz_kyc() / str(id_usuario)
    destino_dir.mkdir(parents=True, exist_ok=True)
    temporales = []

    try:
        for campo in CAMPOS_KYC:
            temporal = destino_dir / f".{campo}.tmp"
            request.files[campo].save(temporal)
            temporales.append(temporal)

        rutas = tuple(
            str(Path(str(id_usuario)) / f"{campo}{extensiones[campo]}") for campo in CAMPOS_KYC
        )
        conn = get_connection()
        try:
            conn.begin()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE verificaciones
                        SET estado_verificacion = 'PENDIENTE', fecha_verificacion = NULL,
                            img_documento = %s, img_domicilio = %s, img_biometrico = %s
                        WHERE id_usuario = %s
                        """,
                        (*rutas, id_usuario),
                    )
                    if cur.rowcount == 0:
                        conn.rollback()
                        return jsonify({"ok": False, "error": "No se encontró el expediente"}), 404
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        finally:
            conn.close()

        for campo, temporal in zip(CAMPOS_KYC, temporales):
            os.replace(temporal, destino_dir / f"{campo}{extensiones[campo]}")
    finally:
        for temporal in temporales:
            if temporal.exists():
                temporal.unlink()

    return jsonify({
        "ok": True,
        "mensaje": "Documentos enviados. Un administrador debe revisarlos.",
        "verificacion": _verificacion_publica(_obtener_verificacion(id_usuario)),
    })


@app.route("/api/verificaciones/pendientes", methods=["GET"])
def listar_verificaciones_para_revision():
    if session.get("rol") != "ADMIN":
        return sin_acceso("Solo un administrador puede revisar verificaciones")

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT v.id_verificacion, v.id_usuario, u.username,
                       CONCAT(u.nombres, ' ', u.apellidos) AS nombre_completo,
                       u.rol, v.estado_verificacion, v.fecha_verificacion,
                       v.numero_cedula, v.nacionalidad, v.direccion,
                       v.img_documento, v.img_domicilio, v.img_biometrico
                FROM verificaciones v
                JOIN usuarios u ON u.id_usuario = v.id_usuario
                WHERE v.estado_verificacion IN ('PENDIENTE', 'RECHAZADA')
                ORDER BY FIELD(v.estado_verificacion, 'PENDIENTE', 'RECHAZADA'), v.id_verificacion
                """
            )
            verificaciones = []
            for fila in cur.fetchall():
                item = dict(fila)
                for campo in CAMPOS_KYC:
                    item[f"tiene_{campo}"] = 1 if _documento_kyc_disponible(item.pop(f"img_{campo}", None)) else 0
                verificaciones.append(item)
    finally:
        conn.close()
    return jsonify({"ok": True, "verificaciones": verificaciones})


@app.route("/api/verificacion/<int:id_verificacion>/documento/<string:tipo>", methods=["GET"])
def ver_documento_verificacion(id_verificacion, tipo):
    if tipo not in CAMPOS_KYC:
        return jsonify({"ok": False, "error": "Documento no válido"}), 404

    fila = _obtener_verificacion(session["id_usuario"], id_verificacion)
    if not fila:
        return jsonify({"ok": False, "error": "Verificación no encontrada"}), 404
    if session.get("rol") != "ADMIN" and fila["id_usuario"] != session["id_usuario"]:
        return sin_acceso("No puedes ver los documentos de otro usuario")

    relativa = fila[f"img_{tipo}"]
    ruta = _ruta_absoluta_kyc(relativa)
    if not ruta or not ruta.is_file():
        return jsonify({"ok": False, "error": "El documento aún no fue cargado"}), 404
    return send_file(ruta, mimetype=EXTENSIONES_KYC[ruta.suffix.lower()])


@app.route("/api/verificacion/<int:id_verificacion>/<string:accion>", methods=["POST"])
def resolver_verificacion(id_verificacion, accion):
    if session.get("rol") != "ADMIN":
        return sin_acceso("Solo un administrador puede revisar verificaciones")
    if accion not in ("aprobar", "rechazar"):
        return jsonify({"ok": False, "error": "Acción no válida"}), 404

    estado = "APROBADA" if accion == "aprobar" else "RECHAZADA"
    fila = _obtener_verificacion(session["id_usuario"], id_verificacion)
    if not fila:
        return jsonify({"ok": False, "error": "Verificación no encontrada"}), 404
    if estado == "APROBADA" and not all(fila[f"img_{campo}"] for campo in CAMPOS_KYC):
        return jsonify({"ok": False, "error": "El usuario aún no cargó los tres documentos"}), 400

    conn = get_connection()
    try:
        conn.begin()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE verificaciones
                    SET estado_verificacion = %s, fecha_verificacion = NOW()
                    WHERE id_verificacion = %s
                    """,
                    (estado, id_verificacion),
                )
                if cur.rowcount == 0:
                    conn.rollback()
                    return jsonify({"ok": False, "error": "Verificación no encontrada"}), 404
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()

    return jsonify({
        "ok": True,
        "mensaje": "Identidad aprobada" if estado == "APROBADA" else "Verificación rechazada",
        "estado_verificacion": estado,
    })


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
    # Nadie (ni ADMIN) puede consultar métodos de pago de otro usuario.
    if id_usuario != session["id_usuario"]:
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


@app.route("/api/usuarios/<int:id_usuario>/metodos-pago", methods=["POST"])
def crear_metodo_usuario(id_usuario):
    # Nadie (ni ADMIN) puede gestionar métodos de pago de otro usuario.
    if id_usuario != session["id_usuario"]:
        return jsonify({"ok": False, "error": "Solo puedes registrar métodos para tu propia cuenta"}), 403

    data = request.get_json(silent=True) or {}
    raw_metodo = data.get("id_metodo_plataforma")
    try:
        id_metodo_plataforma = int(raw_metodo)
    except (TypeError, ValueError):
        id_metodo_plataforma = 0
    detalles = (data.get("detalles") or "").strip()
    token_pago = (data.get("token_pago") or "").strip() or None
    token_cobro = (data.get("token_cobro") or "").strip() or None
    es_principal = bool(data.get("es_principal"))

    if id_metodo_plataforma <= 0:
        return jsonify({"ok": False, "error": "El método de plataforma es obligatorio"}), 400
    if not detalles or len(detalles) > 255:
        return jsonify({"ok": False, "error": "Los detalles del método son obligatorios (máx. 255 caracteres)"}), 400
    if (token_pago and len(token_pago) > 150) or (token_cobro and len(token_cobro) > 150):
        return jsonify({"ok": False, "error": "Los tokens no pueden exceder 150 caracteres"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Verificar que el método de plataforma existe y está activo
            cur.execute(
                "SELECT id_metodo_plataforma FROM metodos_plataforma WHERE id_metodo_plataforma = %s AND activo = TRUE",
                (id_metodo_plataforma,),
            )
            if not cur.fetchone():
                return jsonify({"ok": False, "error": "Método de plataforma no válido o inactivo"}), 400

            # Si se marca como principal, desmarcar los demás de forma atómica
            conn.begin()
            try:
                if es_principal:
                    cur.execute(
                        "UPDATE metodos_pago_usuario SET es_principal = FALSE WHERE id_usuario = %s",
                        (id_usuario,),
                    )

                cur.execute(
                    """
                    INSERT INTO metodos_pago_usuario (id_usuario, id_metodo_plataforma, token_pago, token_cobro, es_principal, detalles)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (id_usuario, id_metodo_plataforma, token_pago, token_cobro, es_principal, detalles),
                )
                id_metodo_usuario = cur.lastrowid
                conn.commit()
            except Exception:
                conn.rollback()
                raise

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
                WHERE mpu.id_metodo_usuario = %s
                """,
                (id_metodo_usuario,),
            )
            metodo_creado = cur.fetchone()
        return jsonify({
            "ok": True,
            "id_metodo_usuario": id_metodo_usuario,
            "metodo": metodo_creado,
            "mensaje": "Método de pago registrado correctamente",
        }), 201
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


@app.route("/api/usuarios/<int:id_usuario>/metodos-pago/<int:id_metodo_usuario>", methods=["DELETE"])
def eliminar_metodo_usuario(id_usuario, id_metodo_usuario):
    # Nadie (ni ADMIN) puede gestionar métodos de pago de otro usuario.
    if id_usuario != session["id_usuario"]:
        return jsonify({"ok": False, "error": "Solo puedes eliminar tus propios métodos de pago"}), 403

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Verificar que el método pertenece al usuario
            cur.execute(
                "SELECT id_metodo_usuario FROM metodos_pago_usuario WHERE id_metodo_usuario = %s AND id_usuario = %s",
                (id_metodo_usuario, id_usuario),
            )
            if not cur.fetchone():
                return jsonify({"ok": False, "error": "Método de pago no encontrado"}), 404

            # Verificar si tiene transacciones asociadas
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM transacciones WHERE id_metodo_usuario = %s",
                (id_metodo_usuario,),
            )
            if cur.fetchone()["cnt"] > 0:
                return jsonify({"ok": False, "error": "No se puede eliminar: el método tiene transacciones asociadas"}), 400

            cur.execute(
                "DELETE FROM metodos_pago_usuario WHERE id_metodo_usuario = %s AND id_usuario = %s",
                (id_metodo_usuario, id_usuario),
            )
        return jsonify({"ok": True, "mensaje": "Método de pago eliminado correctamente"})
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


@app.route("/api/usuarios/<int:id_usuario>/metodos-pago/<int:id_metodo_usuario>", methods=["PUT"])
def actualizar_metodo_usuario(id_usuario, id_metodo_usuario):
    # Nadie (ni ADMIN) puede gestionar métodos de pago de otro usuario.
    if id_usuario != session["id_usuario"]:
        return jsonify({"ok": False, "error": "Solo puedes modificar tus propios métodos de pago"}), 403

    data = request.get_json(silent=True) or {}
    id_metodo_plataforma = data.get("id_metodo_plataforma")
    detalles = (data.get("detalles") or "").strip()
    token_pago = (data.get("token_pago") or "").strip() or None
    token_cobro = (data.get("token_cobro") or "").strip() or None
    es_principal = bool(data.get("es_principal"))

    if not id_metodo_plataforma:
        return jsonify({"ok": False, "error": "El método de plataforma es obligatorio"}), 400
    if not detalles:
        return jsonify({"ok": False, "error": "Los detalles del método son obligatorios"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Verificar que el método pertenece al usuario
            cur.execute(
                "SELECT id_metodo_usuario FROM metodos_pago_usuario WHERE id_metodo_usuario = %s AND id_usuario = %s",
                (id_metodo_usuario, id_usuario),
            )
            if not cur.fetchone():
                return jsonify({"ok": False, "error": "Método de pago no encontrado"}), 404

            # Verificar que el método de plataforma existe y está activo
            cur.execute(
                "SELECT id_metodo_plataforma FROM metodos_plataforma WHERE id_metodo_plataforma = %s AND activo = TRUE",
                (id_metodo_plataforma,),
            )
            if not cur.fetchone():
                return jsonify({"ok": False, "error": "Método de plataforma no válido o inactivo"}), 400

            # Si se marca como principal, desmarcar los demás de forma atómica
            conn.begin()
            try:
                if es_principal:
                    cur.execute(
                        "UPDATE metodos_pago_usuario SET es_principal = FALSE WHERE id_usuario = %s",
                        (id_usuario,),
                    )

                cur.execute(
                    """
                    UPDATE metodos_pago_usuario
                    SET id_metodo_plataforma = %s, token_pago = %s, token_cobro = %s, es_principal = %s, detalles = %s
                    WHERE id_metodo_usuario = %s AND id_usuario = %s
                    """,
                    (id_metodo_plataforma, token_pago, token_cobro, es_principal, detalles, id_metodo_usuario, id_usuario),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return jsonify({"ok": True, "mensaje": "Método de pago actualizado correctamente"})
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


@app.route("/api/metodos-plataforma", methods=["GET"])
def listar_metodos_plataforma():
    """Catálogo de métodos de pago soportados por la plataforma (público para usuarios autenticados)."""
    if "id_usuario" not in session:
        return jsonify({"ok": False, "error": "Sesión requerida"}), 401

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id_metodo_plataforma, nombre, tipo
                FROM metodos_plataforma
                WHERE activo = TRUE
                ORDER BY nombre
                """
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
    # Nadie puede recargar la billetera de otro usuario, ni siquiera un ADMIN.
    id_usuario_solicitado = data.get("id_usuario")
    if id_usuario_solicitado is not None:
        try:
            id_usuario_solicitado = int(id_usuario_solicitado)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Usuario no válido"}), 400
        if id_usuario_solicitado != session["id_usuario"]:
            return sin_acceso("Solo puedes recargar tu propia billetera")
    id_usuario = session["id_usuario"]
    monto_val = _parse_monto_positivo(data.get("monto"))
    id_metodo_usuario = data.get("id_metodo_usuario") or None
    concepto = (data.get("concepto") or "Recarga de saldo a billetera digital")[:255]

    if not id_usuario or monto_val is None:
        return jsonify({"ok": False, "error": "Usuario y monto numérico mayor a 0 son obligatorios"}), 400

    # Validar que el método de pago pertenece al usuario (si se proporciona)
    if id_metodo_usuario is not None:
        try:
            id_metodo_usuario = int(id_metodo_usuario)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Método de pago no válido"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if session.get("rol") != "ADMIN" and not _kyc_aprobado(cur, id_usuario):
                return sin_acceso("Tu verificación KYC debe estar aprobada para recargar saldo")

            if id_metodo_usuario is not None:
                # Verificar propiedad del método de pago
                cur.execute(
                    "SELECT id_metodo_usuario FROM metodos_pago_usuario WHERE id_metodo_usuario = %s AND id_usuario = %s",
                    (id_metodo_usuario, id_usuario),
                )
                if not cur.fetchone():
                    return jsonify({"ok": False, "error": "El método de pago no pertenece a tu cuenta"}), 403

            # El trigger trg_transacciones_after_insert actualiza saldo y registra movimiento
            cur.execute(
                """
                INSERT INTO transacciones (id_usuario, id_metodo_usuario, tipo_operacion, monto, concepto)
                VALUES (%s, %s, 'RECARGA_BILLETERA', %s, %s)
                """,
                (id_usuario, id_metodo_usuario, monto_val, concepto),
            )
            id_tx = cur.lastrowid
        return jsonify({"ok": True, "id_transaccion": id_tx, "mensaje": "Saldo recargado correctamente"})
    except pymysql.MySQLError as e:
        return manejar_error_sql(e)
    finally:
        conn.close()


@app.route("/api/billetera/retirar", methods=["POST"])
def retirar_billetera():
    data = request.get_json(silent=True) or {}
    # Nadie puede retirar de la billetera de otro usuario, ni siquiera un ADMIN.
    id_usuario_solicitado = data.get("id_usuario")
    if id_usuario_solicitado is not None:
        try:
            id_usuario_solicitado = int(id_usuario_solicitado)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Usuario no válido"}), 400
        if id_usuario_solicitado != session["id_usuario"]:
            return sin_acceso("Solo puedes retirar de tu propia billetera")

    id_usuario = session["id_usuario"]
    monto_val = _parse_monto_positivo(data.get("monto"))
    id_metodo_usuario = data.get("id_metodo_usuario") or None
    concepto = (data.get("concepto") or "Retiro de saldo de billetera digital")[:255]

    if not id_usuario or monto_val is None:
        return jsonify({"ok": False, "error": "Usuario y monto numérico mayor a 0 son obligatorios"}), 400

    # Validar que el método de pago pertenece al usuario (si se proporciona)
    if id_metodo_usuario is not None:
        try:
            id_metodo_usuario = int(id_metodo_usuario)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Método de pago no válido"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if session.get("rol") != "ADMIN" and not _kyc_aprobado(cur, id_usuario):
                return sin_acceso("Tu verificación KYC debe estar aprobada para retirar saldo")

            if id_metodo_usuario is not None:
                cur.execute(
                    "SELECT id_metodo_usuario FROM metodos_pago_usuario WHERE id_metodo_usuario = %s AND id_usuario = %s",
                    (id_metodo_usuario, id_usuario),
                )
                if not cur.fetchone():
                    return jsonify({"ok": False, "error": "El método de pago no pertenece a tu cuenta"}), 403

            # El trigger trg_transacciones_after_insert clasifica RETIRO_BILLETERA como SALIDA,
            # valida saldo suficiente, descuenta en billeteras y registra en movimientos_billetera.
            cur.execute(
                """
                INSERT INTO transacciones (id_usuario, id_metodo_usuario, tipo_operacion, monto, concepto)
                VALUES (%s, %s, 'RETIRO_BILLETERA', %s, %s)
                """,
                (id_usuario, id_metodo_usuario, monto_val, concepto),
            )
            id_tx = cur.lastrowid
        return jsonify({"ok": True, "id_transaccion": id_tx, "mensaje": "Saldo retirado correctamente"})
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

    sql += " ORDER BY fecha_movimiento DESC, id_movimiento DESC LIMIT %s"
    params.append(_parse_limit())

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
    rol = session.get("rol")
    id_usuario = session.get("id_usuario")

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if rol == "SOLICITANTE":
                # El solicitante solo ve sus propias solicitudes
                cur.execute("""
                    SELECT sp.id_solicitud, sp.estado, sp.monto_solicitado, sp.proposito,
                           CONCAT(u.nombres, " ", u.apellidos) AS nombre_solicitante,
                           u.clasificacion_riesgo
                    FROM solicitudes_prestamo sp
                    INNER JOIN usuarios u ON sp.id_solicitante = u.id_usuario
                    WHERE sp.id_solicitante = %s
                    ORDER BY sp.fecha_solicitud DESC
                """, (id_usuario,))
            elif rol == "INVERSIONISTA":
                # El inversionista ve solicitudes abiertas (PENDIENTE/EN_FINANCIAMIENTO)
                # con todos sus montos reales (cubierto, faltante, %, tasa, inversionistas),
                # excluyendo las de su propia cuenta
                cur.execute(
                    """
                    SELECT *
                    FROM vw_solicitudes_pendientes
                    WHERE id_solicitante != %s
                    ORDER BY fecha_solicitud DESC
                    """,
                    (id_usuario,),
                )
            else:
                # ADMIN: todas las solicitudes mediante la vista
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

    try:
        monto_normalizado = Decimal(str(monto_solicitado))
    except (InvalidOperation, TypeError, ValueError):
        monto_normalizado = None
    if monto_normalizado is None or not monto_normalizado.is_finite() or monto_normalizado < Decimal("50.00"):
        return jsonify({"ok": False, "error": "El monto debe ser un número finito de al menos $50.00"}), 400

    try:
        plazo_normalizado = Decimal(str(plazo_meses))
    except (InvalidOperation, TypeError, ValueError):
        plazo_normalizado = None
    if (
        plazo_normalizado is None
        or not plazo_normalizado.is_finite()
        or plazo_normalizado != plazo_normalizado.to_integral_value()
        or not Decimal("1") <= plazo_normalizado <= Decimal("36")
    ):
        return jsonify({"ok": False, "error": "El plazo debe ser un número entero entre 1 y 36 meses"}), 400
    plazo_meses = int(plazo_normalizado)

    proposito = str(proposito).strip()
    if not proposito or len(proposito) > 255:
        return jsonify({"ok": False, "error": "El propósito debe tener entre 1 y 255 caracteres"}), 400

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if not _kyc_aprobado(cur, id_solicitante):
                return sin_acceso("Tu verificación KYC debe estar aprobada para solicitar préstamos")

            # trg_solicitudes_before_insert calcula tasa_interes y monto_total_pagar dinámicamente
            cur.execute(
                """
                INSERT INTO solicitudes_prestamo (id_solicitante, monto_solicitado, plazo_meses, proposito)
                VALUES (%s, %s, %s, %s)
                """,
                (id_solicitante, monto_normalizado, plazo_meses, proposito),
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
        LIMIT %s
    """
    params.append(_parse_limit())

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
    monto_val = _parse_monto_positivo(data.get("monto_invertido"))

    try:
        id_solicitud = int(id_solicitud)
    except (TypeError, ValueError):
        id_solicitud = 0

    if id_solicitud <= 0 or not id_inversionista or monto_val is None:
        return jsonify({"ok": False, "error": "Solicitud válida y monto numérico mayor a 0 son obligatorios"}), 400

    conn = get_connection()
    try:
        conn.begin()
        try:
            with conn.cursor() as cur:
                if not _kyc_aprobado(cur, id_inversionista):
                    conn.rollback()
                    return sin_acceso("Tu verificación KYC debe estar aprobada para invertir")

                # Bloquear solicitud y billetera para evitar condiciones de carrera (TOCTOU)
                cur.execute(
                    """
                    SELECT id_solicitante, monto_solicitado, monto_cubierto, estado
                    FROM solicitudes_prestamo
                    WHERE id_solicitud = %s
                    FOR UPDATE
                    """,
                    (id_solicitud,),
                )
                sol = cur.fetchone()
                if not sol:
                    conn.rollback()
                    return jsonify({"ok": False, "error": "Solicitud de préstamo no encontrada"}), 404
                if sol["id_solicitante"] == id_inversionista:
                    conn.rollback()
                    return jsonify({"ok": False, "error": "No puedes financiar tu propia solicitud de préstamo"}), 400
                if sol["estado"] not in ("PENDIENTE", "EN_FINANCIAMIENTO"):
                    conn.rollback()
                    return jsonify({"ok": False, "error": "La solicitud no acepta nuevos financiamientos en su estado actual"}), 400

                monto_faltante = Decimal(str(sol["monto_solicitado"])) - Decimal(str(sol["monto_cubierto"]))
                if monto_faltante <= 0:
                    conn.rollback()
                    return jsonify({"ok": False, "error": "Esta solicitud ya alcanzó el 100% de financiamiento"}), 400
                if monto_val > monto_faltante:
                    conn.rollback()
                    return jsonify({
                        "ok": False,
                        "error": f"El monto a invertir (${monto_val:.2f}) supera el monto faltante (${monto_faltante:.2f})",
                    }), 400

                cur.execute(
                    "SELECT saldo_disponible FROM billeteras WHERE id_usuario = %s FOR UPDATE",
                    (id_inversionista,),
                )
                billetera = cur.fetchone()
                if not billetera or Decimal(str(billetera["saldo_disponible"])) < monto_val:
                    conn.rollback()
                    saldo_act = billetera["saldo_disponible"] if billetera else 0
                    return jsonify({
                        "ok": False,
                        "error": f"Saldo insuficiente en tu billetera (${float(saldo_act):.2f}) para invertir ${monto_val:.2f}",
                    }), 400

                # 1. Registrar financiamiento (triggers calculan % participación y actualizan monto_cubierto)
                cur.execute(
                    """
                    INSERT INTO financiamientos (id_solicitud, id_inversionista, monto_invertido)
                    VALUES (%s, %s, %s)
                    """,
                    (id_solicitud, id_inversionista, monto_val),
                )
                id_fin = cur.lastrowid

                # 2. Descontar saldo de la billetera y registrar movimiento SALIDA vía trg_transacciones_after_insert
                cur.execute(
                    """
                    INSERT INTO transacciones (id_usuario, id_solicitud, tipo_operacion, monto, concepto)
                    VALUES (%s, %s, 'FINANCIAMIENTO', %s, %s)
                    """,
                    (
                        id_inversionista,
                        id_solicitud,
                        monto_val,
                        f"Inversión en solicitud de préstamo #{id_solicitud}",
                    ),
                )
                id_tx = cur.lastrowid

                cur.execute(
                    "SELECT saldo_disponible FROM billeteras WHERE id_usuario = %s",
                    (id_inversionista,),
                )
                nuevo_saldo = cur.fetchone()["saldo_disponible"]

                cur.execute(
                    """
                    SELECT id_solicitud, monto_solicitado, monto_cubierto,
                           (monto_solicitado - monto_cubierto) AS monto_faltante,
                           ROUND((monto_cubierto / monto_solicitado) * 100, 2) AS porcentaje_cubierto,
                           estado
                    FROM solicitudes_prestamo
                    WHERE id_solicitud = %s
                    """,
                    (id_solicitud,),
                )
                solicitud_actualizada = cur.fetchone()
            conn.commit()
        except pymysql.MySQLError as e:
            conn.rollback()
            return manejar_error_sql(e)
        except Exception:
            conn.rollback()
            raise
        return jsonify({
            "ok": True,
            "id_financiamiento": id_fin,
            "id_transaccion": id_tx,
            "saldo_disponible": nuevo_saldo,
            "solicitud": solicitud_actualizada,
            "mensaje": "Inversión registrada y descontada de tu billetera exitosamente",
        }), 201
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
    monto_pago = _parse_monto_positivo(data.get("monto_pago"))

    if monto_pago is None:
        return jsonify({"ok": False, "error": "Debe indicar un monto de pago numérico mayor a 0"}), 400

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
            if solicitud["id_solicitante"] != session["id_usuario"]:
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
        LIMIT %s
    """
    params.append(_parse_limit())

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

    sql += " ORDER BY d.fecha_distribucion DESC LIMIT %s"
    params.append(_parse_limit())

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

    sql += " ORDER BY fecha_operacion DESC LIMIT %s"
    params.append(_parse_limit())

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

    sql += " ORDER BY fecha_operacion DESC LIMIT %s"
    params.append(_parse_limit(default=1000, maximo=5000))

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
    app.run(host="0.0.0.0", port=5000, debug=os.getenv("FLASK_DEBUG", "0") == "1")