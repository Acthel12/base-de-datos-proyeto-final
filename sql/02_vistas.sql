SET NAMES utf8mb4;

-- ==============================================================================
-- 1. VISTA DE SOLICITUDES PENDIENTES / EN FINANCIAMIENTO
-- Muestra solicitudes no aprobadas aún o con capital pendiente por cubrir.
-- ==============================================================================
CREATE OR REPLACE VIEW vw_solicitudes_pendientes AS
SELECT 
    sp.id_solicitud,
    sp.codigo_contrato,
    sp.id_solicitante,
    CONCAT(u.nombres, ' ', u.apellidos) AS nombre_solicitante,
    u.username AS usuario_solicitante,
    u.clasificacion_riesgo,
    sp.proposito,
    sp.monto_solicitado,
    sp.monto_cubierto,
    (sp.monto_solicitado - sp.monto_cubierto) AS monto_faltante,
    ROUND((sp.monto_cubierto / sp.monto_solicitado) * 100, 2) AS porcentaje_cubierto,
    sp.tasa_interes,
    sp.monto_total_pagar,
    sp.plazo_meses,
    COUNT(CASE WHEN f.estado IN ('COMPROMETIDO', 'ACTIVO') THEN f.id_financiamiento END) AS cantidad_inversionistas,
    sp.estado,
    sp.fecha_solicitud
FROM solicitudes_prestamo sp
INNER JOIN usuarios u 
    ON sp.id_solicitante = u.id_usuario
LEFT JOIN financiamientos f 
    ON sp.id_solicitud = f.id_solicitud
WHERE sp.estado IN ('PENDIENTE', 'EN_FINANCIAMIENTO')
   OR (sp.estado NOT IN ('APROBADO', 'RECHAZADO', 'FINALIZADO', 'CANCELADO') AND sp.monto_cubierto < sp.monto_solicitado)
GROUP BY 
    sp.id_solicitud,
    sp.codigo_contrato,
    sp.id_solicitante,
    u.nombres,
    u.apellidos,
    u.username,
    u.clasificacion_riesgo,
    sp.proposito,
    sp.monto_solicitado,
    sp.monto_cubierto,
    sp.tasa_interes,
    sp.monto_total_pagar,
    sp.plazo_meses,
    sp.estado,
    sp.fecha_solicitud;

-- ==============================================================================
-- 2. VISTA DE HISTORIAL DE MOVIMIENTOS DE BILLETERA
-- Trazabilidad completa de entradas y salidas por usuario, operación y contrato.
-- ==============================================================================
CREATE OR REPLACE VIEW vw_historial_movimientos_billetera AS
SELECT 
    mb.id_movimiento,
    mb.id_billetera,
    b.id_usuario,
    u.username,
    CONCAT(u.nombres, ' ', u.apellidos) AS nombre_usuario,
    u.rol AS rol_usuario,
    mb.id_transaccion,
    t.tipo_operacion,
    mb.tipo_efecto,
    mb.monto,
    mb.saldo_anterior,
    mb.saldo_posterior,
    t.id_solicitud,
    sp.codigo_contrato,
    mp.nombre AS metodo_pago_externo,
    mpu.detalles AS detalle_cuenta_externa,
    mb.concepto,
    mb.fecha AS fecha_movimiento
FROM movimientos_billetera mb
INNER JOIN billeteras b 
    ON mb.id_billetera = b.id_billetera
INNER JOIN usuarios u 
    ON b.id_usuario = u.id_usuario
INNER JOIN transacciones t 
    ON mb.id_transaccion = t.id_transaccion
LEFT JOIN solicitudes_prestamo sp 
    ON t.id_solicitud = sp.id_solicitud
LEFT JOIN metodos_pago_usuario mpu 
    ON t.id_metodo_usuario = mpu.id_metodo_usuario
LEFT JOIN metodos_plataforma mp 
    ON mpu.id_metodo_plataforma = mp.id_metodo_plataforma;

-- ==============================================================================
-- 3. VISTA GENERADORA DE REPORTES (PARA FILTROS WHERE Y EXPORTACIÓN A PDF)
-- Consolida préstamos, inversiones, pagos y comisiones en una estructura plana.
-- ==============================================================================
CREATE OR REPLACE VIEW vw_reportes_plataforma AS
SELECT 
    t.id_transaccion,
    CASE 
        WHEN t.tipo_operacion = 'DESEMBOLSO_PRESTAMO' THEN 'PRESTAMO'
        WHEN t.tipo_operacion = 'FINANCIAMIENTO' THEN 'INVERSION'
        WHEN t.tipo_operacion = 'PAGO_CUOTA' THEN 'PAGO_SOLICITANTE'
        WHEN t.tipo_operacion = 'DISTRIBUCION_INVERSION' THEN 'DISTRIBUCION_Y_COMISION'
        WHEN t.tipo_operacion = 'COMISION_PLATAFORMA' THEN 'COMISION'
        ELSE 'MOVIMIENTO_BILLETERA'
    END AS categoria_reporte,
    t.tipo_operacion,
    t.fecha AS fecha_operacion,
    DATE(t.fecha) AS fecha_dia,
    t.id_usuario AS id_actor,
    CONCAT(u_actor.nombres, ' ', u_actor.apellidos) AS nombre_actor,
    u_actor.rol AS rol_actor,
    sp.id_solicitud,
    sp.codigo_contrato,
    sp.estado AS estado_prestamo,
    sp.proposito AS proposito_prestamo,
    sp.monto_solicitado AS capital_prestamo,
    sp.monto_cubierto AS capital_cubierto,
    sp.tasa_interes,
    sp.monto_total_pagar AS total_prestamo_con_interes,
    (sp.monto_total_pagar - sp.monto_solicitado) AS interes_total_estimado,
    sp.plazo_meses,
    sp.fecha_aprobacion,
    sp.id_solicitante,
    CONCAT(u_sol.nombres, ' ', u_sol.apellidos) AS nombre_solicitante,
    u_sol.clasificacion_riesgo,
    COALESCE(f_inv.id_financiamiento, f_dist.id_financiamiento) AS id_financiamiento,
    COALESCE(f_inv.monto_invertido, f_dist.monto_invertido, 0.00) AS monto_invertido,
    COALESCE(f_inv.porcentaje_participacion, f_dist.porcentaje_participacion, 0.0000) AS porcentaje_participacion,
    COALESCE(f_inv.estado, f_dist.estado) AS estado_financiamiento,
    t.monto AS monto_transaccion,
    COALESCE(d.importe_bruto, 0.00) AS importe_bruto_cuota,
    COALESCE(d.descuento_comision, 0.00) AS comision_retenida,
    COALESCE(d.importe_neto, 0.00) AS importe_neto_inversionista,
    t.concepto
FROM transacciones t
INNER JOIN usuarios u_actor 
    ON t.id_usuario = u_actor.id_usuario
LEFT JOIN solicitudes_prestamo sp 
    ON t.id_solicitud = sp.id_solicitud
LEFT JOIN usuarios u_sol 
    ON sp.id_solicitante = u_sol.id_usuario
LEFT JOIN financiamientos f_inv 
    ON t.id_solicitud = f_inv.id_solicitud 
    AND t.id_usuario = f_inv.id_inversionista 
    AND t.tipo_operacion = 'FINANCIAMIENTO'
LEFT JOIN distribuciones d 
    ON t.id_transaccion = d.id_transaccion
LEFT JOIN financiamientos f_dist 
    ON d.id_financiamiento = f_dist.id_financiamiento;