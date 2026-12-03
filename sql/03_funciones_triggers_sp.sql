SET NAMES utf8mb4;

DELIMITER //

-- ==============================================================================
-- FUNCIÓN AUXILIAR: Tasa de interés anual según clasificación de riesgo
-- ==============================================================================
CREATE FUNCTION fn_obtener_tasa_usuario(p_id_usuario INT)
RETURNS DECIMAL(5, 2)
DETERMINISTIC
READS SQL DATA
BEGIN
    DECLARE v_riesgo CHAR(1);
    DECLARE v_tasa DECIMAL(5, 2);

    SELECT clasificacion_riesgo INTO v_riesgo
    FROM usuarios
    WHERE id_usuario = p_id_usuario;

    SET v_tasa = CASE v_riesgo
        WHEN 'A' THEN 8.00
        WHEN 'B' THEN 12.00
        WHEN 'C' THEN 18.00
        WHEN 'D' THEN 24.00
        ELSE 15.00
    END;

    RETURN v_tasa;
END //

-- ==============================================================================
-- FUNCIÓN 1: Cálculo dinámico del valor total del préstamo con intereses
-- ==============================================================================
CREATE FUNCTION fn_calcular_total_prestamo(
    p_monto DECIMAL(12, 2),
    p_id_usuario INT,
    p_plazo_meses INT
)
RETURNS DECIMAL(12, 2)
DETERMINISTIC
READS SQL DATA
BEGIN
    DECLARE v_tasa_anual DECIMAL(5, 2);
    DECLARE v_interes_total DECIMAL(12, 2);

    SET v_tasa_anual = fn_obtener_tasa_usuario(p_id_usuario);
    SET v_interes_total = ROUND(p_monto * (v_tasa_anual / 100) * (p_plazo_meses / 12), 2);

    RETURN p_monto + v_interes_total;
END //

-- ==============================================================================
-- FUNCIÓN 2: Cálculo proporcional de reparto para cada inversionista
-- ==============================================================================
CREATE FUNCTION fn_calcular_reparto_inversionista(
    p_monto_pago DECIMAL(12, 2),
    p_monto_invertido DECIMAL(12, 2),
    p_monto_total_prestamo DECIMAL(12, 2)
)
RETURNS DECIMAL(12, 2)
DETERMINISTIC
NO SQL
BEGIN
    IF p_monto_total_prestamo <= 0 OR p_monto_pago <= 0 THEN
        RETURN 0.00;
    END IF;

    RETURN ROUND(p_monto_pago * (p_monto_invertido / p_monto_total_prestamo), 2);
END //

DELIMITER ;


DELIMITER //

-- ==============================================================================
-- TRIGGER 1: Crear billetera digital automáticamente al registrar un usuario
-- ==============================================================================
CREATE TRIGGER trg_usuarios_after_insert
AFTER INSERT ON usuarios
FOR EACH ROW
BEGIN
    INSERT INTO billeteras (id_usuario, saldo_disponible)
    VALUES (NEW.id_usuario, 0.00);
END //

-- ==============================================================================
-- TRIGGER 2: Asignar tasa y monto total dinámicamente al crear solicitud
-- ==============================================================================
CREATE TRIGGER trg_solicitudes_before_insert
BEFORE INSERT ON solicitudes_prestamo
FOR EACH ROW
BEGIN
    SET NEW.tasa_interes = fn_obtener_tasa_usuario(NEW.id_solicitante);
    SET NEW.monto_total_pagar = fn_calcular_total_prestamo(
        NEW.monto_solicitado,
        NEW.id_solicitante,
        NEW.plazo_meses
    );
END //

