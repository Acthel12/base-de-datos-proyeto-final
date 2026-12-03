  let actorActual = null;

  function escapeHtml(valor) {
    if (valor === null || valor === undefined) return "";
    return String(valor)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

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
      const res = await fetch("/api/login", { credentials: "same-origin", 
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
      const navVerificacion = document.getElementById("navVerificacion");
      if (navVerificacion && !navVerificacion.hidden) abrirTab("tab-verificacion", navVerificacion);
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
    if (usuario.rol !== "ADMIN") await cargarMetodosUsuario();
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
      ADMIN: ["tab-billetera", "tab-solicitudes", "tab-revision-kyc", "tab-pagos", "tab-historiales", "tab-reportes"],
      SOLICITANTE: ["tab-billetera", "tab-verificacion", "tab-solicitudes", "tab-pagos", "tab-historiales", "tab-reportes"],
      INVERSIONISTA: ["tab-billetera", "tab-verificacion", "tab-solicitudes", "tab-historiales", "tab-reportes"]
    };
    const permitidos = tabsPorRol[rol] || ["tab-billetera"];

    document.getElementById("usuarioHeader").textContent = actorActual.nombre_completo;
    document.getElementById("usuarioRol").textContent = etiquetasRol[rol] || rol;
    document.getElementById("avatarUsuario").textContent = iniciales(actorActual.nombre_completo);
    const esAdmin = rol === "ADMIN";
    document.getElementById("saldoHeader").hidden = esAdmin;
    document.getElementById("pagoTitulo").textContent = esAdmin ? "Detalle de préstamo" : "Pagar cuotas";
    document.getElementById("pagoMontoGroup").hidden = esAdmin;
    document.getElementById("pagoBtn").hidden = esAdmin;
    document.getElementById("cardCrearSolicitud").hidden = rol !== "SOLICITANTE";
    document.getElementById("cardInvertir").hidden = rol !== "INVERSIONISTA";
    // Adjust grid for solicitudes tab: make cardCrearSolicitud full-width when cardInvertir is hidden
    const gridSolicitudes = document.querySelector("#tab-solicitudes .grid-2");
    if (gridSolicitudes) {
      gridSolicitudes.style.gridTemplateColumns = (rol === "SOLICITANTE") ? "1fr" : "repeat(auto-fit, minmax(340px, 1fr))";
    }
    document.getElementById("cardSolicitudesAbiertas").hidden = false;
    document.getElementById("btnVerTodosMov").hidden = rol !== "ADMIN";
    document.getElementById("cardRevisionKYC").hidden = !esAdmin;
    const walletOverview = document.querySelector("#tab-billetera .wallet-overview-grid");
    if (walletOverview) walletOverview.hidden = esAdmin;
    const recargaCard = document.getElementById("recargaCard");
    if (recargaCard) recargaCard.hidden = esAdmin;
    const metodosPagoCard = document.getElementById("metodosPagoCard");
    if (metodosPagoCard) metodosPagoCard.hidden = esAdmin;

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

  const CAMPOS_DOCUMENTO_KYC = [
    { clave: "documento", codigo: "ID" },
    { clave: "domicilio", codigo: "DOM" },
    { clave: "biometrico", codigo: "BIO" }
  ];

  function mensajeVerificacion(v) {
    if (!v) return ["Este usuario no tiene un expediente de verificación.", "warn"];
    if (v.estado_verificacion === "APROBADA") {
      return ["Identidad verificada. Ya puedes operar con tu perfil confirmado.", "ok"];
    }
    if (v.estado_verificacion === "RECHAZADA") {
      return ["Tu verificación fue rechazada. Revisa tus documentos y vuelve a enviarlos.", "err"];
    }
    const completos = CAMPOS_DOCUMENTO_KYC.every(c => v.documentos && v.documentos[c.clave]);
    if (completos) {
      return ["Documentos enviados. Esperando la revisión de un administrador.", "warn"];
    }
    return ["Carga los tres documentos para enviar tu expediente a revisión.", "warn"];
  }

  function renderVerificacion(v) {
    const banner = document.getElementById("kycBanner");
    const form = document.getElementById("verificacionForm");
    const submit = document.getElementById("kycSubmitBtn");
    const docs = document.getElementById("kycDocumentos");
    if (!banner || !form || !submit || !docs) return;

    const [texto, clase] = mensajeVerificacion(v);
    banner.textContent = texto;
    banner.className = "kyc-banner" + (clase ? " " + clase : "");
    document.getElementById("kycEstado").innerHTML = v ? badgeEstado(v.estado_verificacion) : "—";
    document.getElementById("kycCedula").textContent = v ? v.numero_cedula : "—";
    document.getElementById("kycNacionalidad").textContent = v ? v.nacionalidad : "—";
    document.getElementById("kycDireccion").textContent = v ? v.direccion : "—";

    const aprobada = v && v.estado_verificacion === "APROBADA";
    form.hidden = Boolean(aprobada) || !v;
    submit.textContent = v && v.estado_verificacion === "RECHAZADA"
      ? "Reenviar documentos"
      : "Enviar documentos";

    docs.replaceChildren();
    if (!v) return;

    const algunCargado = CAMPOS_DOCUMENTO_KYC.some(c => v.documentos && v.documentos[c.clave]);
    if (!algunCargado) {
      const nota = document.createElement("p");
      nota.textContent = "Aún no hay documentos cargados.";
      docs.appendChild(nota);
    }

    CAMPOS_DOCUMENTO_KYC.forEach(c => {
      const disponible = Boolean(v.documentos && v.documentos[c.clave]);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = c.codigo;
      if (disponible) {
        btn.className = "doc-link";
        btn.title = `Ver documento ${c.codigo}`;
        btn.onclick = () => abrirDocumentoKYC(v.id_verificacion, c.clave, c.codigo);
      } else {
        btn.className = "doc-missing";
        btn.disabled = true;
        btn.title = `Documento ${c.codigo} aún no cargado`;
      }
      docs.appendChild(btn);
    });
  }

  let _kycBlobUrlActual = null;

  async function abrirDocumentoKYC(idVerificacion, tipo, codigo) {
    try {
      const res = await apiFetch(`/api/verificacion/${idVerificacion}/documento/${tipo}`);
      if (!res.ok) {
        let mensaje = "El documento aún no fue cargado";
        try {
          const errData = await res.json();
          if (errData && errData.error) mensaje = errData.error;
        } catch (_) {}
        mostrarAlerta(mensaje, false);
        return;
      }
      const blob = await res.blob();
      if (_kycBlobUrlActual) {
        URL.revokeObjectURL(_kycBlobUrlActual);
      }
      _kycBlobUrlActual = URL.createObjectURL(blob);
      const modal = document.getElementById("modalDocumentoKYC");
      const titulo = document.getElementById("modalDocumentoTitulo");
      const body = document.getElementById("modalDocumentoBody");
      if (titulo) titulo.textContent = `Documento KYC · ${codigo}`;
      if (body) {
        const img = document.createElement("img");
        img.alt = `Vista previa del documento KYC ${codigo}`;
        img.src = _kycBlobUrlActual;
        img.style.maxWidth = "100%";
        img.style.maxHeight = "70vh";
        img.style.borderRadius = "12px";
        img.style.border = "1px solid var(--border)";
        body.replaceChildren(img);
      }
      if (modal) {
        modal.hidden = false;
        document.body.style.overflow = "hidden";
      }
    } catch (e) {
      if (e.message !== "Sesión expirada") {
        mostrarAlerta(e.message || "No se pudo cargar el documento", false);
      }
    }
  }

  function cerrarModalDocumentoKYC() {
    const modal = document.getElementById("modalDocumentoKYC");
    const body = document.getElementById("modalDocumentoBody");
    if (modal) modal.hidden = true;
    if (body) body.replaceChildren();
    if (_kycBlobUrlActual) {
      URL.revokeObjectURL(_kycBlobUrlActual);
      _kycBlobUrlActual = null;
    }
    document.body.style.overflow = "";
  }

  async function cargarVerificacion() {
    if (!actorActual || actorActual.rol === "ADMIN") return;
    try {
      const res = await apiFetch("/api/verificacion");
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "No se pudo consultar la verificación");
      renderVerificacion(data.verificacion);
    } catch (e) {
      if (e.message !== "Sesión expirada") {
        mostrarAlerta(e.message || "No se pudo consultar la verificación", false);
      }
    }
  }

  async function enviarVerificacion(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const errorEl = document.getElementById("verificacionError");
    const boton = document.getElementById("kycSubmitBtn");
    if (boton.disabled) return;

    const archivos = CAMPOS_DOCUMENTO_KYC.map(c => form.elements[c.clave].files[0]);
    if (archivos.some(a => !a)) {
      errorEl.textContent = "Selecciona los tres documentos antes de enviar.";
      return;
    }

    errorEl.textContent = "";
    boton.disabled = true;
    try {
      const res = await apiFetch("/api/verificacion/documentos", {
        method: "POST",
        body: new FormData(form)
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "No se pudieron guardar los documentos");

      form.reset();
      mostrarAlerta(data.mensaje || "Documentos enviados para revisión", true);
      renderVerificacion(data.verificacion);
      await cargarRevisionesKYC();
    } catch (e) {
      errorEl.textContent = e.message || "Error de conexión con el servidor";
    } finally {
      boton.disabled = false;
    }
  }

  function celdaKYC(texto) {
    const td = document.createElement("td");
    td.textContent = texto === null || texto === undefined || texto === "" ? "—" : texto;
    return td;
  }

  async function cargarRevisionesKYC() {
    const card = document.getElementById("cardRevisionKYC");
    if (!actorActual || actorActual.rol !== "ADMIN" || !card || card.hidden) return;

    const tbody = document.getElementById("tablaVerificaciones");
    try {
      const res = await apiFetch("/api/verificaciones/pendientes");
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "No se pudo cargar la revisión");

      tbody.replaceChildren();
      if (!data.verificaciones.length) {
        const fila = document.createElement("tr");
        const celda = celdaKYC("No hay verificaciones pendientes.");
        celda.colSpan = 6;
        fila.appendChild(celda);
        tbody.appendChild(fila);
        return;
      }

      data.verificaciones.forEach(v => {
        const fila = document.createElement("tr");
        const completos = CAMPOS_DOCUMENTO_KYC.every(c => v[`tiene_${c.clave}`]);

        fila.appendChild(celdaKYC(v.id_verificacion));
        fila.appendChild(celdaKYC(`${v.nombre_completo} · ${v.username}`));
        fila.appendChild(celdaKYC(v.numero_cedula));

        const tdEstado = celdaKYC("");
        tdEstado.innerHTML = badgeEstado(v.estado_verificacion);
        fila.appendChild(tdEstado);

        const tdDocs = document.createElement("td");
        const docLinks = document.createElement("div");
        docLinks.className = "doc-links";
        CAMPOS_DOCUMENTO_KYC.forEach(c => {
          if (!v[`tiene_${c.clave}`]) {
            const ausente = document.createElement("button");
            ausente.type = "button";
            ausente.className = "doc-missing";
            ausente.disabled = true;
            ausente.title = `Documento ${c.codigo} aún no cargado`;
            ausente.textContent = c.codigo;
            docLinks.appendChild(ausente);
            return;
          }
          const enlace = document.createElement("button");
          enlace.type = "button";
          enlace.className = "doc-link";
          enlace.title = `Ver documento ${c.codigo}`;
          enlace.textContent = c.codigo;
          enlace.onclick = () => abrirDocumentoKYC(v.id_verificacion, c.clave, c.codigo);
          docLinks.appendChild(enlace);
        });
        tdDocs.appendChild(docLinks);
        fila.appendChild(tdDocs);

        const tdAcciones = document.createElement("td");
        tdAcciones.className = "acciones-td";
        const accionesWrap = document.createElement("div");
        accionesWrap.className = "table-actions";

        const aprobar = document.createElement("button");
        aprobar.type = "button";
        aprobar.className = "btn btn-accent btn-sm";
        aprobar.textContent = "Aprobar";
        aprobar.disabled = !completos;
        aprobar.title = completos ? "Aprobar identidad" : "Faltan documentos";
        aprobar.onclick = () => resolverVerificacion(v.id_verificacion, "aprobar");

        const rechazar = document.createElement("button");
        rechazar.type = "button";
        rechazar.className = "btn btn-danger btn-sm";
        rechazar.textContent = "Rechazar";
        rechazar.onclick = () => resolverVerificacion(v.id_verificacion, "rechazar");

        accionesWrap.append(aprobar, rechazar);
        tdAcciones.appendChild(accionesWrap);
        fila.appendChild(tdAcciones);
        tbody.appendChild(fila);
      });
    } catch (e) {
      if (e.message !== "Sesión expirada") {
        mostrarAlerta(e.message || "No se pudo cargar la revisión", false);
      }
    }
  }

  async function resolverVerificacion(idVerificacion, accion) {
    const verbo = accion === "aprobar" ? "aprobar" : "rechazar";
    if (!window.confirm(`¿Deseas ${verbo} esta verificación?`)) return;

    try {
      const res = await apiFetch(`/api/verificacion/${idVerificacion}/${accion}`, { method: "POST" });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "No se pudo actualizar la verificación");
      mostrarAlerta(data.mensaje, true);
      await Promise.all([cargarVerificacion(), cargarRevisionesKYC()]);
    } catch (e) {
      if (e.message !== "Sesión expirada") {
        mostrarAlerta(e.message || "No se pudo actualizar la verificación", false);
      }
    }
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
    const opcionesHtml = (!data.metodos || data.metodos.length === 0)
      ? `<option value="">Sin método externo vinculado</option>`
      : data.metodos.map(m =>
          `<option value="${escapeHtml(m.id_metodo_usuario)}">${escapeHtml(m.plataforma)} - ${escapeHtml(m.detalles)}</option>`
        ).join("");
    const sel = document.getElementById("recargaMetodo");
    if (sel) sel.innerHTML = opcionesHtml;
    const selRetiro = document.getElementById("retiroMetodo");
    if (selRetiro) selRetiro.innerHTML = opcionesHtml;
    // También actualizar la lista visual
    renderizarListaMetodos(data.metodos || []);
  }

  async function cargarMetodosPlataforma() {
    const res = await apiFetch("/api/metodos-plataforma");
    const data = await res.json();
    const sel = document.getElementById("metodoPlataforma");
    if (data.metodos && data.metodos.length > 0) {
      sel.innerHTML = `<option value="">Seleccione...</option>` + data.metodos.map(m =>
        `<option value="${escapeHtml(m.id_metodo_plataforma)}">${escapeHtml(m.nombre)} (${escapeHtml(m.tipo)})</option>`
      ).join("");
    }
  }

  function renderizarListaMetodos(metodos) {
    const contenedor = document.getElementById("listaMetodosPago");
    if (!metodos || metodos.length === 0) {
      contenedor.innerHTML = `<p class="empty-state">No tienes métodos de pago registrados. Haz clic en "Agregar método" para añadir uno.</p>`;
      return;
    }
    contenedor.innerHTML = metodos.map(m => `
      <div class="metodo-pago-item${m.es_principal ? ' principal' : ''}">
        <div class="metodo-info">
          <span class="metodo-plataforma">${escapeHtml(m.plataforma)}</span>
          <span class="metodo-detalles">${escapeHtml(m.detalles)}</span>
          ${m.es_principal ? '<span class="badge badge-accent">Principal</span>' : ''}
        </div>
        <div class="metodo-actions">
          <button class="btn btn-outline btn-sm" onclick="eliminarMetodoPago(${Number(m.id_metodo_usuario)})" ${m.es_principal ? 'disabled' : ''}>Eliminar</button>
        </div>
      </div>
    `).join("");
  }

  async function abrirModalMetodoPago(metodo = null) {
    const modal = document.getElementById("modalMetodoPago");
    const form = document.getElementById("formMetodoPago");
    form.reset();
    document.getElementById("metodoEditId").value = "";
    document.getElementById("modalMetodoTitulo").textContent = "Agregar método de pago";
    // Cargar catálogo de métodos de plataforma si no está cargado
    const sel = document.getElementById("metodoPlataforma");
    if (sel.options.length <= 1) {
      await cargarMetodosPlataforma();
    }
    if (metodo) {
      document.getElementById("metodoEditId").value = metodo.id_metodo_usuario;
      document.getElementById("modalMetodoTitulo").textContent = "Editar método de pago";
      document.getElementById("metodoPlataforma").value = metodo.id_metodo_plataforma;
      document.getElementById("metodoDetalles").value = metodo.detalles;
      document.getElementById("metodoTokenPago").value = metodo.token_pago || "";
      document.getElementById("metodoTokenCobro").value = metodo.token_cobro || "";
      document.getElementById("metodoPrincipal").checked = metodo.es_principal;
    }
    modal.hidden = false;
    document.body.style.overflow = "hidden";
  }

  function cerrarModalMetodoPago() {
    const modal = document.getElementById("modalMetodoPago");
    modal.hidden = true;
    document.body.style.overflow = "";
  }

  async function guardarMetodoPago(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const submitBtn = form ? form.querySelector('button[type="submit"]') : null;
    const id_metodo_usuario = document.getElementById("metodoEditId").value;
    const id_metodo_plataforma = parseInt(document.getElementById("metodoPlataforma").value, 10);
    const detalles = document.getElementById("metodoDetalles").value.trim();
    const token_pago = document.getElementById("metodoTokenPago").value.trim() || null;
    const token_cobro = document.getElementById("metodoTokenCobro").value.trim() || null;
    const es_principal = document.getElementById("metodoPrincipal").checked;

    if (!id_metodo_plataforma || !detalles) {
      mostrarAlerta("Completa los campos obligatorios", false);
      return;
    }

    const payload = { id_metodo_plataforma, detalles, token_pago, token_cobro, es_principal };
    if (submitBtn) submitBtn.disabled = true;
    try {
      const url = id_metodo_usuario
        ? `/api/usuarios/${actorActual.id_usuario}/metodos-pago/${id_metodo_usuario}`
        : `/api/usuarios/${actorActual.id_usuario}/metodos-pago`;
      const method = id_metodo_usuario ? "PUT" : "POST";

      const res = await apiFetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      mostrarAlerta(data.ok ? data.mensaje : (data.error || "No se pudo guardar el método de pago"), Boolean(res.ok && data.ok));
      if (res.ok && data.ok) {
        cerrarModalMetodoPago();
        await cargarMetodosUsuario();
      }
    } catch (e) {
      if (e.message !== "Sesión expirada") {
        mostrarAlerta(e.message || "Error al guardar el método de pago", false);
      }
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  }

  async function eliminarMetodoPago(id_metodo_usuario) {
    if (!confirm("¿Eliminar este método de pago? No se puede deshacer si tiene transacciones asociadas.")) return;
    const res = await apiFetch(`/api/usuarios/${actorActual.id_usuario}/metodos-pago/${id_metodo_usuario}`, {
      method: "DELETE"
    });
    const data = await res.json();
    mostrarAlerta(data.ok ? data.mensaje : data.error, data.ok);
    if (data.ok) {
      await cargarMetodosUsuario();
    }
  }

  function cambiarModoBilletera(modo) {
    const esRetiro = modo === "retiro";
    document.getElementById("panelRecarga").hidden = esRetiro;
    document.getElementById("panelRetiro").hidden = !esRetiro;
    document.getElementById("btnModoRecarga").className = `btn btn-sm ${esRetiro ? "btn-soft" : "btn-primary"}`;
    document.getElementById("btnModoRetiro").className = `btn btn-sm ${esRetiro ? "btn-primary" : "btn-soft"}`;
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

  async function retirarBilletera() {
    const monto = parseFloat(document.getElementById("retiroMonto").value);
    const id_metodo_usuario = document.getElementById("retiroMetodo").value || null;
    const concepto = document.getElementById("retiroConcepto").value;

    const res = await apiFetch("/api/billetera/retirar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id_usuario: actorActual.id_usuario, id_metodo_usuario, monto, concepto })
    });
    const data = await res.json();
    mostrarAlerta(data.ok ? data.mensaje : data.error, data.ok);
    if (data.ok) {
      document.getElementById("retiroMonto").value = "";
      await actualizarSaldoHeader();
      await cargarMovimientos();
    }
  }

  async function cargarMovimientos(todos = false) {
    const params = new URLSearchParams();
    if (!todos && actorActual && actorActual.rol !== "ADMIN") params.append("id_usuario", actorActual.id_usuario);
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
    tbody.innerHTML = (data.movimientos || []).map(m => {
      const partesFecha = String(m.fecha_movimiento || "").trim().split(/\s+/);
      const fechaHtml = partesFecha.length >= 2
        ? `<span class="fecha-linea">${escapeHtml(partesFecha[0])}</span><span class="fecha-linea fecha-hora">${escapeHtml(partesFecha.slice(1).join(" "))}</span>`
        : `<span class="fecha-linea">${escapeHtml(m.fecha_movimiento)}</span>`;
      return `
      <tr>
        <td>#${escapeHtml(m.id_transaccion)}</td>
        <td>${escapeHtml(m.nombre_usuario)}</td>
        <td>${escapeHtml(m.tipo_operacion)}</td>
        <td>${badgeEstado(m.tipo_efecto)}</td>
        <td class="num">$${Number(m.monto).toFixed(2)}</td>
        <td class="num">$${Number(m.saldo_anterior).toFixed(2)}</td>
        <td class="num"><strong>$${Number(m.saldo_posterior).toFixed(2)}</strong></td>
        <td>${escapeHtml(m.concepto)}</td>
        <td class="col-fecha">${fechaHtml}</td>
        <td class="acciones-td"><div class="table-actions"><a class="btn btn-outline btn-sm" href="/api/pdf/comprobante/${Number(m.id_transaccion)}" target="_blank" rel="noopener">PDF</a></div></td>
      </tr>
    `;
    }).join("");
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
    if (!actorActual) return;

    const esAdmin = actorActual && actorActual.rol === "ADMIN";
    const esInversionista = actorActual && actorActual.rol === "INVERSIONISTA";
    const esSolicitante = actorActual && actorActual.rol === "SOLICITANTE";

    // Llenar el select de inversión (siempre para inversionistas y admin)
    const selectInv = document.getElementById("invSolicitudSelect");
    if (esAdmin || esInversionista) {
      // Para inversionistas y admin: cargar del marketplace (pendientes API)
      const res = await apiFetch("/api/solicitudes/pendientes");
      const data = await res.json();
      const lista = (data.solicitudes || []).filter(s => Number(s.monto_faltante ?? s.monto_solicitado) > 0);
      selectInv.innerHTML = lista.length
        ? lista.map(s =>
            `<option value="${escapeHtml(s.id_solicitud)}">#${escapeHtml(s.id_solicitud)} - ${escapeHtml(s.nombre_solicitante)} (Falta $${Number(s.monto_faltante).toFixed(2)})</option>`
          ).join("")
        : '<option value="">No hay solicitudes con monto faltante</option>';
    } else {
      selectInv.innerHTML = '<option value="">Sin acceso al selector</option>';
    }

    // Llenar la tabla de pending - diferente según el rol
    const tabla = document.getElementById("tablaPendientes");
    
    if (esSolicitante) {
      // PARA SOLICITANTE: Mostrar SUS PROPIAS solicitudes usando el endpoint /api/solicitudes
      const res = await apiFetch("/api/solicitudes", { method: "GET" });
      const data = await res.json();
      const lista = data.solicitudes || [];
      
      if (lista.length === 0) {
        tabla.innerHTML = `<tr><td colspan="10" class="empty-state">No tienes solicitudes pendientes</td></tr>`;
        return;
      }
      
      // Mostrar solo las solicitudes del usuario actual con acciones según estado
      tabla.innerHTML = lista.map(s => {
        const puedeCancelar = s.estado === "PENDIENTE" || s.estado === "EN_FINANCIAMIENTO";
        const tieneContrato = s.estado === "APROBADO" || s.estado === "FINALIZADO";
        const sinAccion = !puedeCancelar && !tieneContrato;
        const accionHtml = puedeCancelar
          ? `<button class="btn btn-danger btn-sm" onclick="cancelarSolicitud(${s.id_solicitud})">Cancelar</button>`
          : (tieneContrato
            ? `<button class="btn btn-outline btn-sm" onclick="descargarPdfPrestamo(${s.id_solicitud})">PDF</button>`
            : `<span class="muted-dash">—</span>`);
        return `
        <tr>
          <td>#${escapeHtml(s.id_solicitud)}</td>
          <td>${escapeHtml(s.nombre_solicitante)} (${escapeHtml(s.clasificacion_riesgo)})</td>
          <td>${escapeHtml(s.proposito)}</td>
          <td class="num">$${Number(s.monto_solicitado).toFixed(2)}</td>
          <td class="num">$${Number(s.monto_cubierto || 0).toFixed(2)} (${escapeHtml(s.porcentaje_cubierto ?? 0)}%)</td>
          <td class="num"><strong>$${Number(s.monto_faltante ?? s.monto_solicitado).toFixed(2)}</strong></td>
          <td class="num">${escapeHtml(s.tasa_interes)}% / $${Number(s.monto_total_pagar).toFixed(2)}</td>
          <td>${escapeHtml(s.cantidad_inversionistas ?? 0)}</td>
          <td>${badgeEstado(s.estado)}</td>
          <td class="acciones-td${sinAccion ? " acciones-empty" : ""}"><div class="table-actions${sinAccion ? " table-actions-center" : ""}">${accionHtml}</div></td>
        </tr>
      `;
      }).join("");
    } else {
      // PARA INVERSIONISTA y ADMIN: View marketplace (comportamiento actual)
      const res = await apiFetch("/api/solicitudes/pendientes");
      const data = await res.json();
      const lista = data.solicitudes || [];
      
      if (lista.length === 0) {
        tabla.innerHTML = `<tr><td colspan="10" class="empty-state">No hay solicitudes pendientes disponibles</td></tr>`;
        return;
      }
      
      const puedeAprobar = esAdmin;
      const puedeInvertir = esInversionista;

      tabla.innerHTML = lista.map(s => `
        <tr>
          <td>#${escapeHtml(s.id_solicitud)}</td>
          <td>${escapeHtml(s.nombre_solicitante)} (${escapeHtml(s.clasificacion_riesgo)})</td>
          <td>${escapeHtml(s.proposito)}</td>
          <td class="num">$${Number(s.monto_solicitado).toFixed(2)}</td>
          <td class="num">$${Number(s.monto_cubierto || 0).toFixed(2)} (${escapeHtml(s.porcentaje_cubierto ?? 0)}%)</td>
          <td class="num"><strong>$${Number(s.monto_faltante ?? s.monto_solicitado).toFixed(2)}</strong></td>
          <td class="num">${escapeHtml(s.tasa_interes ?? "-")}% / $${Number(s.monto_total_pagar || s.monto_solicitado).toFixed(2)}</td>
          <td>${escapeHtml(s.cantidad_inversionistas ?? 0)}</td>
          <td>${badgeEstado(s.estado)}</td>
          <td class="acciones-td">
            <div class="table-actions">
              ${puedeAprobar ? `<button class="btn btn-accent btn-sm" onclick="aprobarPrestamo(${Number(s.id_solicitud)})">Aprobar</button>` : ""}
              ${puedeInvertir ? (Number(s.monto_faltante ?? s.monto_solicitado) > 0
                ? `<button class="btn btn-outline btn-sm" onclick="seleccionarSolicitudInvertir(${Number(s.id_solicitud)})">Invertir</button>`
                : `<button class="btn btn-soft btn-sm" disabled title="Financiamiento completo al 100%">Cubierta</button>`) : ""}
            </div>
          </td>
        </tr>
      `).join("");
    }
  }

  function seleccionarSolicitudInvertir(idSolicitud) {
    const selectInv = document.getElementById("invSolicitudSelect");
    const montoInput = document.getElementById("invMonto");
    const cardInv = document.getElementById("cardInvertir");
    if (selectInv) selectInv.value = String(idSolicitud);
    if (cardInv) cardInv.scrollIntoView({ behavior: "smooth", block: "nearest" });
    if (montoInput) montoInput.focus();
  }

  async function cancelarSolicitud(id_solicitud) {
    if (!confirm("¿Estás seguro de cancelar esta solicitud?")) return;
    
    const res = await apiFetch(`/api/solicitudes/${id_solicitud}`, {
      method: "DELETE",
      credentials: "same-origin"
    });
    const data = await res.json();
    mostrarAlerta(data.ok ? data.mensaje : data.error, data.ok);
    if (data.ok) {
      await refrescarTodo();
    }
  }

  async function invertirEnSolicitud() {
    const id_solicitud = parseInt(document.getElementById("invSolicitudSelect").value, 10);
    const monto_invertido = parseFloat(document.getElementById("invMonto").value);
    const btn = document.querySelector("#cardInvertir button.btn-primary");

    if (!id_solicitud || Number.isNaN(id_solicitud) || id_solicitud <= 0) {
      mostrarAlerta("Selecciona una solicitud válida para invertir", false);
      return;
    }
    if (!monto_invertido || Number.isNaN(monto_invertido) || monto_invertido <= 0) {
      mostrarAlerta("Ingresa un monto a invertir mayor a 0", false);
      return;
    }

    if (btn) btn.disabled = true;
    try {
      const res = await apiFetch("/api/financiamientos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id_solicitud, monto_invertido })
      });
      const data = await res.json();
      const ok = Boolean(res.ok && data.ok);
      mostrarAlerta(ok ? data.mensaje : (data.error || "No se pudo registrar la inversión"), ok);
      if (ok) {
        document.getElementById("invMonto").value = "";
        if (data.saldo_disponible !== undefined && data.saldo_disponible !== null) {
          actualizarSaldoEnPantalla(data.saldo_disponible);
        }
        await refrescarTodo();
      }
    } catch (e) {
      if (e.message !== "Sesión expirada") {
        mostrarAlerta(e.message || "Error de conexión al registrar la inversión", false);
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function aprobarPrestamo(idSolicitud) {
    try {
      const res = await apiFetch(`/api/solicitudes/${idSolicitud}/aprobar`, { method: "POST" });
      const data = await res.json();
      const ok = Boolean(res.ok && data.ok);
      mostrarAlerta(ok ? data.mensaje : (data.error || "No se pudo aprobar el préstamo"), ok);
      await refrescarTodo();
    } catch (e) {
      if (e.message !== "Sesión expirada") {
        mostrarAlerta(e.message || "Error de conexión al aprobar el préstamo", false);
      }
    }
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
      `<option value="${escapeHtml(s.id_solicitud)}">#${escapeHtml(s.id_solicitud)} (${escapeHtml(s.codigo_contrato || "SIN CONTRATO")}) - ${escapeHtml(s.nombre_solicitante)} [${escapeHtml(s.estado)}]</option>`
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
      <span class="loan-summary-item"><strong>Solicitante:</strong> ${escapeHtml(s.nombre_solicitante)}</span>
      <span class="loan-summary-item"><strong>Capital:</strong> ${fmtDinero(s.monto_solicitado)}</span>
      <span class="loan-summary-item"><strong>Total a Pagar:</strong> ${fmtDinero(s.monto_total_pagar)}</span>
      <span class="loan-summary-item"><strong>Pagado:</strong> ${fmtDinero(totalPagado)}</span>
      <span class="loan-summary-item"><strong>Falta por pagar:</strong> ${fmtDinero(totalPendiente)}</span>
      <span class="loan-summary-item"><strong>Estado:</strong> ${badgeEstado(s.estado)}</span>
    `;

    document.getElementById("tablaDetalleCuotas").innerHTML = cuotas.map(c => `
      <tr>
        <td>#${escapeHtml(c.numero_cuota)}</td>
        <td>${escapeHtml(c.fecha_vencimiento)}</td>
        <td class="num">${fmtDinero(Number(c.monto_cuota_total) + Number(c.monto_mora || 0))}</td>
        <td class="num">${fmtDinero(c.monto_pagado)}</td>
        <td class="num"><strong>${fmtDinero(saldoPendienteCuota(c))}</strong></td>
        <td>${badgeEstado(c.estado_cuota)}</td>
      </tr>
    `).join("") || `<tr><td colspan="6">Cuotas aún no generadas (pendiente de aprobación)</td></tr>`;

    document.getElementById("tablaDetalleInversionistas").innerHTML = (data.financiamientos || []).map(f => `
      <tr>
        <td>#${escapeHtml(f.id_financiamiento)}</td>
        <td>${escapeHtml(f.nombre_inversionista)}</td>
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
            <td>#${escapeHtml(s.id_solicitud)} (${escapeHtml(s.codigo_contrato || "-")})</td>
            <td>${escapeHtml(s.nombre_solicitante)}</td>
            <td class="num">$${Number(s.monto_solicitado).toFixed(2)}</td>
            <td class="num">$${Number(s.monto_total_pagar).toFixed(2)}</td>
            <td>${escapeHtml(s.plazo_meses)} m</td>
            <td>${badgeEstado(s.estado)}</td>
            <td>${escapeHtml(s.fecha_solicitud)}</td>
            <td class="acciones-td"><div class="table-actions"><button class="btn btn-outline btn-sm" onclick="descargarPdfPrestamo(${Number(s.id_solicitud)})">PDF</button></div></td>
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
            <td>#${escapeHtml(inv.id_financiamiento)}</td>
            <td>${escapeHtml(inv.codigo_contrato || "#" + inv.id_solicitud)}</td>
            <td>${escapeHtml(inv.nombre_inversionista)}</td>
            <td class="num">$${Number(inv.monto_invertido).toFixed(2)}</td>
            <td class="num">${Number(inv.porcentaje_participacion).toFixed(2)}%</td>
            <td class="num"><strong>$${Number(inv.total_pagos_recibidos).toFixed(2)}</strong></td>
            <td>${badgeEstado(inv.estado_financiamiento)}</td>
            <td class="acciones-td"><div class="table-actions"><button class="btn btn-outline btn-sm" onclick="descargarPdfPrestamo(${Number(inv.id_solicitud)})">PDF</button></div></td>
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
            <td>#${escapeHtml(p.id_transaccion)}</td>
            <td>${escapeHtml(p.codigo_contrato || "#" + p.id_solicitud)}</td>
            <td>${escapeHtml(p.nombre_solicitante)}</td>
            <td class="num">$${Number(p.monto_pagado).toFixed(2)}</td>
            <td>${escapeHtml(p.cuotas_cubiertas || "-")}</td>
            <td class="acciones-td"><div class="table-actions"><a class="btn btn-outline btn-sm" href="/api/pdf/comprobante/${Number(p.id_transaccion)}" target="_blank" rel="noopener">PDF</a></div></td>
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
            <td>#${escapeHtml(distro.id_distribucion)}</td>
            <td>#${escapeHtml(distro.id_financiamiento)}</td>
            <td>${escapeHtml(distro.nombre_inversionista)}</td>
            <td class="num">$${Number(distro.importe_bruto).toFixed(2)}</td>
            <td class="num">$${Number(distro.descuento_comision).toFixed(2)}</td>
            <td class="num"><strong>$${Number(distro.importe_neto).toFixed(2)}</strong></td>
            <td class="acciones-td"><div class="table-actions"><a class="btn btn-outline btn-sm" href="/api/pdf/comprobante/${Number(distro.id_transaccion)}" target="_blank" rel="noopener">PDF</a></div></td>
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
        <td>#${escapeHtml(r.id_transaccion)}</td>
        <td>${escapeHtml(r.categoria_reporte)}</td>
        <td>${escapeHtml(r.codigo_contrato || "-")}</td>
        <td>${escapeHtml(r.nombre_actor)}</td>
        <td class="num">${r.tasa_interes ? escapeHtml(r.tasa_interes) + "%" : "-"}</td>
        <td class="num">$${Number(r.monto_transaccion).toFixed(2)}</td>
        <td class="num">$${Number(r.comision_retenida).toFixed(2)}</td>
        <td class="num">$${Number(r.importe_neto_inversionista).toFixed(2)}</td>
        <td>${escapeHtml(r.fecha_dia)}</td>
      </tr>
    `).join("");
  }

  function descargarPdfResumen() {
    window.open(`/api/pdf/resumen?${obtenerQueryReportes()}`, "_blank");
  }

  async function refrescarTodo() {
    const esAdmin = Boolean(actorActual && actorActual.rol === "ADMIN");
    if (esAdmin) {
      await cargarMovimientos(true);
    } else {
      await actualizarSaldoHeader();
      await cargarMetodosUsuario();
      await cargarMovimientos();
    }
    await cargarSolicitudesPendientes();
    if (actorActual && (actorActual.rol === "SOLICITANTE" || esAdmin)) {
      await cargarSelectPrestamosDetalle();
    }
    await cargarTodosLosHistoriales();
    await cargarVistaPreviaReporte();
    if (esAdmin) {
      await cargarRevisionesKYC();
    } else {
      await cargarVerificacion();
    }
  }

  window.addEventListener("DOMContentLoaded", init);

/* ==========================================================================
   Mobile table card mode — añade data-label a celdas y activa .table-card
   ========================================================================== */
function initTableCardMode() {
  const wraps = document.querySelectorAll(".table-wrap");
  wraps.forEach(wrap => {
    const table = wrap.querySelector("table");
    if (!table) return;
    const headers = Array.from(table.querySelectorAll("th")).map(th => th.textContent.trim());
    table.querySelectorAll("tbody tr").forEach(row => {
      row.querySelectorAll("td").forEach((cell, idx) => {
        const label = headers[idx] || `Col ${idx + 1}`;
        cell.setAttribute("data-label", label);
      });
    });
  });
  function checkMobile() {
    const isMobile = window.innerWidth <= 720;
    wraps.forEach(w => w.classList.toggle("table-card", isMobile));
  }
  checkMobile();
  window.addEventListener("resize", checkMobile);
}

/* Llamar tras renderizar tablas */
const _origCargarMovimientos = cargarMovimientos;
cargarMovimientos = async function(...args) {
  await _origCargarMovimientos.apply(this, args);
  initTableCardMode();
};
const _origCargarSolicitudesPendientes = cargarSolicitudesPendientes;
cargarSolicitudesPendientes = async function(...args) {
  await _origCargarSolicitudesPendientes.apply(this, args);
  initTableCardMode();
};
const _origCargarTodosLosHistoriales = cargarTodosLosHistoriales;
cargarTodosLosHistoriales = async function(...args) {
  await _origCargarTodosLosHistoriales.apply(this, args);
  initTableCardMode();
};
const _origCargarVistaPreviaReporte = cargarVistaPreviaReporte;
cargarVistaPreviaReporte = async function(...args) {
  await _origCargarVistaPreviaReporte.apply(this, args);
  initTableCardMode();
};
const _origCargarRevisionesKYC = cargarRevisionesKYC;
cargarRevisionesKYC = async function(...args) {
  await _origCargarRevisionesKYC.apply(this, args);
  initTableCardMode();
};
