const edge = document.body.dataset.service === "edge";
const auth = document.querySelector("#auth");
const workspace = document.querySelector("#workspace");
const feedback = document.querySelector("#feedback");
const authFeedback = document.querySelector("#auth-feedback");
const view = document.querySelector("#view");
const nav = document.querySelector("#nav");
const logout = document.querySelector("#logout");
let access = sessionStorage.getItem("mediarelayAccess") || "";
let active = "Resumen";
let readDestinations = [];
let explorer = null;

function node(tag, value, className) {
  const item = document.createElement(tag);
  if (value !== undefined) item.textContent = value;
  if (className) item.className = className;
  return item;
}

async function api(path, method = "GET", data, authenticated = true) {
  const headers = {};
  if (authenticated && access) headers.Authorization = "Bearer " + access;
  if (data !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch("/api/v1/" + path, {
    method, headers, body: data === undefined ? undefined : JSON.stringify(data)
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.detail || "Error " + response.status);
  }
  return response;
}
async function data(...args) {
  return (await api(...args)).json();
}
function action(label, run, primary = false) {
  const button = node("button", label, primary ? "primary" : "");
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    feedback.textContent = "";
    try {
      await run();
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return button;
}
function panel(title, ...children) {
  const section = node("section", undefined, "panel");
  section.append(node("h2", title), ...children);
  return section;
}
function field(name, label, type, value = "") {
  const item = node("label", label);
  const input = node(type === "textarea" ? "textarea" : "input");
  if (type !== "textarea") input.type = type;
  input.name = name;
  input.value = value;
  item.append(input);
  return item;
}
function form(fields, label, submit, message = feedback) {
  const result = node("form");
  const button = node("button", label, "primary");
  button.type = "submit";
  result.append(...fields, button);
  result.addEventListener("submit", async event => {
    event.preventDefault();
    message.textContent = "";
    button.disabled = true;
    try {
      await submit(Object.fromEntries(new FormData(result)));
    } catch (error) {
      message.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return result;
}
function entries(items, render, empty) {
  const listing = node("div");
  if (!items.length) listing.append(node("p", empty));
  for (const item of items) listing.append(render(item));
  return listing;
}
function entry(title, subtitle, actions = []) {
  const row = node("div", undefined, "entry row");
  const label = node("div");
  label.append(node("strong", title), node("small", subtitle));
  const buttons = node("div", undefined, "actions");
  buttons.append(...actions);
  row.append(label, buttons);
  return row;
}
function metrics(values) {
  const grid = node("div", undefined, "grid");
  for (const [label, value] of values) {
    const box = node("div", undefined, "metric");
    box.append(node("small", label), node("strong", value));
    grid.append(box);
  }
  return grid;
}
function showSession(value) {
  access = value;
  if (value) sessionStorage.setItem("mediarelayAccess", value);
  else sessionStorage.removeItem("mediarelayAccess");
  auth.hidden = !!value;
  workspace.hidden = !value;
  logout.hidden = !value;
}
async function signIn(values, register = false) {
  const value = edge ? values.password : (await data(register ? "register" : "login", "POST", values, false)).token;
  access = value;
  await data(edge ? "status" : "devices");
  showSession(value);
  await render();
}
async function loginView() {
  const heading = node("h1", "MediaRelay");
  const description = node("p", edge ? "Acceso al dispositivo local" : "Control de dispositivos");
  auth.replaceChildren(heading, description);
  if (edge) {
    auth.append(form([field("password", "Clave de acceso", "password")], "Entrar", values => signIn(values), authFeedback));
    return;
  }
  const login = () => form([
    field("email", "Correo electrónico", "email"), field("password", "Contraseña", "password")
  ], "Entrar", values => signIn(values), authFeedback);
  auth.append(login());
  const info = await data("info", "GET", undefined, false);
  if (info.registration !== "closed") {
    auth.append(action("Crear cuenta", () => {
      const fields = [field("email", "Correo electrónico", "email"), field("password", "Contraseña", "password")];
      if (info.registration === "invite") fields.push(field("invite", "Invitación", "password"));
      auth.replaceChildren(heading, description, form(fields, "Crear cuenta", values => signIn(values, true), authFeedback), action("Volver", loginView));
    }));
  }
}
function selectField(name, label, options, value) {
  const wrapper = node("label", label);
  const control = node("select");
  control.name = name;
  for (const [optionValue, text] of options) {
    const option = node("option", text);
    option.value = optionValue;
    control.append(option);
  }
  control.value = value;
  wrapper.append(control);
  return wrapper;
}

function checkField(name, label, value) {
  const wrapper = node("label", label, "check-label");
  const input = node("input");
  input.type = "checkbox";
  input.name = name;
  input.value = "1";
  input.checked = value;
  wrapper.prepend(input);
  return wrapper;
}

const hotspotOptions = [["no_internet", "Solo sin acceso a Internet"], ["always", "Siempre encendido"]];

function formatBytes(bytes) {
  return new Intl.NumberFormat("es", { maximumFractionDigits: 1 }).format(bytes / 1073741824) + " GB";
}
const galleryQuery = { source: "", extension: "", offset: 0 };
const galleryPageSize = 24;

async function downloadAsset(asset) {
  const response = await api("assets/" + asset.sha256);
  const object = URL.createObjectURL(await response.blob());
  const link = node("a");
  link.href = object;
  link.download = asset.name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(object), 10_000);
}

async function gallery() {
  const query = new URLSearchParams({offset: galleryQuery.offset, limit: galleryPageSize});
  for (const key of ["source", "extension"]) {
    if (galleryQuery[key]) query.set(key, galleryQuery[key]);
  }
  const [assets, settings] = await Promise.all([data("assets?" + query), data("settings")]);
  const selection = new Set();
  const destination = node("select");
  for (const item of settings.destinations) {
    const option = node("option", item.id);
    option.value = item.id;
    destination.append(option);
  }
  const send = action("Enviar selección", async () => {
    const result = await data("transfers/manual", "POST", {
      destination: destination.value, assets: [...selection]
    });
    feedback.textContent = `${result.queued} en cola · ${result.existing} ya registrados`;
  }, true);
  send.disabled = true;
  const detail = node("div");
  const rows = entries(assets, asset => {
    const buttons = [
      action("Descargar", () => downloadAsset(asset)),
      action("Ver transferencias", async () => {
        const jobs = await data("jobs?asset=" + asset.sha256);
        detail.replaceChildren(panel(asset.name, entries(jobs, job => entry(
          job.destination, job.status + (job.error ? " · " + job.error : "")
        ), "Sin trabajos registrados.")));
      })
    ];
    if (/\.(jpe?g|png|webp)$/i.test(asset.name)) {
      buttons.unshift(action("Vista previa", async () => {
        const response = await api("assets/" + asset.sha256 + "/thumbnail");
        const object = URL.createObjectURL(await response.blob());
        const image = node("img", undefined, "preview-image");
        image.alt = asset.name;
        image.addEventListener("load", () => URL.revokeObjectURL(object), {once: true});
        image.addEventListener("error", () => URL.revokeObjectURL(object), {once: true});
        image.src = object;
        detail.replaceChildren(panel(asset.name, image));
      }));
    }
    const description = [asset.source, asset.metadata.camera_model,
      asset.metadata.capture_date || new Date(asset.imported_at).toLocaleString()].filter(Boolean).join(" · ");
    const row = entry(asset.name, description, buttons);
    if (settings.destinations.length) {
      const checkbox = node("input");
      checkbox.type = "checkbox";
      checkbox.setAttribute("aria-label", "Seleccionar " + asset.name);
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) selection.add(asset.sha256);
        else selection.delete(asset.sha256);
        send.disabled = selection.size === 0;
      });
      row.prepend(checkbox);
    }
    return row;
  }, "No hay archivos para estos filtros.");
  const navigation = node("div", undefined, "actions");
  if (galleryQuery.offset > 0) navigation.append(action("Anterior", async () => {
    galleryQuery.offset -= galleryPageSize;
    await render();
  }));
  if (assets.length === galleryPageSize) navigation.append(action("Siguiente", async () => {
    galleryQuery.offset += galleryPageSize;
    await render();
  }));
  const actions = node("div", undefined, "actions");
  if (settings.destinations.length) {
    destination.setAttribute("aria-label", "Destino del envío");
    actions.append(destination, send);
  }
  view.replaceChildren(panel("Archivos locales", form([
    field("source", "Origen", "text", galleryQuery.source),
    field("extension", "Extensión", "text", galleryQuery.extension)
  ], "Filtrar", async values => {
    galleryQuery.source = values.source.trim();
    galleryQuery.extension = values.extension.trim();
    galleryQuery.offset = 0;
    await render();
  }), rows, navigation, actions), detail);
}

async function edgeView() {
  if (active === "Resumen") {
    const status = await data("status");
    view.replaceChildren(metrics([
      ["Cámaras", status.cameras], ["Espacio disponible", formatBytes(status.storage_free)],
      ["Completadas", status.queue.COMPLETED || 0], ["En cola", status.queue.QUEUED || 0]
    ]), panel("Importación", node("p", status.import_error || status.sources.join(", ")),
      action("Buscar archivos", async () => {
        await data("import", "POST", {});
        feedback.textContent = "Importación programada.";
      }, true)));
  } else if (active === "Galería") {
    await gallery();
  } else if (active === "Transferencias") {
    const jobs = await data("jobs");
    view.replaceChildren(panel("Cola de transferencias", entries(jobs, job => {
      const choices = {QUEUED: ["pause", "cancel"], RETRY_SCHEDULED: ["pause", "cancel"], PAUSED: ["resume", "cancel"], FAILED: ["resume", "cancel"], UPLOADING: job.multipart_active ? ["pause", "cancel"] : []};
      const labels = {pause: "Pausar", resume: "Reintentar", cancel: "Cancelar"};
      const actions = (choices[job.status] || []).map(command => action(labels[command], async () => {
        await data("jobs/" + job.id, "POST", {action: command});
        await render();
      }));
      return entry(job.destination + " · " + job.status, job.error || "Intentos " + job.attempts, actions);
    }, "Todavía no hay transferencias.")));
  } else if (active === "Destinos y reglas") {
    const settings = await data("settings");
    const typeLabel = node("label", "Tipo");
    const type = node("select");
    type.name = "kind";
    for (const [value, name] of [["opencloud", "OpenCloud"], ["immich", "Immich"], ["webdav", "WebDAV"], ["s3", "S3"]]) {
      const option = node("option", name);
      option.value = value;
      type.append(option);
    }
    typeLabel.append(type);
    const list = entries(settings.destinations, dest => entry(dest.id, dest.url), "Sin destinos configurados.");
    const add = form([
      typeLabel, field("id", "Identificador", "text"), field("url", "URL del destino", "url"),
      field("username", "Usuario o ID de clave S3", "text"), field("secret", "Token o clave secreta S3", "password"),
      field("bucket", "Bucket S3, si corresponde", "text")
    ], "Añadir destino", async values => {
      settings.destinations.push({...values, mode: "PUSH_WITH_VERIFICATION"});
      settings.rules.push({destination: values.id});
      await data("settings?apply_existing=false", "PUT", settings);
      await render();
      feedback.textContent = "Destino añadido para futuras importaciones.";
    });
    const configField = field("config", "Política, destinos y reglas", "textarea", JSON.stringify(settings, null, 2));
    const applyLabel = node("label", "Evaluar también los archivos importados");
    const applyExisting = node("input");
    applyExisting.type = "checkbox";
    applyLabel.prepend(applyExisting);
    const preview = node("div");
    const sample = node("select");
    const example = node("option", "JPEG de ejemplo");
    example.value = "";
    sample.append(example);
    for (const asset of await data("assets?limit=24")) {
      const option = node("option", asset.name);
      option.value = asset.sha256;
      sample.append(option);
    }
    sample.setAttribute("aria-label", "Archivo para simular reglas");
    view.replaceChildren(panel("Destinos", list), panel("Conectar un destino", add),
      panel("Configuración avanzada", form(
        [configField, applyLabel],
        "Guardar", async values => {
          await data("settings?apply_existing=" + applyExisting.checked, "PUT", JSON.parse(values.config));
          await render();
          feedback.textContent = "Configuración guardada.";
        }
      ), sample, action("Simular reglas", async () => {
        const config = JSON.parse(configField.querySelector("textarea").value);
        const simulation = await data("rules/preview", "POST", {rules: config.rules, asset: sample.value || null});
        preview.replaceChildren(entries(simulation.decisions, item => entry(
          item.destination, [item.action, item.target ? decodeURIComponent(item.target) : item.error].filter(Boolean).join(" · ")
        ), "Las reglas no seleccionan ningún destino para el ejemplo."));
      }), preview));
  } else if (active === "Almacenamiento") {
    const [storage, settings] = await Promise.all([data("storage"), data("settings")]);
    view.replaceChildren(metrics([
      ["Archivos", storage.assets], ["Ocupado por el catálogo", formatBytes(storage.used_bytes)],
      ["Espacio libre", formatBytes(storage.free_bytes)]
    ]), panel("Límites de importación", form([
      field("quota", "Cuota del catálogo en MiB (0 = sin cuota)", "number", storage.quota_mib),
      field("reserve", "Reserva de espacio libre en MiB", "number", storage.reserve_mib)
    ], "Guardar límites", async values => {
      settings.storage_quota_mib = Number(values.quota);
      settings.policy.min_free_mib = Number(values.reserve);
      await data("settings?apply_existing=false", "PUT", settings);
      await render();
      feedback.textContent = "Límites guardados.";
    })));
  } else if (active === "Red") {
    const network = await data("network");
    const policy = network.desired_hotspot_mode || network.hotspot_mode || "no_internet";
    const state = network.hotspot_active ? "Punto de acceso activo" : "Punto de acceso apagado";
    const internet = network.internet === true ? "Internet disponible" : network.internet === false ? "Sin acceso a Internet" : "Conectividad en comprobación";
    const control = panel("Punto de acceso", node("p", state + " · " + internet), form([
      selectField("mode", "Cuándo activar el hotspot", hotspotOptions, policy),
      node("p", "El modo permanente dedica esta radio al hotspot. Usa Ethernet u otra interfaz para tener Internet a la vez.")
    ], "Guardar modo", async values => {
      await data("network/policy", "POST", values);
      feedback.textContent = "Modo guardado. La Pi está aplicando el cambio.";
    }));
    view.replaceChildren(control, panel("Conectividad local", node("p", network.state), action("Buscar redes", async () => {
      const networks = await data("network/scan");
      feedback.textContent = networks.ssids.join(", ") || "No se detectaron redes.";
    })), panel("Añadir Wi-Fi", node("p", "Al aplicar el cambio puede interrumpirse el punto de acceso."),
      form([field("ssid", "Nombre de la red", "text"), field("password", "Contraseña", "password")], "Conectar",
        async values => {
          await data("network", "POST", values);
          feedback.textContent = "Conexión programada.";
        })
    ));
  } else {
    const status = await data("status");
    const link = status.pairing;
    const message = link.paired ? (status.server_connected ? "Conectado a " : "Vinculado, sin conexión con ") + link.url : link.code ? "Código temporal " + link.code : "Sin vincular";
    view.replaceChildren(panel("Vinculación", node("p", message), form([
      field("url", "URL de MediaRelay Server", "url", link.url || ""), field("name", "Nombre del dispositivo", "text", link.name || "")
    ], "Solicitar código", async values => {
      await data("link", "POST", values);
      feedback.textContent = "Solicitud pendiente. Actualiza para ver el código.";
      await render();
    }), action("Desvincular localmente", async () => { await data("link", "DELETE"); await render(); })));
    if (status.config_conflict) view.append(panel("Conflicto de configuración", action("Aplicar configuración de Server", async () => {
      await data("settings/accept-remote", "POST", {});
      feedback.textContent = "Actualización pendiente.";
    })));
  }
}
async function readView() {
  const selector = node("div", undefined, "actions");
  for (const destination of readDestinations) {
    selector.append(action(destination.id, async () => {
      explorer = {id: destination.id, path: ""};
      await readView();
    }));
  }
  view.replaceChildren(panel("Destinos de lectura", selector));
  if (!explorer) return;
  const {id, path} = explorer;
  const prefix = "read/" + encodeURIComponent(id);
  const items = await data(prefix + "?path=" + encodeURIComponent(path));
  const folder = panel(path || id, entries(items, item => entry(
    item.name, item.folder ? "Carpeta" : (item.size ? item.size + " bytes" : "Archivo"),
    [action(item.folder ? "Abrir" : "Descargar", async () => {
      if (item.folder) {
        explorer = {id, path: item.path};
        await readView();
        return;
      }
      const response = await api(prefix + "/download?path=" + encodeURIComponent(item.path));
      const object = URL.createObjectURL(await response.blob());
      const anchor = node("a");
      anchor.href = object;
      anchor.download = item.name;
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(object), 10_000);
    })]
  ), "La carpeta está vacía."));
  if (path) folder.prepend(action("Subir un nivel", async () => {
    explorer = {id, path: path.split("/").slice(0, -1).join("/")};
    await readView();
  }));
  view.append(folder);
}

