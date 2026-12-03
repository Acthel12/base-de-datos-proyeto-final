import io
import os
from datetime import datetime
from fpdf import FPDF
from fpdf.enums import XPos, YPos

# ==============================================================================
# Identidad visual Total Crédito - Paleta Azul Oficial (+ modo neon opcional)
# ==============================================================================

# Paleta Total Crédito (default / modo azul claro coherente con brand.css y styles.css)
BG = (245, 247, 251)        # #F5F7FB fondo de página
CARD = (255, 255, 255)      # #FFFFFF tarjetas
CARD_ALT = (244, 247, 252)  # #F4F7FC filas alternas (zebra striping azulado)
HEADER_BG = (234, 240, 251) # #EAF0FB cabecera de tablas
BORDER = (220, 227, 238)    # #DCE3EE bordes
TEXT = (33, 33, 33)         # #212121 texto principal
MUTED = (92, 92, 92)        # #5C5C5C texto secundario
BLUE = (46, 89, 198)        # #2E59C6 acento principal (--tc-blue / --primary)
NAVY = (36, 71, 160)        # #2447A0 azul marino (--tc-blue-hover / cabeceras)
BLUE_LIGHT = (74, 116, 220) # #4A74DC azul claro (--primary-light)
SLATE = (71, 85, 105)       # #475569 pizarra neutro para acentos secundarios
RED = (238, 46, 69)         # #EE2E45 rechazado / salida / cancelado / vencido
AMBER = (201, 130, 18)      # #C98212 pendiente / parcial / en financiamiento
WHITE = (255, 255, 255)     # #FFFFFF texto sobre badges

# Paleta NEON (Referencia / modo HUD cyberpunk)
NEON_BG = (10, 5, 15)       # fondo oscuro neon
NEON_CARD = (20, 10, 25)    # tarjetas neon
NEON_CARD_ALT = (18, 8, 22) # filas alternas neon
NEON_HEADER = (35, 15, 45)  # cabecera neon
NEON_BORDER = (80, 40, 100) # bordes neon
NEON_TEXT = (245, 230, 255) # texto principal neon
NEON_MUTED = (160, 120, 180) # texto secundario neon
NEON_ACCENT = (255, 20, 147) # rosa neón (acento principal)
NEON_ACCENT_LIGHT = (255, 100, 180) # rosa claro
NEON_CYAN = (0, 255, 255)   # cian neón
NEON_GREEN = (0, 255, 130)  # verde neón

LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "static", "assets", "isotipo-dark.svg")


def _txt(valor):
    if valor is None:
        return "-"
    return str(valor).encode("latin-1", "replace").decode("latin-1")


def _clip(pdf, valor, ancho):
    """Recorta un texto para que no invada la columna siguiente."""
    texto = _txt(valor)
    if pdf.get_string_width(texto) <= ancho:
        return texto
    while texto and pdf.get_string_width(texto + "...") > ancho:
        texto = texto[:-1]
    return (texto.rstrip() + "...") if texto else "..."


def _color_estado(valor):
    estado = str(valor or "").upper()
    if any(k in estado for k in ("ENTRADA", "APROBAD", "PAGAD", "ACTIVO",
                                 "FINALIZAD", "LIQUIDAD", "COMPLETAD")):
        return BLUE
    if any(k in estado for k in ("SALIDA", "RECHAZAD", "VENCID", "CANCELAD", "ANULAD")):
        return RED
    if any(k in estado for k in ("PENDIENTE", "FINANCIAMIENTO", "PARCIAL", "COMPROMETID")):
        return AMBER
    return NAVY


def _color_estado_neon(valor):
    """Versión neon del color de estado."""
    estado = str(valor or "").upper()
    if any(k in estado for k in ("ENTRADA", "APROBAD", "PAGAD", "ACTIVO",
                                 "FINALIZAD", "LIQUIDAD", "COMPLETAD")):
        return NEON_GREEN  # verde neón
    if any(k in estado for k in ("SALIDA", "RECHAZAD", "VENCID", "CANCELAD", "ANULAD")):
        return RED
    if any(k in estado for k in ("PENDIENTE", "FINANCIAMIENTO", "PARCIAL", "COMPROMETID")):
        return NEON_CYAN    # cian
    return NEON_ACCENT