-- ==============================================================================
-- TRIGGER 3: Validar fondeo y calcular % de participación antes de invertir
-- ==============================================================================
CREATE TRIGGER trg_financiamientos_before_insert
BEFORE INSERT ON financiamientos
FOR EACH ROW
BEGIN
    DECLARE v_id_solicitante INT;
    DECLARE v_monto_solicitado DECIMAL(12, 2);
    DECLARE v_monto_cubierto DECIMAL(12, 2);
    DECLARE v_estado VARCHAR(25);
    DECLARE v_saldo_inv DECIMAL(12, 2);

    SELECT id_solicitante, monto_solicitado, monto_cubierto, estado
    INTO v_id_solicitante, v_monto_solicitado, v_monto_cubierto, v_estado
    FROM solicitudes_prestamo
    WHERE id_solicitud = NEW.id_solicitud
    FOR UPDATE;

    IF v_id_solicitante = NEW.id_inversionista THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'No puedes financiar tu propia solicitud de préstamo.';
    END IF;

    IF v_estado NOT IN ('PENDIENTE', 'EN_FINANCIAMIENTO') THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'La solicitud no acepta nuevos financiamientos en su estado actual.';
    END IF;

    IF NEW.monto_invertido <= 0 OR NEW.monto_invertido > (v_monto_solicitado - v_monto_cubierto) THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'El monto invertido excede el saldo pendiente por cubrir de la solicitud.';
    END IF;

    SELECT saldo_disponible INTO v_saldo_inv
    FROM billeteras
    WHERE id_usuario = NEW.id_inversionista
    FOR UPDATE;

    IF v_saldo_inv < NEW.monto_invertido THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Saldo insuficiente en billetera para comprometer este financiamiento.';
    END IF;

    SET NEW.porcentaje_participacion = ROUND((NEW.monto_invertido / v_monto_solicitado) * 100, 4);
END //

-- ==============================================================================
-- TRIGGER 4: Actualizar monto cubierto y estado del préstamo al entrar aporte
-- ==============================================================================
CREATE TRIGGER trg_financiamientos_after_insert
AFTER INSERT ON financiamientos
FOR EACH ROW
BEGIN
    UPDATE solicitudes_prestamo
    SET monto_cubierto = monto_cubierto + NEW.monto_invertido,
        estado = 'EN_FINANCIAMIENTO'
    WHERE id_solicitud = NEW.id_solicitud;
END //

-- ==============================================================================
-- TRIGGER 5: Actualizar billetera y registrar movimiento en cada transacción
-- ==============================================================================
CREATE TRIGGER trg_transacciones_after_insert
AFTER INSERT ON transacciones
FOR EACH ROW
BEGIN
    DECLARE v_id_billetera INT;
    DECLARE v_saldo_anterior DECIMAL(12, 2);
    DECLARE v_saldo_posterior DECIMAL(12, 2);
    DECLARE v_tipo_efecto VARCHAR(10);

    IF NEW.tipo_operacion IN ('RECARGA_BILLETERA', 'DESEMBOLSO_PRESTAMO', 'DISTRIBUCION_INVERSION', 'COMISION_PLATAFORMA') THEN
        SET v_tipo_efecto = 'ENTRADA';
    ELSE
        SET v_tipo_efecto = 'SALIDA';
    END IF;

    SELECT id_billetera, saldo_disponible
    INTO v_id_billetera, v_saldo_anterior
    FROM billeteras
    WHERE id_usuario = NEW.id_usuario
    FOR UPDATE;

    IF v_tipo_efecto = 'SALIDA' AND v_saldo_anterior < NEW.monto THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Saldo insuficiente en la billetera del actor para procesar la transacción.';
    END IF;

    IF v_tipo_efecto = 'ENTRADA' THEN
        SET v_saldo_posterior = v_saldo_anterior + NEW.monto;
    ELSE
        SET v_saldo_posterior = v_saldo_anterior - NEW.monto;
    END IF;

    UPDATE billeteras
    SET saldo_disponible = v_saldo_posterior
    WHERE id_billetera = v_id_billetera;

    INSERT INTO movimientos_billetera (
        id_billetera,
        id_transaccion,
        tipo_efecto,
        monto,
        saldo_anterior,
        saldo_posterior,
        concepto,
        fecha
    ) VALUES (
        v_id_billetera,
        NEW.id_transaccion,
        v_tipo_efecto,
        NEW.monto,
        v_saldo_anterior,
        v_saldo_posterior,
        NEW.concepto,
        NEW.fecha
    );
END //

DELIMITER ;

DELIMITER //