let dashboardTimer = null;

function clearDashboardTimer() {
  clearInterval(dashboardTimer);
  dashboardTimer = null;
}

function watchDevices(container, update) {
  clearDashboardTimer();
  dashboardTimer = setInterval(async () => {
    try {
      const devices = await data("devices");
      if (container.isConnected) update(devices);
    } catch {
      // Preserve the last successful view through a temporary connection loss.
    }
  }, 8_000);
}

function deviceStatus(device) {
  if (device.revoked) return ["Revocada", "offline"];
  if (!device.online) return ["Desconectada", "offline"];
  if (device.reported?.activity?.transferring) return ["Transfiriendo", "transferring"];
  return ["En línea", "online"];
}

function pendingConfiguration(device) {
  const desired = device.desired?.edge?.hotspot_mode;
  return Boolean(device.desired && (device.reported?.revision !== device.revision ||
    (desired && device.reported?.activity?.hotspot_mode !== desired)));
}

function deviceSummary(device) {
  const [label, tone] = deviceStatus(device);
  const indicator = node("span", label, "status-indicator " + tone);
  const snapshot = device.reported;
  const elements = [indicator];
  if (device.conflict) elements.push(node("span", "Conflicto de configuración", "status-indicator attention"));
  else if (pendingConfiguration(device)) elements.push(node("span", "Cambios pendientes", "status-indicator attention"));
  const statuses = node("div", undefined, "device-statuses");
  statuses.append(...elements);
  if (!snapshot) return [statuses, node("p", "A la espera del primer estado.")];
  const activity = snapshot.activity;
  const lastSeen = device.last_seen ? new Date(device.last_seen).toLocaleString() : "";
  const caption = node("p", (device.online ? "Última comunicación " : "Último estado recibido ") + lastSeen, "secondary");
  const facts = metrics([
    ["Cámaras", snapshot.cameras],
    ["En transferencia", activity?.transferring ?? "—"],
    ["En cola", activity?.waiting ?? snapshot.queue],
    ["Fallidas", activity?.failed ?? "—"],
    ["Espacio libre", formatBytes(snapshot.free_bytes)]
  ]);
  if (activity?.storage_total) {
    const disk = node("progress", undefined, "capacity");
    disk.setAttribute("aria-label", "Ocupación del disco");
    disk.max = activity.storage_total;
    disk.value = Math.max(0, activity.storage_total - snapshot.free_bytes);
    facts.append(disk);
  }
  const link = activity?.internet == null ? "" : (activity.internet ? " · Internet disponible" : " · Sin Internet");
  const hotspot = activity?.hotspot_active == null ? "" : (activity.hotspot_active ? " · Hotspot activo" : " · Hotspot apagado");
  return [statuses, caption, facts, node("p", "Edge " + snapshot.version + link + hotspot, "secondary")];
}

