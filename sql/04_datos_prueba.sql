SET NAMES utf8mb4;

USE sistema_prestamos;

-- ==============================================================================
-- 1. MÉTODOS DE PAGO SOPORTADOS POR LA PLATAFORMA (Catálogo cerrado)
-- ==============================================================================
INSERT INTO metodos_plataforma (nombre, tipo, activo) VALUES
('Pago Móvil Interbancario', 'PAGO_MOVIL', TRUE),
('Transferencia Bancaria Nacional', 'TRANSFERENCIA', TRUE),
('Zelle / Divisa Digital', 'DIVISA_DIGITAL', TRUE),
('Tarjeta de Débito / Crédito', 'TARJETA', TRUE);

-- ==============================================================================
-- 2. USUARIOS (SOLICITANTES, INVERSIONISTAS Y ADMIN)
-- El trigger trg_usuarios_after_insert crea sus billeteras automáticamente en $0.00
--
-- Contraseñas de prueba (texto plano) para cuando se implemente el login:
--   admin_sys   -> admin123
--   juan_sol    -> juan123
--   gris_sol    -> gris123
--   roand_inv   -> roand123
--   gabriel_inv -> gabriel123
--   carlos_inv  -> carlos123
--
-- Hashes generados con Werkzeug: PBKDF2-SHA256, 1.000.000 iteraciones + salt aleatorio.
-- Verificación: from werkzeug.security import check_password_hash
--               check_password_hash(password_hash, password_plana)
-- ==============================================================================
INSERT INTO usuarios (username, nombres, apellidos, numero_telefonico, email, password_hash, rol, clasificacion_riesgo) VALUES
('admin_sys', 'Administrador', 'Plataforma', '04120000001', 'admin@prestamos.com', 'pbkdf2:sha256:1000000$Dsc8pluVKo1E4pkI$0b35a62bd318a8144b1ddfd6f793a6e202a3de50bb5ca96bb84ca272a6933b66', 'ADMIN', 'A'),
('juan_sol', 'Juan Francisco', 'Pérez', '04141112233', 'juan@correo.com', 'pbkdf2:sha256:1000000$wDNP2ZjtYjqVsweo$c22da5209b5b069d8733e3b0df6d9ea64cf7b8510dd768bd4dbcc017e21e3f73', 'SOLICITANTE', 'A'),
('gris_sol', 'Gris', 'Martínez', '04122223344', 'gris@correo.com', 'pbkdf2:sha256:1000000$FHeYjCIEEmVuqFap$3d85dfc5e317153bc5b158a33c5fcc8e27d469f93f5ad10c63204f3a17045c23', 'SOLICITANTE', 'C'),
('roand_inv', 'Roand', 'Gómez', '04163334455', 'roand@correo.com', 'pbkdf2:sha256:1000000$c650xnlxWK0YUCzu$6d8607a652460835125517c5b4c5993f9ae8cefa301b7fc012569ca970663d8a', 'INVERSIONISTA', 'A'),
('gabriel_inv', 'Gabriel', 'Carneiro', '04244445566', 'gabriel@correo.com', 'pbkdf2:sha256:1000000$HE9GlR1I4omgDq0G$133d538cb37a4e0d710ee2d075057f0ef534b1e3fa69935ae4d0fa9602804135', 'INVERSIONISTA', 'A'),
('carlos_inv', 'Carlos', 'Rivas', '04125556677', 'carlos@correo.com', 'pbkdf2:sha256:1000000$hLLWmeoZmBeOLhpD$d05e39e667fc3a8436b469d0dab77a0099784ca43b70c75518dfa38c7e7bfffa', 'INVERSIONISTA', 'B');

-- Verificaciones KYC aprobadas
INSERT INTO verificaciones (id_usuario, estado_verificacion, fecha_verificacion, numero_cedula, nacionalidad, direccion, img_documento, img_domicilio, img_biometrico) VALUES
(2, 'APROBADA', NOW(), 'V-28111222', 'Venezolana', 'Porlamar, Nueva Esparta', 'doc_2.jpg', 'dom_2.jpg', 'bio_2.jpg'),
(3, 'APROBADA', NOW(), 'V-29222333', 'Venezolana', 'Pampatar, Nueva Esparta', 'doc_3.jpg', 'dom_3.jpg', 'bio_3.jpg'),
(4, 'APROBADA', NOW(), 'V-27333444', 'Venezolana', 'La Asunción, Nueva Esparta', 'doc_4.jpg', 'dom_4.jpg', 'bio_4.jpg'),
(5, 'APROBADA', NOW(), 'V-30444555', 'Venezolana', 'Punta de Piedras, Nueva Esparta', 'doc_5.jpg', 'dom_5.jpg', 'bio_5.jpg'),
(6, 'APROBADA', NOW(), 'V-26555666', 'Venezolana', 'Juan Griego, Nueva Esparta', 'doc_6.jpg', 'dom_6.jpg', 'bio_6.jpg');