-- ==============================================================================
-- PROCEDIMIENTO 1: Aprobación de préstamo con validación atómica y rollback
-- ==============================================================================
CREATE PROCEDURE sp_aprobar_prestamo(IN p_id_solicitud INT)
BEGIN
    DECLARE v_id_solicitante INT;
    DECLARE v_monto_solicitado DECIMAL(12, 2);
    DECLARE v_monto_cubierto DECIMAL(12, 2);
    DECLARE v_monto_total_pagar DECIMAL(12, 2);
    DECLARE v_plazo_meses INT;
    DECLARE v_estado VARCHAR(25);

    DECLARE v_fin_id INT;
    DECLARE v_inv_id INT;
    DECLARE v_monto_inv DECIMAL(12, 2);
    DECLARE v_saldo_actual DECIMAL(12, 2);
    DECLARE v_ya_debitado DECIMAL(12, 2) DEFAULT 0.00;
    DECLARE v_total_comp DECIMAL(12, 2) DEFAULT 0.00;
    DECLARE v_fallo_saldo BOOLEAN DEFAULT FALSE;
    DECLARE v_inv_fallido INT DEFAULT NULL;
    DECLARE v_fin_fallido INT DEFAULT NULL;
    DECLARE v_monto_fallido DECIMAL(12, 2) DEFAULT 0.00;
    DECLARE v_mensaje_error VARCHAR(255);

    DECLARE v_i INT DEFAULT 1;
    DECLARE v_cap_cuota DECIMAL(12, 2);
    DECLARE v_int_cuota DECIMAL(12, 2);
    DECLARE v_tot_cuota DECIMAL(12, 2);
    DECLARE v_interes_total DECIMAL(12, 2);
    DECLARE v_fin_cursor INT DEFAULT 0;

    DECLARE cur_inversionistas CURSOR FOR
        SELECT id_financiamiento, id_inversionista, monto_invertido
        FROM financiamientos
        WHERE id_solicitud = p_id_solicitud AND estado = 'COMPROMETIDO';

    DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_fin_cursor = 1;

    SELECT id_solicitante, monto_solicitado, monto_cubierto, monto_total_pagar, plazo_meses, estado
    INTO v_id_solicitante, v_monto_solicitado, v_monto_cubierto, v_monto_total_pagar, v_plazo_meses, v_estado
    FROM solicitudes_prestamo
    WHERE id_solicitud = p_id_solicitud;

    IF v_estado NOT IN ('PENDIENTE', 'EN_FINANCIAMIENTO') THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'El préstamo no se encuentra en estado pendiente o en financiamiento.';
    END IF;

    IF v_monto_cubierto < v_monto_solicitado THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Aún falta capital por cubrir para poder aprobar este préstamo.';
    END IF;

    START TRANSACTION;

    OPEN cur_inversionistas;
    bucle_validacion: LOOP
        FETCH cur_inversionistas INTO v_fin_id, v_inv_id, v_monto_inv;
        IF v_fin_cursor = 1 THEN
            LEAVE bucle_validacion;
        END IF;

        SELECT COALESCE(SUM(monto), 0.00) INTO v_ya_debitado
        FROM transacciones
        WHERE id_usuario = v_inv_id
          AND id_solicitud = p_id_solicitud
          AND tipo_operacion = 'FINANCIAMIENTO';

        SELECT COALESCE(SUM(monto_invertido), 0.00) INTO v_total_comp
        FROM financiamientos
        WHERE id_solicitud = p_id_solicitud
          AND id_inversionista = v_inv_id
          AND estado IN ('COMPROMETIDO', 'ACTIVO');

        IF v_ya_debitado < v_total_comp THEN
            SELECT saldo_disponible INTO v_saldo_actual
            FROM billeteras
            WHERE id_usuario = v_inv_id
            FOR UPDATE;

            IF v_saldo_actual < v_monto_inv THEN
                SET v_fallo_saldo = TRUE;
                SET v_inv_fallido = v_inv_id;
                SET v_fin_fallido = v_fin_id;
                SET v_monto_fallido = v_monto_inv;
                LEAVE bucle_validacion;
            END IF;

            -- Debita al inversionista (dispara trg_transacciones_after_insert)
            INSERT INTO transacciones (id_usuario, id_solicitud, tipo_operacion, monto, concepto)
            VALUES (
                v_inv_id,
                p_id_solicitud,
                'FINANCIAMIENTO',
                v_monto_inv,
                CONCAT('Desembolso de inversión comprometida - Solicitud #', p_id_solicitud)
            );
        END IF;

        UPDATE financiamientos
        SET estado = 'ACTIVO'
        WHERE id_financiamiento = v_fin_id;
    END LOOP;
    CLOSE cur_inversionistas;

    -- Si algún inversionista dejó de tener saldo: ROLLBACK + retiro del inversionista + alerta
    IF v_fallo_saldo THEN
        ROLLBACK;

        UPDATE financiamientos
        SET estado = 'CANCELADO_SIN_SALDO'
        WHERE id_financiamiento = v_fin_fallido;

        UPDATE solicitudes_prestamo
        SET monto_cubierto = monto_cubierto - v_monto_fallido,
            estado = 'EN_FINANCIAMIENTO'
        WHERE id_solicitud = p_id_solicitud;

        SET v_mensaje_error = CONCAT(
            'ROLLBACK EJECUTADO: El inversionista ID ', v_inv_fallido,
            ' no posee saldo suficiente ($', v_monto_fallido,
            '). Ha sido retirado de la solicitud #', p_id_solicitud, '.'
        );
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_mensaje_error;
    END IF;

    -- Acredita el capital completo en la billetera del solicitante
    INSERT INTO transacciones (id_usuario, id_solicitud, tipo_operacion, monto, concepto)
    VALUES (
        v_id_solicitante,
        p_id_solicitud,
        'DESEMBOLSO_PRESTAMO',
        v_monto_solicitado,
        CONCAT('Desembolso de préstamo aprobado - Solicitud #', p_id_solicitud)
    );

    -- Actualiza estado del préstamo y genera código de contrato
    UPDATE solicitudes_prestamo
    SET estado = 'APROBADO',
        fecha_aprobacion = NOW(),
        codigo_contrato = CONCAT('CTR-', YEAR(NOW()), '-', LPAD(p_id_solicitud, 5, '0'))
    WHERE id_solicitud = p_id_solicitud;

    -- Genera el cronograma de cuotas mensuales
    SET v_interes_total = v_monto_total_pagar - v_monto_solicitado;
    SET v_cap_cuota = ROUND(v_monto_solicitado / v_plazo_meses, 2);
    SET v_int_cuota = ROUND(v_interes_total / v_plazo_meses, 2);

    WHILE v_i <= v_plazo_meses DO
        -- Ajuste de redondeo en la última cuota
        IF v_i = v_plazo_meses THEN
            SET v_cap_cuota = v_monto_solicitado - (v_cap_cuota * (v_plazo_meses - 1));
            SET v_int_cuota = v_interes_total - (v_int_cuota * (v_plazo_meses - 1));
        END IF;
        SET v_tot_cuota = v_cap_cuota + v_int_cuota;

        INSERT INTO cuotas (
            id_solicitud, numero_cuota, abono_capital, pago_interes,
            monto_cuota_total, fecha_vencimiento, estado_cuota
        ) VALUES (
            p_id_solicitud, v_i, v_cap_cuota, v_int_cuota,
            v_tot_cuota, DATE_ADD(CURDATE(), INTERVAL v_i MONTH), 'PENDIENTE'
        );

        SET v_i = v_i + 1;
    END WHILE;

    COMMIT;