async function serverView() {
  if (active === "Explorador") return readView();
  if (active === "Auditoría") {
    const audit = await data("audit");
    view.replaceChildren(panel("Actividad", entries(audit, event => entry(
      event.event, new Date(event.created_at).toLocaleString()
    ), "Todavía no hay actividad.")));
    return;
  }
  const dashboard = node("div");
  function update(devices) {
    const running = devices.filter(device => !device.revoked);
    const cards = node("div", undefined, "device-grid");
    for (const device of devices) {
      cards.append(panel(device.name, ...deviceSummary(device),
        ...(device.revoked ? [] : [action("Gestionar", () => detail(device))])));
    }
    if (!devices.length) cards.append(panel("Dispositivos", node("p", "Vincula Edge para ver su estado.")));
    dashboard.replaceChildren(metrics([
      ["Dispositivos", running.length], ["En línea", running.filter(item => item.online).length],
      ["Activas", running.filter(item => item.online && item.reported?.activity?.transferring).length]
    ]), cards);
  }
  update(await data("devices"));
  view.replaceChildren(dashboard, panel("Añadir Raspberry Pi", form([
    field("code", "Código temporal de vinculación", "text")
  ], "Vincular dispositivo", async values => {
    await data("pair/approve", "POST", {code: values.code.trim()});
    await render();
  })));
  watchDevices(dashboard, update);
}

