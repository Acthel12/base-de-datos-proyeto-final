  let actorActual = null;

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, { credentials: "same-origin", ...options });
    if (res.status === 401) {
      mostrarLogin();
      throw new Error("Sesión expirada");
    }
    return res;
  }

  function mostrarLogin() {
    document.body.classList.add("auth-pending");
    document.body.classList.remove("register-pending");
    const loginScreen = document.getElementById("loginScreen");
    const registerScreen = document.getElementById("registerScreen");
    if (loginScreen) loginScreen.hidden = false;
    if (registerScreen) registerScreen.hidden = true;
    const loginError = document.getElementById("loginError");
    if (loginError) loginError.textContent = "";
    const registerError = document.getElementById("registerError");
    if (registerError) registerError.textContent = "";
    const input = document.getElementById("loginUsuario");
    if (input) input.focus();
  }

  function mostrarRegistro() {
    document.body.classList.add("auth-pending", "register-pending");
    const loginScreen = document.getElementById("loginScreen");
    const registerScreen = document.getElementById("registerScreen");
    if (loginScreen) loginScreen.hidden = true;
    if (registerScreen) registerScreen.hidden = false;
    const loginError = document.getElementById("loginError");
    if (loginError) loginError.textContent = "";
    const registerError = document.getElementById("registerError");
    if (registerError) registerError.textContent = "";

    const rolSugerido = new URLSearchParams(window.location.search).get("rol");
    const selectorRol = document.getElementById("regRol");
    if (selectorRol && ["SOLICITANTE", "INVERSIONISTA"].includes(rolSugerido)) {
      selectorRol.value = rolSugerido;
    }

    const input = document.getElementById("regNombres");
    if (input) input.focus();
  }

  function mostrarAlerta(mensaje, esOk = true) {
    const el = document.getElementById("alertaGlobal");
    el.textContent = mensaje;
    el.className = "alert " + (esOk ? "ok" : "err");
    setTimeout(() => { el.className = "alert"; }, 7000);
  }

  function badgeEstado(texto) {
    if (!texto) return "-";
    const cls = "b-" + texto.toLowerCase();
    return `<span class="badge ${cls}">${texto}</span>`;
  }

  function fmtDinero(valor) {
    return `$${Number(valor || 0).toFixed(2)}`;
  }

  function saldoPendienteCuota(c) {
    const total = Number(c.monto_cuota_total || 0) + Number(c.monto_mora || 0);
    return Math.max(total - Number(c.monto_pagado || 0), 0);
  }

  function abrirTab(tabId, btn) {
    const panel = document.getElementById(tabId);
    if (!panel || panel.hidden) return;
    document.querySelectorAll(".tab-panel").forEach(p => p.classList.remove("active"));
    document.querySelectorAll("nav button").forEach(b => b.classList.remove("active"));
    panel.classList.add("active");
    btn.classList.add("active");
  }

  function mostrarInicioSinSesion() {
    const quiereRegistro = new URLSearchParams(window.location.search).get("registro") === "1";
    if (quiereRegistro) mostrarRegistro();
    else mostrarLogin();
  }

  async function init() {
    try {
      const res = await fetch("/api/sesion", { credentials: "same-origin" });
      if (!res.ok) {
        mostrarInicioSinSesion();
        return;
      }
      const data = await res.json();
      await entrarConUsuario(data.usuario);
    } catch (e) {
      mostrarInicioSinSesion();
    }
  }

  async function iniciarSesion(event) {
    event.preventDefault();
    const username = document.getElementById("loginUsuario").value.trim();
    const password = document.getElementById("loginPassword").value;
    const errorEl = document.getElementById("loginError");
    const boton = document.getElementById("loginBtn");

    if (boton.disabled) return;
    errorEl.textContent = "";
    boton.disabled = true;

    try {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password })
      });
      const data = await res.json();

      if (!res.ok || !data.ok) {
        errorEl.textContent = data.error || "No se pudo iniciar sesión";
        return;
      }

      document.getElementById("loginPassword").value = "";
      await entrarConUsuario(data.usuario);
    } catch (e) {
      errorEl.textContent = "Error de conexión con el servidor";
    } finally {
      boton.disabled = false;
    }
  }

  async function registrarUsuario(event) {
    event.preventDefault();
    const errorEl = document.getElementById("registerError");
    const boton = document.getElementById("registerBtn");
    if (boton.disabled) return;

    const password = document.getElementById("regPassword").value;
    const confirmacion = document.getElementById("regConfirmar").value;
    if (password !== confirmacion) {
      errorEl.textContent = "Las contraseñas no coinciden";
      return;
    }

    const datos = {
      username: document.getElementById("regUsuario").value.trim(),
      nombres: document.getElementById("regNombres").value.trim(),
      apellidos: document.getElementById("regApellidos").value.trim(),
      numero_telefonico: document.getElementById("regTelefono").value.trim(),
      email: document.getElementById("regEmail").value.trim(),
      rol: document.getElementById("regRol").value,
      password: password,
      confirmar_password: confirmacion,
      numero_cedula: document.getElementById("regCedula").value.trim(),
      nacionalidad: document.getElementById("regNacionalidad").value.trim(),
      direccion: document.getElementById("regDireccion").value.trim()
    };

    errorEl.textContent = "";
    boton.disabled = true;

    try {
      const res = await fetch("/api/registro", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(datos),
        credentials: "same-origin"
      });
      const data = await res.json();

      if (!res.ok || !data.ok) {
        errorEl.textContent = data.error || "No se pudo crear la cuenta";
        return;
      }

      document.getElementById("registerForm").reset();
      await entrarConUsuario(data.usuario);
      if (window.location.search) {
        window.history.replaceState({}, "", window.location.pathname);
      }
      mostrarAlerta(data.mensaje || "Cuenta creada correctamente", true);
    } catch (e) {
      errorEl.textContent = "Error de conexión con el servidor";
    } finally {
      boton.disabled = false;
    }
  }

  async function entrarConUsuario(usuario) {
    actorActual = usuario;
    document.body.classList.remove("auth-pending", "register-pending");
    document.getElementById("loginError").textContent = "";

    aplicarPermisosUI();
    actualizarSaldoEnPantalla(usuario.saldo_disponible || 0);
    await cargarMetodosUsuario();
    await refrescarTodo();
  }

  async function cerrarSesion() {
    try {
      await fetch("/api/logout", { method: "POST", credentials: "same-origin" });
    } catch (e) {
      // La sesión local se limpia aunque falle la petición.
    }
    actorActual = null;
    document.getElementById("loginUsuario").value = "";
    document.getElementById("loginPassword").value = "";
    document.getElementById("usuarioHeader").textContent = "—";
    document.getElementById("usuarioRol").textContent = "Sin sesión";
    document.getElementById("avatarUsuario").textContent = "—";
    actualizarSaldoEnPantalla(0);
    mostrarLogin();
  }

  function actualizarSaldoEnPantalla(valor) {
    const texto = `$${Number(valor).toFixed(2)}`;
    const header = document.getElementById("saldoHeader");
    const hero = document.getElementById("saldoHero");
    if (header) header.textContent = texto;
    if (hero) hero.textContent = texto;
  }

  function iniciales(nombre) {
    return (nombre || "")
      .split(" ")
      .filter(Boolean)
      .slice(0, 2)
      .map(p => p[0])
      .join("")
      .toUpperCase() || "—";
  }

  function aplicarPermisosUI() {
    if (!actorActual) return;
    document.querySelector("nav").hidden = true;
    document.getElementById("tab-billetera").hidden = true;
    const rol = actorActual.rol;
    const etiquetasRol = {
      ADMIN: "Administrador",
      SOLICITANTE: "Solicitante",
      INVERSIONISTA: "Inversionista"
    };
    const tabsPorRol = {
      ADMIN: ["tab-billetera", "tab-solicitudes", "tab-pagos", "tab-historiales", "tab-reportes"],
      SOLICITANTE: ["tab-billetera", "tab-solicitudes", "tab-pagos", "tab-historiales", "tab-reportes"],
      INVERSIONISTA: ["tab-billetera", "tab-solicitudes", "tab-historiales", "tab-reportes"]
    };
    const permitidos = tabsPorRol[rol] || ["tab-billetera"];

    document.getElementById("usuarioHeader").textContent = actorActual.nombre_completo;
    document.getElementById("usuarioRol").textContent = etiquetasRol[rol] || rol;
    document.getElementById("avatarUsuario").textContent = iniciales(actorActual.nombre_completo);
    document.getElementById("cardCrearSolicitud").hidden = rol !== "SOLICITANTE";
    document.getElementById("cardInvertir").hidden = rol !== "INVERSIONISTA";
    document.getElementById("cardSolicitudesAbiertas").hidden = rol === "SOLICITANTE";
    document.getElementById("btnVerTodosMov").hidden = rol !== "ADMIN";

    document.querySelector("nav").hidden = false;
    document.getElementById("tab-billetera").hidden = false;
    document.querySelectorAll("nav button").forEach(btn => {
      const permitido = permitidos.includes(btn.dataset.tab);
      btn.hidden = !permitido;
      if (!permitido) btn.classList.remove("active");
    });
    document.querySelectorAll(".tab-panel").forEach(panel => {
      const permitido = permitidos.includes(panel.id);
      panel.hidden = !permitido;
      if (!permitido) panel.classList.remove("active");
    });

    if (!document.querySelector(".tab-panel.active:not([hidden])")) {
      const primero = document.querySelector("nav button:not([hidden])");
      if (primero) abrirTab(primero.dataset.tab, primero);
    }
    document.getElementById("cardHistPrestamos").hidden = !(rol === "SOLICITANTE" || rol === "ADMIN");
    document.getElementById("cardHistInversiones").hidden = !(rol === "INVERSIONISTA" || rol === "ADMIN");
    document.getElementById("cardHistPagosRealizados").hidden = !(rol === "SOLICITANTE" || rol === "ADMIN");
    document.getElementById("cardHistPagosRecibidos").hidden = !(rol === "INVERSIONISTA" || rol === "ADMIN");
  }

  async function actualizarSaldoHeader() {
    if (!actorActual) return;
    const res = await apiFetch(`/api/billetera/${actorActual.id_usuario}`);
    const data = await res.json();
    if (data.ok) {
      actualizarSaldoEnPantalla(data.billetera.saldo_disponible);
    }
  }

  async function cargarMetodosUsuario() {
    const res = await apiFetch(`/api/usuarios/${actorActual.id_usuario}/metodos-pago`);
    const data = await res.json();
    const sel = document.getElementById("recargaMetodo");
    if (!data.metodos || data.metodos.length === 0) {
      sel.innerHTML = `<option value="">Sin método externo vinculado</option>`;
    } else {
      sel.innerHTML = data.metodos.map(m =>
        `<option value="${m.id_metodo_usuario}">${m.plataforma} - ${m.detalles}</option>`
      ).join("");
    }
  }

  async function recargarBilletera() {
    const monto = parseFloat(document.getElementById("recargaMonto").value);
    const id_metodo_usuario = document.getElementById("recargaMetodo").value || null;
    const concepto = document.getElementById("recargaConcepto").value;

    const res = await apiFetch("/api/billetera/recargar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id_usuario: actorActual.id_usuario, id_metodo_usuario, monto, concepto })
    });
    const data = await res.json();
    mostrarAlerta(data.ok ? data.mensaje : data.error, data.ok);
    if (data.ok) {
      document.getElementById("recargaMonto").value = "";
      await actualizarSaldoHeader();
      await cargarMovimientos();
    }
  }

  async function cargarMovimientos(todos = false) {
    const params = new URLSearchParams();
    if (!todos && actorActual) params.append("id_usuario", actorActual.id_usuario);
    const efecto = document.getElementById("filtroMovEfecto").value;
    const montoMin = document.getElementById("filtroMovMonto").value;
    const inicio = document.getElementById("filtroMovInicio").value;
    const fin = document.getElementById("filtroMovFin").value;

    if (efecto) params.append("tipo_efecto", efecto);
    if (montoMin) params.append("monto_min", montoMin);
    if (inicio) params.append("fecha_inicio", inicio);
    if (fin) params.append("fecha_fin", fin);

    const res = await apiFetch(`/api/billetera/movimientos?${params.toString()}`);
    const data = await res.json();
    const tbody = document.getElementById("tablaMovimientos");
    tbody.innerHTML = (data.movimientos || []).map(m => `
      <tr>
        <td>#${m.id_transaccion}</td>
        <td>${m.nombre_usuario}</td>
        <td>${m.tipo_operacion}</td>
        <td>${badgeEstado(m.tipo_efecto)}</td>
        <td class="num">$${Number(m.monto).toFixed(2)}</td>
        <td class="num">$${Number(m.saldo_anterior).toFixed(2)}</td>
        <td class="num"><strong>$${Number(m.saldo_posterior).toFixed(2)}</strong></td>
        <td>${m.concepto}</td>
        <td>${m.fecha_movimiento}</td>
        <td><a class="btn btn-outline btn-sm" href="/api/pdf/comprobante/${m.id_transaccion}" target="_blank">PDF</a></td>
      </tr>
    `).join("");
  }

  async function crearSolicitud() {
    const monto_solicitado = parseFloat(document.getElementById("solMonto").value);
    const plazo_meses = parseInt(document.getElementById("solPlazo").value);
    const proposito = document.getElementById("solProposito").value;

    const res = await apiFetch("/api/solicitudes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ monto_solicitado, plazo_meses, proposito })
    });
    const data = await res.json();
    mostrarAlerta(data.ok ? data.mensaje : data.error, data.ok);
    if (data.ok) {
      document.getElementById("solMonto").value = "";
      document.getElementById("solProposito").value = "";
      await refrescarTodo();
    }
  }

  async function cargarSolicitudesPendientes() {
    if (!actorActual || actorActual.rol === "SOLICITANTE") return;
    const res = await apiFetch("/api/solicitudes/pendientes");
    const data = await res.json();
    const lista = data.solicitudes || [];
    const puedeAprobar = actorActual && actorActual.rol === "ADMIN";

    document.getElementById("invSolicitudSelect").innerHTML = lista.map(s =>
      `<option value="${s.id_solicitud}">#${s.id_solicitud} - ${s.nombre_solicitante} (Falta $${Number(s.monto_faltante).toFixed(2)})</option>`
    ).join("");

    document.getElementById("tablaPendientes").innerHTML = lista.map(s => `
      <tr>
        <td>#${s.id_solicitud}</td>
        <td>${s.nombre_solicitante} (${s.clasificacion_riesgo})</td>
        <td>${s.proposito}</td>
        <td class="num">$${Number(s.monto_solicitado).toFixed(2)}</td>
        <td class="num">$${Number(s.monto_cubierto).toFixed(2)} (${s.porcentaje_cubierto}%)</td>
        <td class="num"><strong>$${Number(s.monto_faltante).toFixed(2)}</strong></td>
        <td class="num">${s.tasa_interes}% / $${Number(s.monto_total_pagar).toFixed(2)}</td>
        <td>${s.cantidad_inversionistas}</td>
        <td>${badgeEstado(s.estado)}</td>
        <td style="display:flex; gap:5px;">
          ${puedeAprobar ? `<button class="btn btn-accent btn-sm" onclick="aprobarPrestamo(${s.id_solicitud})">Aprobar</button>` : ""}
          ${puedeAprobar ? `<button class="btn btn-outline btn-sm" onclick="descargarPdfPrestamo(${s.id_solicitud})">PDF</button>` : ""}
        </td>
      </tr>
    `).join("");
  }

  async function invertirEnSolicitud() {
    const id_solicitud = parseInt(document.getElementById("invSolicitudSelect").value);
    const monto_invertido = parseFloat(document.getElementById("invMonto").value);

    const res = await apiFetch("/api/financiamientos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id_solicitud, monto_invertido })
    });
    const data = await res.json();
    mostrarAlerta(data.ok ? data.mensaje : data.error, data.ok);
    if (data.ok) {
      document.getElementById("invMonto").value = "";
      await refrescarTodo();
    }
  }

  async function aprobarPrestamo(idSolicitud) {
    const res = await apiFetch(`/api/solicitudes/${idSolicitud}/aprobar`, { method: "POST" });
    const data = await res.json();
    mostrarAlerta(data.ok ? data.mensaje : data.error, data.ok);
    await refrescarTodo();
  }

  async function cargarSelectPrestamosDetalle() {
    const res = await apiFetch("/api/solicitudes");
    const data = await res.json();
    let lista = data.solicitudes || [];

    // Un solicitante solo puede gestionar sus propios préstamos.
    if (actorActual.rol === "SOLICITANTE") {
      lista = lista.filter(s => s.id_solicitante === actorActual.id_usuario);
    }

    const sel = document.getElementById("pagoSolicitudSelect");
    const valorPrevio = sel.value;
    sel.innerHTML = lista.map(s =>
      `<option value="${s.id_solicitud}">#${s.id_solicitud} (${s.codigo_contrato || "SIN CONTRATO"}) - ${s.nombre_solicitante} [${s.estado}]</option>`
    ).join("");
    if (valorPrevio && lista.some(s => String(s.id_solicitud) === valorPrevio)) {
      sel.value = valorPrevio;
    }

    if (lista.length > 0) {
      await cargarDetallePrestamo();
    } else {
      document.getElementById("resumenDetallePrestamo").innerHTML = "";
      document.getElementById("tablaDetalleCuotas").innerHTML = "";
      document.getElementById("tablaDetalleInversionistas").innerHTML = "";
    }
  }

  async function cargarDetallePrestamo() {
    const id = document.getElementById("pagoSolicitudSelect").value;
    if (!id) return;
    const res = await apiFetch(`/api/solicitudes/${id}`);
    const data = await res.json();
    if (!data.ok) return;

    const s = data.solicitud;
    const cuotas = data.cuotas || [];
    const totalPendiente = cuotas.reduce((suma, c) => suma + saldoPendienteCuota(c), 0);
    const totalPagado = cuotas.reduce((suma, c) => suma + Number(c.monto_pagado || 0), 0);

    document.getElementById("resumenDetallePrestamo").innerHTML = `
      <strong>Solicitante:</strong> ${s.nombre_solicitante} |
      <strong>Capital:</strong> ${fmtDinero(s.monto_solicitado)} |
      <strong>Total a Pagar:</strong> ${fmtDinero(s.monto_total_pagar)} |
      <strong>Pagado:</strong> ${fmtDinero(totalPagado)} |
      <strong>Falta por pagar:</strong> ${fmtDinero(totalPendiente)} |
      <strong>Estado:</strong> ${badgeEstado(s.estado)}
    `;

    document.getElementById("tablaDetalleCuotas").innerHTML = cuotas.map(c => `
      <tr>
        <td>#${c.numero_cuota}</td>
        <td>${c.fecha_vencimiento}</td>
        <td class="num">${fmtDinero(Number(c.monto_cuota_total) + Number(c.monto_mora || 0))}</td>
        <td class="num">${fmtDinero(c.monto_pagado)}</td>
        <td class="num"><strong>${fmtDinero(saldoPendienteCuota(c))}</strong></td>
        <td>${badgeEstado(c.estado_cuota)}</td>
      </tr>
    `).join("") || `<tr><td colspan="6">Cuotas aún no generadas (pendiente de aprobación)</td></tr>`;

    document.getElementById("tablaDetalleInversionistas").innerHTML = (data.financiamientos || []).map(f => `
      <tr>
        <td>#${f.id_financiamiento}</td>
        <td>${f.nombre_inversionista}</td>
        <td class="num">$${Number(f.monto_invertido).toFixed(2)}</td>
        <td class="num">${Number(f.porcentaje_participacion).toFixed(2)}%</td>
        <td>${badgeEstado(f.estado)}</td>
      </tr>
    `).join("");
  }

  async function ejecutarPagoCuota() {
    const id_solicitud = document.getElementById("pagoSolicitudSelect").value;
    const monto_pago = parseFloat(document.getElementById("pagoMonto").value);

    const res = await apiFetch(`/api/solicitudes/${id_solicitud}/pagar`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ monto_pago })
    });
    const data = await res.json();
    mostrarAlerta(data.ok ? data.mensaje : data.error, data.ok);
    if (data.ok) {
      document.getElementById("pagoMonto").value = "";
      await refrescarTodo();
    }
  }

  function descargarPdfPrestamoActual() {
    const id = document.getElementById("pagoSolicitudSelect").value;
    if (id) window.open(`/api/pdf/prestamo/${id}`, "_blank");
  }

  function descargarPdfPrestamo(id_solicitud) {
    window.open(`/api/pdf/prestamo/${id_solicitud}`, "_blank");
  }

  async function cargarTodosLosHistoriales() {
    const params = new URLSearchParams();
    const m = document.getElementById("histMontoMin").value;
    const i = document.getElementById("histFechaInicio").value;
    const f = document.getElementById("histFechaFin").value;
    if (m) params.append("monto_min", m);
    if (i) params.append("fecha_inicio", i);
    if (f) params.append("fecha_fin", f);
    const qs = params.toString();
    const rol = actorActual && actorActual.rol;

    const consultas = [];

    if (rol === "SOLICITANTE" || rol === "ADMIN") {
      consultas.push(apiFetch(`/api/solicitudes?${qs}`).then(r => r.json()).then(d => {
        document.getElementById("tablaHistPrestamos").innerHTML = (d.solicitudes || []).map(s => `
          <tr>
            <td>#${s.id_solicitud} (${s.codigo_contrato || "-"})</td>
            <td>${s.nombre_solicitante}</td>
            <td class="num">$${Number(s.monto_solicitado).toFixed(2)}</td>
            <td class="num">$${Number(s.monto_total_pagar).toFixed(2)}</td>
            <td>${s.plazo_meses} m</td>
            <td>${badgeEstado(s.estado)}</td>
            <td>${s.fecha_solicitud}</td>
            <td><button class="btn btn-outline btn-sm" onclick="descargarPdfPrestamo(${s.id_solicitud})">PDF</button></td>
          </tr>
        `).join("");
      }));
    } else {
      document.getElementById("tablaHistPrestamos").innerHTML = "";
    }

    if (rol === "INVERSIONISTA" || rol === "ADMIN") {
      consultas.push(apiFetch(`/api/inversiones?${qs}`).then(r => r.json()).then(d => {
        document.getElementById("tablaHistInversiones").innerHTML = (d.inversiones || []).map(inv => `
          <tr>
            <td>#${inv.id_financiamiento}</td>
            <td>${inv.codigo_contrato || "#" + inv.id_solicitud}</td>
            <td>${inv.nombre_inversionista}</td>
            <td class="num">$${Number(inv.monto_invertido).toFixed(2)}</td>
            <td class="num">${Number(inv.porcentaje_participacion).toFixed(2)}%</td>
            <td class="num"><strong>$${Number(inv.total_pagos_recibidos).toFixed(2)}</strong></td>
            <td>${badgeEstado(inv.estado_financiamiento)}</td>
            <td><button class="btn btn-outline btn-sm" onclick="descargarPdfPrestamo(${inv.id_solicitud})">PDF</button></td>
          </tr>
        `).join("");
      }));
    } else {
      document.getElementById("tablaHistInversiones").innerHTML = "";
    }

    if (rol === "SOLICITANTE" || rol === "ADMIN") {
      consultas.push(apiFetch(`/api/pagos/realizados?${qs}`).then(r => r.json()).then(d => {
        document.getElementById("tablaPagosRealizados").innerHTML = (d.pagos || []).map(p => `
          <tr>
            <td>#${p.id_transaccion}</td>
            <td>${p.codigo_contrato || "#" + p.id_solicitud}</td>
            <td>${p.nombre_solicitante}</td>
            <td class="num">$${Number(p.monto_pagado).toFixed(2)}</td>
            <td>${p.cuotas_cubiertas || "-"}</td>
            <td><a class="btn btn-outline btn-sm" href="/api/pdf/comprobante/${p.id_transaccion}" target="_blank">PDF</a></td>
          </tr>
        `).join("");
      }));
    } else {
      document.getElementById("tablaPagosRealizados").innerHTML = "";
    }

    if (rol === "INVERSIONISTA" || rol === "ADMIN") {
      consultas.push(apiFetch(`/api/pagos/recibidos?${qs}`).then(r => r.json()).then(d => {
        document.getElementById("tablaPagosRecibidos").innerHTML = (d.distribuciones || []).map(distro => `
          <tr>
            <td>#${distro.id_distribucion}</td>
            <td>#${distro.id_financiamiento}</td>
            <td>${distro.nombre_inversionista}</td>
            <td class="num">$${Number(distro.importe_bruto).toFixed(2)}</td>
            <td class="num">$${Number(distro.descuento_comision).toFixed(2)}</td>
            <td class="num"><strong>$${Number(distro.importe_neto).toFixed(2)}</strong></td>
            <td><a class="btn btn-outline btn-sm" href="/api/pdf/comprobante/${distro.id_transaccion}" target="_blank">PDF</a></td>
          </tr>
        `).join("");
      }));
    } else {
      document.getElementById("tablaPagosRecibidos").innerHTML = "";
    }

    await Promise.all(consultas);
  }

  function obtenerQueryReportes() {
    const params = new URLSearchParams();
    params.append("categoria", document.getElementById("repCategoria").value);
    const m = document.getElementById("repMontoMin").value;
    const i = document.getElementById("repFechaInicio").value;
    const f = document.getElementById("repFechaFin").value;
    if (m) params.append("monto_min", m);
    if (i) params.append("fecha_inicio", i);
    if (f) params.append("fecha_fin", f);
    return params.toString();
  }

  async function cargarVistaPreviaReporte() {
    const res = await apiFetch(`/api/reportes/datos?${obtenerQueryReportes()}`);
    const data = await res.json();
    document.getElementById("tablaReportePreview").innerHTML = (data.registros || []).map(r => `
      <tr>
        <td>#${r.id_transaccion}</td>
        <td>${r.categoria_reporte}</td>
        <td>${r.codigo_contrato || "-"}</td>
        <td>${r.nombre_actor}</td>
        <td class="num">${r.tasa_interes ? r.tasa_interes + "%" : "-"}</td>
        <td class="num">$${Number(r.monto_transaccion).toFixed(2)}</td>
        <td class="num">$${Number(r.comision_retenida).toFixed(2)}</td>
        <td class="num">$${Number(r.importe_neto_inversionista).toFixed(2)}</td>
        <td>${r.fecha_dia}</td>
      </tr>
    `).join("");
  }

  function descargarPdfResumen() {
    window.open(`/api/pdf/resumen?${obtenerQueryReportes()}`, "_blank");
  }

  async function refrescarTodo() {
    await actualizarSaldoHeader();
    await cargarMovimientos();
    await cargarSolicitudesPendientes();
    if (actorActual && (actorActual.rol === "SOLICITANTE" || actorActual.rol === "ADMIN")) {
      await cargarSelectPrestamosDetalle();
    }
    await cargarTodosLosHistoriales();
    await cargarVistaPreviaReporte();
  }

  window.addEventListener("DOMContentLoaded", init);