class TotalCreditoPDF(FPDF):
    """Documento A4 con la identidad visual de la plataforma Total Crédito.
    Soporta modo claro oficial (default) y neon (opcional)."""

    def __init__(self, etiqueta="DOCUMENTO", modo="light"):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.etiqueta = _txt(etiqueta).upper()
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(14, 31, 14)
        self.alias_nb_pages()
        self.modo = modo  # "light" (default) o "neon"

    # --------------------------------------------------------------------------
    # Mapeo de colores por modo
    # --------------------------------------------------------------------------
    def _usar_neon(self):
        return self.modo == "neon"

    def _bg(self):
        if self._usar_neon():
            return NEON_BG
        return BG

    def _card(self):
        if self._usar_neon():
            return NEON_CARD
        return CARD

    def _card_alt(self):
        if self._usar_neon():
            return NEON_CARD_ALT
        return CARD_ALT

    def _header_bg(self):
        if self._usar_neon():
            return NEON_HEADER
        return HEADER_BG

    def _border(self):
        if self._usar_neon():
            return NEON_BORDER
        return BORDER

    def _text(self):
        if self._usar_neon():
            return NEON_TEXT
        return TEXT

    def _muted(self):
        if self._usar_neon():
            return NEON_MUTED
        return MUTED

    def _accent(self):
        """Color acento principal: azul Total Crédito (#2E59C6) en modo claro, rosa neón en modo neon."""
        if self._usar_neon():
            return NEON_ACCENT
        return BLUE

    def _accent_light(self):
        """Color acento secundario: azul claro (#4A74DC) en modo claro, cian en modo neon."""
        if self._usar_neon():
            return NEON_CYAN
        return BLUE_LIGHT

    def _navy(self):
        """Azul marino (#2447A0) para énfasis y métricas."""
        if self._usar_neon():
            return NEON_CYAN
        return NAVY

    def _slate(self):
        """Pizarra neutro (#475569) para barras secundarias."""
        if self._usar_neon():
            return NEON_MUTED
        return SLATE

    def _header_text(self):
        """Texto de cabecera de tabla: azul marino (#2447A0) sobre #EAF0FB en modo claro."""
        if self._usar_neon():
            return NEON_ACCENT
        return NAVY

    def _red(self):
        return RED

    def _green(self):
        if self._usar_neon():
            return NEON_GREEN
        return BLUE

    def _blue(self):
        if self._usar_neon():
            return NEON_CYAN
        return NAVY

    def _color_estado(self, valor):
        if self._usar_neon():
            return _color_estado_neon(valor)
        return _color_estado(valor)

    # --------------------------------------------------------------------------
    # Cabecera y pie de página
    # --------------------------------------------------------------------------
    def header(self):
        # Fondo completo de la página
        self.set_fill_color(*self._bg())
        self.rect(0, 0, self.w, self.h, style="F")

        # Línea de acento superior
        self.set_fill_color(*self._accent())
        self.rect(0, 0, self.w, 1.2, style="F")

        # Marca: isotipo oficial Total Crédito desde static/assets/isotipo-dark.svg
        if os.path.exists(LOGO_PATH):
            self.image(LOGO_PATH, x=14, y=9.2, w=11)
        else:
            self.set_fill_color(*self._accent())
            self.rect(14, 9.5, 11, 11, style="F", round_corners=True, corner_radius=2.6)
            self.set_font("Helvetica", "B", 9.5)
            self.set_text_color(*(self._bg() if self._usar_neon() else WHITE))
            self.set_xy(14, 11.1)
            self.cell(11, 7, "TC", align="C")

        self.set_xy(28, 9.8)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(*self._text())
        self.cell(50, 6, _txt("Total Crédito"), align="L")

        self.set_xy(28, 15.8)
        self.set_font("Helvetica", "B", 5.8)
        self.set_text_color(*self._muted())
        self.cell(40, 3.5, "PRÉSTAMOS P2P", align="L")

        # Etiqueta del documento y fecha
        self.set_xy(110, 9.8)
        self.set_font("Helvetica", "B", 6.2)
        self.set_text_color(*self._accent())
        self.cell(86, 4, self.etiqueta, align="R")

        self.set_xy(110, 14.8)
        self.set_font("Helvetica", "", 6.6)
        self.set_text_color(*self._muted())
        self.cell(86, 4, _txt(datetime.now().strftime("%d/%m/%Y  %H:%M")), align="R")

        # Separador
        self.set_draw_color(*self._border())
        self.set_line_width(0.3)
        self.line(14, 25, 196, 25)
        self.set_line_width(0.2)

        # Deja el cursor al inicio del área de contenido.
        self.set_xy(self.l_margin, self.t_margin)

    def footer(self):
        self.set_draw_color(*self._border())
        self.set_line_width(0.2)
        self.line(14, self.h - 15, 196, self.h - 15)

        self.set_y(self.h - 13)
        self.set_font("Helvetica", "", 6.4)
        self.set_text_color(*self._muted())
        self.cell(0, 4, _txt("Total Crédito · Documento generado automáticamente"), align="L")

        self.set_y(self.h - 13)
        self.cell(0, 4, _txt(f"Página {self.page_no()} de {{nb}}"), align="R")

    # --------------------------------------------------------------------------
    # Componentes originales
    # --------------------------------------------------------------------------
    def titulo_documento(self, titulo, subtitulo=None):
        self.set_font("Helvetica", "B", 15)
        self.set_text_color(*self._text())
        self.multi_cell(0, 7, _txt(titulo),
                        new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if subtitulo:
            self.set_font("Helvetica", "", 7.8)
            self.set_text_color(*self._muted())
            self.multi_cell(0, 4.3, _txt(subtitulo),
                            new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)

    def badge(self, texto, x, y, color=None, text_color=None):
        etiqueta = _txt(texto).upper()
        self.set_font("Helvetica", "B", 6.2)
        ancho = self.get_string_width(etiqueta) + 7
        badge_color = color if color is not None else self._accent()
        self.set_fill_color(*badge_color)
        self.rect(x, y, ancho, 5.2, style="F", round_corners=True, corner_radius=2.6)
        default_tc = self._bg() if self._usar_neon() else WHITE
        tc = text_color if text_color is not None else default_tc
        self.set_text_color(*tc)
        self.set_xy(x, y + 1.0)
        self.cell(ancho, 3.2, etiqueta, align="C")
        return ancho

    def seccion(self, numero, titulo):
        if self.get_y() > self.h - 42:
            self.add_page()
        self.ln(1)
        y = self.get_y()
        self.set_fill_color(*self._accent())
        self.rect(self.l_margin, y + 0.7, 1.4, 4.8, style="F")
        self.set_xy(self.l_margin + 4, y)
        self.set_font("Helvetica", "B", 6.8)
        self.set_text_color(*self._accent())
        self.cell(8, 6, f"{numero:02d}")
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(*self._text())
        self.cell(0, 6, _txt(titulo), ln=True)
        self.ln(2)

    def kpis(self, items):
        """items: [(etiqueta, valor, color_acento), ...]"""
        n = len(items)
        gap = 3.5
        total_w = self.w - self.l_margin - self.r_margin
        ancho = (total_w - gap * (n - 1)) / n
        y = self.get_y()
        alto = 20

        for i, (etiqueta, valor, acento) in enumerate(items):
            x = self.l_margin + i * (ancho + gap)
            self.set_fill_color(*self._card())
            self.set_draw_color(*self._border())
            self.rect(x, y, ancho, alto, style="DF", round_corners=True, corner_radius=2.5)

            self.set_fill_color(*acento)
            self.rect(x + 4, y + 4.5, 1.1, alto - 9, style="F")

            self.set_xy(x + 7, y + 3.5)
            self.set_font("Helvetica", "B", 5.5)
            self.set_text_color(*self._muted())
            self.cell(ancho - 10, 3, _txt(etiqueta).upper())

            self.set_xy(x + 7, y + 8.5)
            self.set_font("Helvetica", "B", 11)
            self.set_text_color(*self._text())
            self.cell(ancho - 10, 6.5, _clip(self, valor, ancho - 10))

        self.set_y(y + alto + 3)

    def info_card(self, filas):
        """filas: [[(etiqueta, valor[, color]), ...], ...]"""
        x = self.l_margin
        w = self.w - self.l_margin - self.r_margin
        pad = 5
        alto_fila = 11
        alto = pad * 2 + alto_fila * len(filas)

        y = self.get_y()
        self.set_fill_color(*self._card())
        self.set_draw_color(*self._border())
        self.rect(x, y, w, alto, style="DF", round_corners=True, corner_radius=2.5)

        col_w = (w - pad * 2) / 2
        for i, pares in enumerate(filas):
            ry = y + pad + i * alto_fila
            for j, par in enumerate(pares):
                etiqueta, valor = par[0], par[1]
                color = par[2] if len(par) > 2 else self._text()
                cx = x + pad + j * col_w

                self.set_xy(cx, ry)
                self.set_font("Helvetica", "B", 5.4)
                self.set_text_color(*self._muted())
                self.cell(col_w - 3, 3, _txt(etiqueta).upper())

                self.set_xy(cx, ry + 3.4)
                self.set_font("Helvetica", "", 8)
                self.set_text_color(*color)
                self.cell(col_w - 3, 4.5, _clip(self, valor, col_w - 3))

            if i < len(filas) - 1:
                self.set_draw_color(*self._border())
                self.line(x + pad, ry + alto_fila - 2.4, x + w - pad, ry + alto_fila - 2.4)

        self.set_y(y + alto + 3)

    def nota(self, etiqueta, valor):
        self.set_font("Helvetica", "B", 5.4)
        self.set_text_color(*self._muted())
        self.cell(0, 3.5, _txt(etiqueta).upper(), ln=True)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*self._text())
        self.multi_cell(0, 4.3, _txt(valor),
                        new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)

    def nota_final(self, texto):
        self.ln(1)
        self.set_font("Helvetica", "I", 6.2)
        self.set_text_color(*self._muted())
        self.multi_cell(0, 4, _txt(texto),
                        new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # --------------------------------------------------------------------------
    # Tablas originales
    # --------------------------------------------------------------------------
    def _tabla_header(self, columnas):
        self.set_font("Helvetica", "B", 6.4)
        self.set_text_color(*self._header_text())
        self.set_fill_color(*self._header_bg())
        self.set_draw_color(*self._border())
        for titulo, ancho, align in columnas:
            self.cell(ancho, 7, _txt(titulo).upper(), border="B", fill=True, align=align)
        self.ln(7)

    def _tabla_fila(self, columnas, fila, indice):
        self.set_font("Helvetica", "", 7.2)
        self.set_fill_color(*(self._card() if indice % 2 == 0 else self._card_alt()))
        self.set_draw_color(*self._border())
        for (titulo, ancho, align), valor in zip(columnas, fila):
            color = self._text()
            if isinstance(valor, tuple):
                valor, color = valor
            self.set_text_color(*color)
            self.cell(ancho, 6.2, _clip(self, valor, ancho - 2),
                      border="B", fill=True, align=align)
        self.ln(6.2)

    def tabla(self, columnas, filas):
        self._tabla_header(columnas)
        if not filas:
            self.set_font("Helvetica", "I", 7.5)
            self.set_text_color(*self._muted())
            self.set_fill_color(*self._card())
            total_w = sum(c[1] for c in columnas)
            self.cell(total_w, 7, _txt("Sin registros para mostrar."),
                      border="B", fill=True, align="C", ln=True)
            self.ln(3)
            return

        for indice, fila in enumerate(filas):
            if self.get_y() + 6.2 > self.h - 21:
                self.add_page()
                self._tabla_header(columnas)
            self._tabla_fila(columnas, fila, indice)
        self.ln(3)


# Alias de compatibilidad
NexoPDF = TotalCreditoPDF


# ==============================================================================
# Funciones de compatibilidad para app.py (firmas originales + modo opcional)
# ==============================================================================

def generar_pdf_comprobante(movimiento, modo="light"):
    """Genera un comprobante de operación individual."""
    pdf = TotalCreditoPDF("COMPROBANTE", modo=modo)
    pdf.add_page()
    pdf.titulo_documento(
        "Comprobante de operación",
        f"Movimiento #{movimiento['id_transaccion']} · {movimiento['fecha_movimiento']}",
    )

    # Tarjeta destacada con el monto
    y = pdf.get_y()
    w = pdf.w - pdf.l_margin - pdf.r_margin
    alto = 36
    pdf.set_fill_color(*pdf._card())
    pdf.set_draw_color(*pdf._border())
    pdf.rect(pdf.l_margin, y, w, alto, style="DF", round_corners=True, corner_radius=3)

    pdf.set_xy(pdf.l_margin + 6, y + 5)
    pdf.set_font("Helvetica", "B", 5.8)
    pdf.set_text_color(*pdf._muted())
    pdf.cell(80, 3, "MONTO DE LA OPERACIÓN")

    pdf.set_xy(pdf.l_margin + 6, y + 9)
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(*pdf._text())
    pdf.cell(90, 9, f"${movimiento['monto']:,.2f}")

    pdf.set_xy(pdf.l_margin + 6, y + 24)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(*pdf._muted())
    pdf.cell(100, 4, _txt(movimiento["tipo_operacion"]))

    efecto = movimiento["tipo_efecto"]
    pdf.badge(efecto, 150, y + 6, color=pdf._color_estado(efecto))

    pdf.set_xy(120, y + 18)
    pdf.set_font("Helvetica", "B", 5.4)
    pdf.set_text_color(*pdf._muted())
    pdf.cell(70, 3, "ACTOR", align="R")

    pdf.set_xy(120, y + 21)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(*pdf._text())
    pdf.cell(70, 4, _clip(pdf, movimiento["nombre_usuario"], 70), align="R")

    pdf.set_y(y + alto + 4)

    pdf.seccion(1, "Detalle de la operación")
    pdf.info_card([
        [
            ("ID transacción", f"#{movimiento['id_transaccion']}"),
            ("Fecha y hora", movimiento["fecha_movimiento"]),
        ],
        [
            ("Titular", movimiento["nombre_usuario"]),
            ("Rol", movimiento["rol_usuario"]),
        ],
        [
            ("Saldo anterior", f"${movimiento['saldo_anterior']:,.2f}"),
            ("Saldo posterior", f"${movimiento['saldo_posterior']:,.2f}"),
        ],
        [
            ("Contrato vinculado", movimiento.get("codigo_contrato") or "N/A"),
            ("Método externo", movimiento.get("metodo_pago_externo") or "Billetera interna"),
        ],
    ])
    pdf.nota("Concepto", movimiento["concepto"])

    pdf.nota_final(
        "Este comprobante certifica la operación registrada en la plataforma Total Crédito. "
        "Consérvalo como respaldo de tu movimiento."
    )

    buffer = io.BytesIO()
    pdf.output(buffer)
    buffer.seek(0)
    return buffer


def generar_pdf_prestamo_completo(solicitud, inversionistas, cuotas, modo="light"):
    """Genera un PDF completo de un préstamo (ficha detallada)."""
    codigo = solicitud.get("codigo_contrato") or f"#{solicitud['id_solicitud']}"
    estado = solicitud["estado"]

    def pendiente_cuota(c):
        total = float(c["monto_cuota_total"] or 0) + float(c["monto_mora"] or 0)
        return max(total - float(c["monto_pagado"] or 0), 0)

    total_pagado = sum(float(c["monto_pagado"] or 0) for c in cuotas)
    total_pendiente = sum(pendiente_cuota(c) for c in cuotas)

    pdf = TotalCreditoPDF("FICHA DE PRÉSTAMO", modo=modo)
    pdf.add_page()
    pdf.titulo_documento(
        "Ficha del préstamo",
        f"Contrato {codigo} · Solicitud #{solicitud['id_solicitud']}",
    )
    pdf.badge(estado, pdf.l_margin, pdf.get_y(), color=pdf._color_estado(estado))
    pdf.ln(8)

    pdf.kpis([
        ("Monto solicitado", f"${solicitud['monto_solicitado']:,.2f}", pdf._accent()),
        ("Total a pagar", f"${solicitud['monto_total_pagar']:,.2f}", pdf._navy()),
        ("Tasa de interés", f"{solicitud['tasa_interes']}%", pdf._accent_light()),
        ("Plazo", f"{solicitud['plazo_meses']} meses", pdf._slate()),
    ])

    pdf.seccion(1, "Información general")
    pdf.info_card([
        [
            ("Solicitante", solicitud["nombre_solicitante"]),
            ("Riesgo crediticio", f"Clase {solicitud['clasificacion_riesgo']}"),
        ],
        [
            ("Estado", estado, pdf._color_estado(estado)),
            ("Fecha de solicitud", solicitud["fecha_solicitud"]),
        ],
        [
            ("Monto cubierto", f"${solicitud['monto_cubierto']:,.2f}"),
            ("Monto faltante", f"${max(float(solicitud['monto_solicitado']) - float(solicitud['monto_cubierto']), 0):,.2f}"),
        ],
        [
            ("Total pagado", f"${total_pagado:,.2f}", pdf._navy()),
            ("Total pendiente", f"${total_pendiente:,.2f}", pdf._accent()),
        ],
    ])
    pdf.nota("Propósito del préstamo", solicitud["proposito"])

    pdf.seccion(2, "Inversionistas participantes")
    columnas = [
        ("ID Fin.", 18, "C"),
        ("Inversionista", 62, "L"),
        ("Monto invertido", 34, "R"),
        ("% Part.", 26, "R"),
        ("Estado", 42, "C"),
    ]
    filas = [
        [
            f"#{inv['id_financiamiento']}",
            inv["nombre_inversionista"],
            f"${inv['monto_invertido']:,.2f}",
            f"{float(inv['porcentaje_participacion']):.2f}%",
            (inv["estado"], pdf._color_estado(inv["estado"])),
        ]
        for inv in inversionistas
    ]
    pdf.tabla(columnas, filas)

    if cuotas:
        pdf.seccion(3, "Cronograma de cuotas")
        columnas = [
            ("Cuota", 14, "C"),
            ("Vencimiento", 27, "C"),
            ("Capital", 24, "R"),
            ("Interés", 24, "R"),
            ("Total", 24, "R"),
            ("Pagado", 24, "R"),
            ("Falta", 23, "R"),
            ("Estado", 22, "C"),
        ]
        filas = [
            [
                f"#{c['numero_cuota']}",
                str(c["fecha_vencimiento"]),
                f"${c['abono_capital']:,.2f}",
                f"${c['pago_interes']:,.2f}",
                f"${float(c['monto_cuota_total'] or 0) + float(c['monto_mora'] or 0):,.2f}",
                f"${c['monto_pagado']:,.2f}",
                f"${pendiente_cuota(c):,.2f}",
                (c["estado_cuota"], pdf._color_estado(c["estado_cuota"])),
            ]
            for c in cuotas
        ]
        pdf.tabla(columnas, filas)

    pdf.nota_final(
        "Documento informativo generado por Total Crédito. Las cifras corresponden a la "
        "información registrada en la plataforma al momento de la descarga."
    )

    buffer = io.BytesIO()
    pdf.output(buffer)
    buffer.seek(0)
    return buffer


def generar_pdf_resumen_plataforma(registros, descripcion_filtro, modo="light"):
    """Genera un reporte consolidado filtrado de la plataforma."""
    pdf = TotalCreditoPDF("REPORTE CONSOLIDADO", modo=modo)
    pdf.add_page()
    pdf.titulo_documento("Reporte consolidado", descripcion_filtro)

    tot_prestamos = sum(float(r["monto_transaccion"]) for r in registros if r["categoria_reporte"] == "PRESTAMO")
    tot_inversiones = sum(float(r["monto_transaccion"]) for r in registros if r["categoria_reporte"] == "INVERSION")
    tot_pagos = sum(float(r["monto_transaccion"]) for r in registros if r["categoria_reporte"] == "PAGO_SOLICITANTE")
    tot_comisiones = sum(float(r["comision_retenida"]) for r in registros)

    pdf.kpis([
        ("Préstamos", f"${tot_prestamos:,.2f}", pdf._accent()),
        ("Inversiones", f"${tot_inversiones:,.2f}", pdf._navy()),
        ("Pagos de cuotas", f"${tot_pagos:,.2f}", pdf._accent_light()),
        ("Comisiones", f"${tot_comisiones:,.2f}", pdf._slate()),
    ])

    pdf.seccion(1, "Detalle de operaciones")
    columnas = [
        ("ID", 14, "C"),
        ("Categoría", 32, "L"),
        ("Contrato", 26, "L"),
        ("Actor", 44, "L"),
        ("Monto", 24, "R"),
        ("Comisión", 20, "R"),
        ("Fecha", 22, "C"),
    ]
    filas = [
        [
            f"#{r['id_transaccion']}",
            r["categoria_reporte"],
            r.get("codigo_contrato") or "-",
            r["nombre_actor"],
            f"${float(r['monto_transaccion']):,.2f}",
            f"${float(r['comision_retenida']):,.2f}",
            str(r["fecha_dia"]),
        ]
        for r in registros
    ]
    pdf.tabla(columnas, filas)

    pdf.nota_final(
        f"Total de registros incluidos: {len(registros)}. Reporte generado por Total Crédito "
        "con los filtros indicados en el encabezado."
    )

    buffer = io.BytesIO()
    pdf.output(buffer)
    buffer.seek(0)
    return buffer