END //

-- ==============================================================================
-- PROCEDIMIENTO 2: Pago de cuotas (abono parcial, total o múltiples cuotas)
-- y distribución proporcional automática hacia cada financiamiento activo
-- ==============================================================================
CREATE PROCEDURE sp_pagar_cuotas(
    IN p_id_solicitud INT,
    IN p_monto_pago DECIMAL(12, 2)
)
BEGIN
    DECLARE v_id_solicitante INT;
    DECLARE v_monto_solicitado DECIMAL(12, 2);
    DECLARE v_estado_prestamo VARCHAR(25);
    DECLARE v_saldo_solicitante DECIMAL(12, 2);
    DECLARE v_deuda_total_pendiente DECIMAL(12, 2);

    DECLARE v_id_tx_pago INT;
    DECLARE v_remanente DECIMAL(12, 2);
    DECLARE v_total_aplicado DECIMAL(12, 2);

    DECLARE v_cuota_id INT;
    DECLARE v_cuota_total DECIMAL(12, 2);
    DECLARE v_cuota_mora DECIMAL(12, 2);
    DECLARE v_cuota_pagada DECIMAL(12, 2);
    DECLARE v_saldo_cuota DECIMAL(12, 2);
    DECLARE v_aplicar_ahora DECIMAL(12, 2);
    DECLARE v_nuevo_pagado DECIMAL(12, 2);

    DECLARE v_fin_id INT;
    DECLARE v_inv_id INT;
    DECLARE v_monto_inv DECIMAL(12, 2);
    DECLARE v_importe_bruto DECIMAL(12, 2);
    DECLARE v_comision DECIMAL(12, 2);
    DECLARE v_importe_neto DECIMAL(12, 2);
    DECLARE v_id_tx_dist INT;

    DECLARE v_cuotas_restantes INT;
    DECLARE v_admin_id INT DEFAULT NULL;
    DECLARE v_fin_cursor INT DEFAULT 0;

    DECLARE cur_cuotas CURSOR FOR
        SELECT id_cuota, monto_cuota_total, monto_mora, monto_pagado
        FROM cuotas
        WHERE id_solicitud = p_id_solicitud
          AND estado_cuota IN ('PENDIENTE', 'PARCIAL', 'VENCIDA')
        ORDER BY numero_cuota ASC
        FOR UPDATE;

    DECLARE cur_financiamientos CURSOR FOR
        SELECT id_financiamiento, id_inversionista, monto_invertido
        FROM financiamientos
        WHERE id_solicitud = p_id_solicitud AND estado = 'ACTIVO';

    DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_fin_cursor = 1;

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    IF p_monto_pago <= 0 THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'El monto del pago debe ser mayor a cero.';
    END IF;

    SELECT id_solicitante, monto_solicitado, estado
    INTO v_id_solicitante, v_monto_solicitado, v_estado_prestamo
    FROM solicitudes_prestamo
    WHERE id_solicitud = p_id_solicitud;

    IF v_estado_prestamo <> 'APROBADO' THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Solo se pueden registrar pagos sobre préstamos aprobados activos.';
    END IF;

    SELECT COALESCE(SUM((monto_cuota_total + monto_mora) - monto_pagado), 0.00)
    INTO v_deuda_total_pendiente
    FROM cuotas
    WHERE id_solicitud = p_id_solicitud
      AND estado_cuota IN ('PENDIENTE', 'PARCIAL', 'VENCIDA');

    IF v_deuda_total_pendiente <= 0 THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Este préstamo no posee cuotas pendientes por pagar.';
    END IF;

    IF p_monto_pago > v_deuda_total_pendiente THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'El monto ingresado supera la deuda total pendiente del préstamo.';
    END IF;

    START TRANSACTION;

    SELECT saldo_disponible INTO v_saldo_solicitante
    FROM billeteras
    WHERE id_usuario = v_id_solicitante
    FOR UPDATE;

    IF v_saldo_solicitante < p_monto_pago THEN
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Saldo insuficiente en la billetera del solicitante para efectuar el pago.';
    END IF;

    -- 1. Registrar transacción de salida del solicitante (actualiza billetera vía trigger)
    INSERT INTO transacciones (id_usuario, id_solicitud, tipo_operacion, monto, concepto)
    VALUES (
        v_id_solicitante,
        p_id_solicitud,
        'PAGO_CUOTA',
        p_monto_pago,
        CONCAT('Pago/Abono a cuotas - Solicitud #', p_id_solicitud)
    );
    SET v_id_tx_pago = LAST_INSERT_ID();

    -- 2. Aplicar el pago en cascada a una o varias cuotas pendientes/parciales
    SET v_remanente = p_monto_pago;
    OPEN cur_cuotas;
    bucle_cuotas: LOOP
        FETCH cur_cuotas INTO v_cuota_id, v_cuota_total, v_cuota_mora, v_cuota_pagada;
        IF v_fin_cursor = 1 OR v_remanente <= 0 THEN
            LEAVE bucle_cuotas;
        END IF;

        SET v_saldo_cuota = (v_cuota_total + v_cuota_mora) - v_cuota_pagada;
        SET v_aplicar_ahora = LEAST(v_remanente, v_saldo_cuota);
        -- Se calcula primero en una variable: MySQL evalúa las asignaciones del UPDATE
        -- de izquierda a derecha y, sin esto, un abono parcial marcaría la cuota PAGADA.
        SET v_nuevo_pagado = v_cuota_pagada + v_aplicar_ahora;

        UPDATE cuotas
        SET monto_pagado = v_nuevo_pagado,
            estado_cuota = IF(v_nuevo_pagado >= (v_cuota_total + v_cuota_mora), 'PAGADA', 'PARCIAL'),
            fecha_pago = IF(v_nuevo_pagado >= (v_cuota_total + v_cuota_mora), NOW(), fecha_pago)
        WHERE id_cuota = v_cuota_id;

        INSERT INTO detalle_pago_cuotas (id_transaccion, id_cuota, monto_aplicado)
        VALUES (v_id_tx_pago, v_cuota_id, v_aplicar_ahora);

        SET v_remanente = v_remanente - v_aplicar_ahora;
    END LOOP;
    CLOSE cur_cuotas;

    SET v_total_aplicado = p_monto_pago - v_remanente;

    -- 3. Repartir proporcionalmente a cada inversionista usando la función de reparto
    SELECT id_usuario INTO v_admin_id
    FROM usuarios
    WHERE rol = 'ADMIN'
    ORDER BY id_usuario ASC
    LIMIT 1;

    SET v_fin_cursor = 0;
    OPEN cur_financiamientos;
    bucle_reparto: LOOP
        FETCH cur_financiamientos INTO v_fin_id, v_inv_id, v_monto_inv;
        IF v_fin_cursor = 1 THEN
            LEAVE bucle_reparto;
        END IF;

        SET v_importe_bruto = fn_calcular_reparto_inversionista(
            v_total_aplicado,
            v_monto_inv,
            v_monto_solicitado
        );
        SET v_comision = ROUND(v_importe_bruto * 0.02, 2); -- 2% comisión de plataforma
        SET v_importe_neto = v_importe_bruto - v_comision;

        -- Acredita el neto en la billetera del inversionista (actualiza billetera vía trigger)
        INSERT INTO transacciones (id_usuario, id_solicitud, tipo_operacion, monto, concepto)
        VALUES (
            v_inv_id,
            p_id_solicitud,
            'DISTRIBUCION_INVERSION',
            v_importe_neto,
            CONCAT('Retorno por pago de cuota - Financiamiento #', v_fin_id)
        );
        SET v_id_tx_dist = LAST_INSERT_ID();

        -- Registra el detalle de distribución ligado directamente al financiamiento
        INSERT INTO distribuciones (
            id_transaccion, id_financiamiento, importe_bruto, descuento_comision, importe_neto
        ) VALUES (
            v_id_tx_dist, v_fin_id, v_importe_bruto, v_comision, v_importe_neto
        );

        -- Acredita la comisión retenida (2%) a la cuenta administrativa de la plataforma
        IF v_comision > 0 AND v_admin_id IS NOT NULL THEN
            INSERT INTO transacciones (id_usuario, id_solicitud, tipo_operacion, monto, concepto)
            VALUES (
                v_admin_id,
                p_id_solicitud,
                'COMISION_PLATAFORMA',
                v_comision,
                CONCAT('Comisión plataforma 2% - Financiamiento #', v_fin_id)
            );
        END IF;
    END LOOP;
    CLOSE cur_financiamientos;

    -- 4. Verificar si todas las cuotas quedaron saldadas para cerrar el préstamo
    SELECT COUNT(*) INTO v_cuotas_restantes
    FROM cuotas
    WHERE id_solicitud = p_id_solicitud AND estado_cuota <> 'PAGADA';

    IF v_cuotas_restantes = 0 THEN
        UPDATE solicitudes_prestamo
        SET estado = 'FINALIZADO'
        WHERE id_solicitud = p_id_solicitud;

        UPDATE financiamientos
        SET estado = 'LIQUIDADO'
        WHERE id_solicitud = p_id_solicitud AND estado = 'ACTIVO';
    END IF;

    COMMIT;
END //

DELIMITER ;