-- ==============================================================================
-- 3. MÉTODOS DE PAGO REGISTRADOS POR USUARIO (Atados al catálogo de plataforma)
-- ==============================================================================
INSERT INTO metodos_pago_usuario (id_usuario, id_metodo_plataforma, token_pago, token_cobro, es_principal, detalles) VALUES
(2, 1, 'TOK-PM-002', 'COB-PM-002', TRUE, 'Pago Móvil 0414-1112233 - Banesco'),
(3, 2, 'TOK-TR-003', 'COB-TR-003', TRUE, 'Cuenta Corriente 0102-XXXX-8899 - BDV'),
(4, 3, 'TOK-ZL-004', 'COB-ZL-004', TRUE, 'Zelle roand.inv@email.com'),
(5, 1, 'TOK-PM-005', 'COB-PM-005', TRUE, 'Pago Móvil 0424-4445566 - Mercantil'),
(6, 3, 'TOK-ZL-006', 'COB-ZL-006', TRUE, 'Zelle carlos.r@email.com');

-- ==============================================================================
-- 4. RECARGAS INICIALES DE BILLETERA (Disparan trg_transacciones_after_insert)
-- ==============================================================================
INSERT INTO transacciones (id_usuario, id_metodo_usuario, tipo_operacion, monto, concepto) VALUES
(2, 1, 'RECARGA_BILLETERA', 300.00, 'Recarga inicial solicitante Juan'),
(3, 2, 'RECARGA_BILLETERA', 150.00, 'Recarga inicial solicitante Gris'),
(4, 3, 'RECARGA_BILLETERA', 2500.00, 'Fondeo capital inversionista Roand'),
(5, 4, 'RECARGA_BILLETERA', 2000.00, 'Fondeo capital inversionista Gabriel'),
(6, 5, 'RECARGA_BILLETERA', 400.00, 'Fondeo capital inversionista Carlos');

-- ==============================================================================
-- 5. PRÉSTAMO #1: Fondeado, Aprobado y con un abono parcial de prueba
-- ==============================================================================
-- Juan (Riesgo A -> 8% anual). Trigger calcula tasa y monto_total_pagar automáticamente
INSERT INTO solicitudes_prestamo (id_solicitante, monto_solicitado, plazo_meses, proposito)
VALUES (2, 1000.00, 4, 'Compra de equipos de desarrollo y servidor');

-- Roand aporta $600 (60%) y Gabriel aporta $400 (40%)
INSERT INTO financiamientos (id_solicitud, id_inversionista, monto_invertido) VALUES
(1, 4, 600.00),
(1, 5, 400.00);

-- Ejecutamos procedimiento transaccional de aprobación
CALL sp_aprobar_prestamo(1);

-- Ejecutamos un abono parcial de $150.00 sobre la primera cuota (reparte 60% Roand / 40% Gabriel)
CALL sp_pagar_cuotas(1, 150.00);

-- ==============================================================================
-- 6. PRÉSTAMO #2: Fondeado al 100% y listo para aprobar desde la web o SQL
-- ==============================================================================
-- Gris (Riesgo C -> 18% anual) solicita $800 a 4 meses
INSERT INTO solicitudes_prestamo (id_solicitante, monto_solicitado, plazo_meses, proposito)
VALUES (3, 800.00, 4, 'Ampliación de inventario comercial');

INSERT INTO financiamientos (id_solicitud, id_inversionista, monto_invertido) VALUES
(2, 4, 500.00),
(2, 5, 300.00);

-- ==============================================================================
-- 7. PRÉSTAMO #3: Escenario preparado para demostrar ROLLBACK por saldo insuficiente
-- Carlos (ID 6) tiene $400 en billetera y compromete $400 aquí, pero si luego retira
-- saldo antes de aprobar el préstamo #3, sp_aprobar_prestamo hará ROLLBACK y lo retirará.
-- ==============================================================================
INSERT INTO solicitudes_prestamo (id_solicitante, monto_solicitado, plazo_meses, proposito)
VALUES (2, 600.00, 3, 'Capital de trabajo operativo');

INSERT INTO financiamientos (id_solicitud, id_inversionista, monto_invertido) VALUES
(3, 5, 200.00),
(3, 6, 400.00);
