SET NAMES utf8mb4;
-- ==========================================================
-- 1. USUARIOS, ROLES Y VERIFICACIÓN KYC
-- ==========================================================

CREATE TABLE usuarios (
    id_usuario INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    nombres VARCHAR(100) NOT NULL,
    apellidos VARCHAR(100) NOT NULL,
    numero_telefonico VARCHAR(20) NOT NULL,
    email VARCHAR(120) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    rol ENUM('SOLICITANTE', 'INVERSIONISTA', 'ADMIN') NOT NULL,
    clasificacion_riesgo ENUM('A', 'B', 'C', 'D') NOT NULL DEFAULT 'B',
    fecha_creacion DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE verificaciones (
    id_verificacion INT AUTO_INCREMENT PRIMARY KEY,
    id_usuario INT NOT NULL UNIQUE,
    estado_verificacion ENUM('PENDIENTE', 'APROBADA', 'RECHAZADA') NOT NULL DEFAULT 'PENDIENTE',
    fecha_verificacion DATETIME NULL,
    numero_cedula VARCHAR(25) NOT NULL UNIQUE,
    nacionalidad VARCHAR(50) NOT NULL,
    direccion TEXT NOT NULL,
    img_documento VARCHAR(255) NOT NULL,
    img_domicilio VARCHAR(255) NOT NULL,
    img_biometrico VARCHAR(255) NOT NULL,
    CONSTRAINT fk_verificacion_usuario FOREIGN KEY (id_usuario) REFERENCES usuarios(id_usuario)
);

-- ==========================================================
-- 2. MÉTODOS DE PAGO DE LA PLATAFORMA Y BILLETERA DIGITAL
-- ==========================================================

CREATE TABLE metodos_plataforma (
    id_metodo_plataforma INT AUTO_INCREMENT PRIMARY KEY,
    nombre VARCHAR(60) NOT NULL UNIQUE,
    tipo ENUM('TRANSFERENCIA', 'PAGO_MOVIL', 'DIVISA_DIGITAL', 'TARJETA') NOT NULL,
    activo BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE metodos_pago_usuario (
    id_metodo_usuario INT AUTO_INCREMENT PRIMARY KEY,
    id_usuario INT NOT NULL,
    id_metodo_plataforma INT NOT NULL,
    token_pago VARCHAR(150) NULL,
    token_cobro VARCHAR(150) NULL,
    es_principal BOOLEAN NOT NULL DEFAULT FALSE,
    detalles VARCHAR(255) NOT NULL,
    CONSTRAINT fk_mpu_usuario FOREIGN KEY (id_usuario) REFERENCES usuarios(id_usuario),
    CONSTRAINT fk_mpu_plataforma FOREIGN KEY (id_metodo_plataforma) REFERENCES metodos_plataforma(id_metodo_plataforma)
);

CREATE TABLE billeteras (
    id_billetera INT AUTO_INCREMENT PRIMARY KEY,
    id_usuario INT NOT NULL UNIQUE,
    saldo_disponible DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    fecha_actualizacion DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT chk_saldo_no_negativo CHECK (saldo_disponible >= 0),
    CONSTRAINT fk_billetera_usuario FOREIGN KEY (id_usuario) REFERENCES usuarios(id_usuario)
);

-- ==========================================================
-- 3. SOLICITUDES DE PRÉSTAMO, FINANCIAMIENTOS Y CUOTAS
-- ==========================================================

CREATE TABLE solicitudes_prestamo (
    id_solicitud INT AUTO_INCREMENT PRIMARY KEY,
    id_solicitante INT NOT NULL,
    monto_solicitado DECIMAL(12, 2) NOT NULL,
    monto_cubierto DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    tasa_interes DECIMAL(5, 2) NOT NULL,
    monto_total_pagar DECIMAL(12, 2) NOT NULL,
    plazo_meses INT NOT NULL,
    proposito VARCHAR(255) NOT NULL,
    codigo_contrato VARCHAR(50) NULL UNIQUE,
    estado ENUM('PENDIENTE', 'EN_FINANCIAMIENTO', 'APROBADO', 'RECHAZADO', 'FINALIZADO', 'CANCELADO') NOT NULL DEFAULT 'PENDIENTE',
    fecha_solicitud DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_aprobacion DATETIME NULL,
    CONSTRAINT fk_solicitud_usuario FOREIGN KEY (id_solicitante) REFERENCES usuarios(id_usuario)
);

CREATE TABLE financiamientos (
    id_financiamiento INT AUTO_INCREMENT PRIMARY KEY,
    id_solicitud INT NOT NULL,
    id_inversionista INT NOT NULL,
    monto_invertido DECIMAL(12, 2) NOT NULL,
    porcentaje_participacion DECIMAL(7, 4) NOT NULL,
    estado ENUM('COMPROMETIDO', 'ACTIVO', 'CANCELADO_SIN_SALDO', 'LIQUIDADO') NOT NULL DEFAULT 'COMPROMETIDO',
    fecha_financiamiento DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_fin_solicitud FOREIGN KEY (id_solicitud) REFERENCES solicitudes_prestamo(id_solicitud),
    CONSTRAINT fk_fin_inversionista FOREIGN KEY (id_inversionista) REFERENCES usuarios(id_usuario)
);

CREATE TABLE cuotas (
    id_cuota INT AUTO_INCREMENT PRIMARY KEY,
    id_solicitud INT NOT NULL,
    numero_cuota INT NOT NULL,
    abono_capital DECIMAL(12, 2) NOT NULL,
    pago_interes DECIMAL(12, 2) NOT NULL,
    monto_mora DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    monto_cuota_total DECIMAL(12, 2) NOT NULL,
    monto_pagado DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
    fecha_vencimiento DATE NOT NULL,
    fecha_pago DATETIME NULL,
    estado_cuota ENUM('PENDIENTE', 'PARCIAL', 'PAGADA', 'VENCIDA') NOT NULL DEFAULT 'PENDIENTE',
    CONSTRAINT fk_cuota_solicitud FOREIGN KEY (id_solicitud) REFERENCES solicitudes_prestamo(id_solicitud)
);

-- ==========================================================
-- 4. TRANSACCIONES, DISTRIBUCIONES Y TRAZABILIDAD DE BILLETERA
-- ==========================================================

CREATE TABLE transacciones (
    id_transaccion INT AUTO_INCREMENT PRIMARY KEY,
    id_usuario INT NOT NULL,
    id_metodo_usuario INT NULL,
    id_solicitud INT NULL,
    tipo_operacion ENUM(
        'RECARGA_BILLETERA',
        'RETIRO_BILLETERA',
        'FINANCIAMIENTO',
        'DESEMBOLSO_PRESTAMO',
        'PAGO_CUOTA',
        'DISTRIBUCION_INVERSION',
        'COMISION_PLATAFORMA'
    ) NOT NULL,
    monto DECIMAL(12, 2) NOT NULL,
    concepto VARCHAR(255) NOT NULL,
    fecha DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_tx_usuario FOREIGN KEY (id_usuario) REFERENCES usuarios(id_usuario),
    CONSTRAINT fk_tx_metodo FOREIGN KEY (id_metodo_usuario) REFERENCES metodos_pago_usuario(id_metodo_usuario),
    CONSTRAINT fk_tx_solicitud FOREIGN KEY (id_solicitud) REFERENCES solicitudes_prestamo(id_solicitud)
);

CREATE TABLE detalle_pago_cuotas (
    id_detalle INT AUTO_INCREMENT PRIMARY KEY,
    id_transaccion INT NOT NULL,
    id_cuota INT NOT NULL,
    monto_aplicado DECIMAL(12, 2) NOT NULL,
    CONSTRAINT fk_dpc_transaccion FOREIGN KEY (id_transaccion) REFERENCES transacciones(id_transaccion),
    CONSTRAINT fk_dpc_cuota FOREIGN KEY (id_cuota) REFERENCES cuotas(id_cuota)
);

CREATE TABLE distribuciones (
    id_distribucion INT AUTO_INCREMENT PRIMARY KEY,
    id_transaccion INT NOT NULL,
    id_financiamiento INT NOT NULL,
    importe_bruto DECIMAL(12, 2) NOT NULL,
    descuento_comision DECIMAL(12, 2) NOT NULL,
    importe_neto DECIMAL(12, 2) NOT NULL,
    fecha_distribucion DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_dist_transaccion FOREIGN KEY (id_transaccion) REFERENCES transacciones(id_transaccion),
    CONSTRAINT fk_dist_financiamiento FOREIGN KEY (id_financiamiento) REFERENCES financiamientos(id_financiamiento)
);

CREATE TABLE movimientos_billetera (
    id_movimiento INT AUTO_INCREMENT PRIMARY KEY,
    id_billetera INT NOT NULL,
    id_transaccion INT NOT NULL,
    tipo_efecto ENUM('ENTRADA', 'SALIDA') NOT NULL,
    monto DECIMAL(12, 2) NOT NULL,
    saldo_anterior DECIMAL(12, 2) NOT NULL,
    saldo_posterior DECIMAL(12, 2) NOT NULL,
    concepto VARCHAR(255) NOT NULL,
    fecha DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_mov_billetera FOREIGN KEY (id_billetera) REFERENCES billeteras(id_billetera),
    CONSTRAINT fk_mov_transaccion FOREIGN KEY (id_transaccion) REFERENCES transacciones(id_transaccion)
);
