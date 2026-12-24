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
let revision = null;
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
function formatBytes(bytes) {
  return new Intl.NumberFormat("es", { maximumFractionDigits: 1 }).format(bytes / 1073741824) + " GB";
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
    const assets = await data("assets");
    view.replaceChildren(panel("Archivos locales", entries(assets, asset => entry(
      asset.name, new Date(asset.imported_at).toLocaleString(), [action("Descargar", async () => {
        const response = await api("assets/" + asset.sha256);
        const object = URL.createObjectURL(await response.blob());
        const link = node("a");
        link.href = object;
        link.download = asset.name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(object), 10_000);
      })]
    ), "Todavía no hay archivos importados.")));
  } else if (active === "Transferencias") {
    const jobs = await data("jobs");
    view.replaceChildren(panel("Cola de transferencias", entries(jobs, job => {
      const choices = {QUEUED: ["pause", "cancel"], RETRY_SCHEDULED: ["pause", "cancel"], PAUSED: ["resume", "cancel"], FAILED: ["resume", "cancel"]};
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
      await data("settings", "PUT", settings);
      await render();
      feedback.textContent = "Destino añadido a las reglas de importación.";
    });
    view.replaceChildren(panel("Destinos", list), panel("Conectar un destino", add),
      panel("Configuración avanzada", form(
        [field("config", "Política, destinos y reglas", "textarea", JSON.stringify(settings, null, 2))],
        "Guardar", async values => {
          await data("settings", "PUT", JSON.parse(values.config));
          await render();
          feedback.textContent = "Configuración guardada.";
        }
      )));

  } else if (active === "Red") {
    const network = await data("network");
    view.replaceChildren(panel("Conectividad local", node("p", network.state), action("Buscar redes", async () => {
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

async function serverView() {
  if (active === "Explorador") return readView();
  if (active === "Auditoría") {
    const audit = await data("audit");
    view.replaceChildren(panel("Actividad", entries(audit, event => entry(
      event.event, new Date(event.created_at).toLocaleString()
    ), "Todavía no hay actividad.")));
    return;
  }
  const devices = await data("devices");
  const activeDevices = devices.filter(device => !device.revoked);
  const list = entries(devices, device => entry(
    device.name, device.revoked ? "Revocado" : (device.online ? "En línea" : "Desconectado") + (device.last_seen ? " · " + new Date(device.last_seen).toLocaleString() : ""),
    device.revoked ? [] : [action("Gestionar", () => detail(device))]
  ), "Vincula Edge para ver su estado.");
  view.replaceChildren(metrics([
    ["Dispositivos", activeDevices.length], ["En línea", activeDevices.filter(item => item.online).length],
    ["Cámaras notificadas", activeDevices.reduce((sum, item) => sum + (item.reported?.cameras || 0), 0)]
  ]), panel("Dispositivos", list), panel("Vincular Edge", form([
    field("code", "Código temporal", "text")
  ], "Autorizar", async values => {
    await data("pair/approve", "POST", {code: values.code.trim()});
    await render();
  })));
}
function detail(device) {
  revision = device.revision;
  const reported = device.reported;
  const current = reported ? `${reported.cameras} cámaras · ${reported.queue} transferencias pendientes · ${formatBytes(reported.free_bytes)} libres` : "A la espera del primer estado.";
  const command = name => data("devices/" + device.id + "/commands", "POST", {action: name, id: crypto.randomUUID()});
  const header = panel(device.name, node("p", current), node("p", device.conflict
    ? "Hay cambios locales y remotos pendientes de resolver."
    : reported && reported.revision !== revision ? "Configuración pendiente de aplicar." : ""),
    action("Buscar cámaras", async () => { await command("camera.scan"); feedback.textContent = "Orden en cola."; }),
    action("Reintentar transferencias", async () => { await command("sync.retry"); feedback.textContent = "Orden en cola."; }),
    action("Revocar dispositivo", async () => {
      if (confirm("¿Revocar el acceso de este dispositivo?")) {
        await data("devices/" + device.id, "DELETE");
        await render();
      }
    }));
  view.replaceChildren(action("Volver a dispositivos", render), header);
  if (device.desired) {
    view.append(panel("Configuración remota", form([
      field("policy", "Política del dispositivo", "textarea", JSON.stringify(device.desired, null, 2))
    ], "Guardar revisión", async values => {
      const result = await data("devices/" + device.id + "/desired", "PUT", {revision, policy: JSON.parse(values.policy)});
      revision = result.revision;
      feedback.textContent = "Configuración pendiente de aplicar.";
    })));
  }
}
async function render() {
  feedback.textContent = "";
  nav.replaceChildren();
  if (!edge) readDestinations = await data("read").catch(() => []);
  const tabs = edge ? ["Resumen", "Galería", "Transferencias", "Destinos y reglas", "Red", "Vinculación"] : ["Resumen", "Auditoría"];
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