function detail(device) {
  let currentRevision = device.revision;
  const summary = node("div");
  summary.replaceChildren(...deviceSummary(device));
  const command = name => data("devices/" + device.id + "/commands", "POST", {action: name, id: crypto.randomUUID()});
  const header = panel(device.name, summary,
    action("Buscar cámaras", async () => { await command("camera.scan"); feedback.textContent = "Orden en cola."; }),
    action("Reintentar transferencias", async () => { await command("sync.retry"); feedback.textContent = "Orden en cola."; }),
    action("Revocar dispositivo", async () => {
      if (confirm("¿Revocar el acceso de este dispositivo?")) {
        await data("devices/" + device.id, "DELETE");
        await render();
      }
    }));
  const base = device.desired || {};
  const configured = base.edge || {};
  const settings = form([
    checkField("automatic", "Importación automática", base.automatic_import ?? true),
    checkField("ptp", "Importación desde cámaras PTP", configured.enable_ptp ?? true),
    field("interval", "Intervalo de escaneo en segundos", "number", base.poll_seconds ?? 30),
    field("reserve", "Reserva de espacio en MiB", "number", base.min_free_mib ?? 256),
    field("quota", "Cuota del catálogo en MiB (0 = sin cuota)", "number", configured.storage_quota_mib ?? 0),
    selectField("hotspot", "Cuándo activar el hotspot", [["", "Conservar el modo actual"], ...hotspotOptions], configured.hotspot_mode || ""),
    node("p", "Con el modo permanente, esa radio se dedica al hotspot. Usa Ethernet u otra interfaz para tener Internet a la vez.", "secondary")
  ], "Guardar configuración", async values => {
    const policy = {...base,
      automatic_import: values.automatic === "1",
      poll_seconds: Number(values.interval),
      min_free_mib: Number(values.reserve),
      edge: {...configured, enable_ptp: values.ptp === "1", storage_quota_mib: Number(values.quota)}
    };
    if (values.hotspot) policy.edge.hotspot_mode = values.hotspot;
    const result = await data("devices/" + device.id + "/desired", "PUT", {revision: currentRevision, policy});
    currentRevision = result.revision;
    feedback.textContent = "Configuración guardada. Se aplicará cuando el dispositivo esté conectado.";
  });
  view.replaceChildren(action("Volver a dispositivos", render), header, panel("Configuración remota", settings));
  watchDevices(summary, devices => {
    const next = devices.find(item => item.id === device.id);
    if (next) summary.replaceChildren(...deviceSummary(next));
  });
}
async function render() {
  clearDashboardTimer();
  feedback.textContent = "";
  nav.replaceChildren();
  if (!edge) readDestinations = await data("read").catch(() => []);
  const tabs = edge ? ["Resumen", "Galería", "Transferencias", "Destinos y reglas", "Almacenamiento", "Red", "Vinculación"] : ["Resumen", "Auditoría"];
  if (!edge && readDestinations.length) tabs.push("Explorador");
  for (const tab of tabs) {
    const control = action(tab, async () => { active = tab; await render(); });
    if (tab === active) control.setAttribute("aria-current", "page");
    nav.append(control);
  }
  try {
    await (edge ? edgeView() : serverView());
  } catch (error) {
    view.replaceChildren(node("p", error.message));
  }
}
logout.addEventListener("click", async () => {
  clearDashboardTimer();
  if (!edge) await data("session", "DELETE").catch(() => {});
  showSession("");
  await loginView();
});
document.querySelector("#refresh").addEventListener("click", render);
if (access) {
  showSession(access);
  await render();
} else {
  await loginView().catch(error => { authFeedback.textContent = error.message; });
}
