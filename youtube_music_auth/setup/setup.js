"use strict";
const statusNode = document.getElementById("status");
const serversNode = document.getElementById("servers");
const poStatus = document.getElementById("po-status");
const poAddress = document.getElementById("po-address");
const managed = document.getElementById("managed-status");
const checked = document.getElementById("checked-at");
const provider = document.getElementById("provider-status");
const pilotNext = document.getElementById("pilot-next");
function pilotInstruction(s) {
  if (s.stale || !s.checked_at) return "Aktuelle Statusprüfung erforderlich.";
  if (!s.po_token?.reachable) return "Zuerst PO Token Generator prüfen.";
  if (s.state === "provider_setup_required") return "MA-Verbindung bereit. Jetzt YouTube Music in Music Assistant unter Einstellungen → Anbieter einrichten.";
  if (s.state === "provider_loaded") return "Provider geladen. Jetzt einen Titel direkt in Music Assistant auf einem gewünschten Player testen; danach Alexa testen.";
  if (s.state === "provider_degraded") return "Providerfehler in Music Assistant prüfen. Noch keinen Wiedergabeerfolg annehmen.";
  return "Zuerst MA-Verbindung und Providerstatus prüfen.";
}
const states = {starting:"Initialisierung",ma_unreachable:"Music Assistant nicht erreichbar",po_unreachable:"PO Token Generator nicht erreichbar",ma_authorization_required:"MA-Autorisierung erforderlich",ma_configuration_invalid:"MA-Konfiguration ungültig",provider_setup_required:"Provider nicht geladen",provider_loaded:"Provider geladen – Wiedergabe nicht verifiziert",provider_degraded:"Provider eingeschränkt",provider_status_unknown:"Provider-Status unbekannt",check_failed:"Prüfung fehlgeschlagen"};
const providerStates = {not_configured:"Nicht verbunden",invalid_configuration:"Konfiguration ungültig",authorization_required:"MA-Zugang abgelehnt",not_loaded:"Kein sichtbarer YouTube-Music-Provider geladen",loaded:"Geladen",degraded:"Eingeschränkt",unreachable:"API nicht erreichbar",invalid_response:"Ungültige API-Antwort",unknown:"Unbekannt"};
const recovery = document.getElementById("recovery-action");
const events = document.getElementById("health-events");
const actions = {wait_for_initial_check:"Erste Prüfung abwarten",check_ma_service:"Music-Assistant-Dienst prüfen",check_po_service:"PO-Token-Dienst prüfen",authorize_ma_status:"MA-Statuszugriff autorisieren",correct_ma_configuration:"App-Konfiguration prüfen",open_ma_provider_setup:"Provider in Music Assistant einrichten",verify_playback_in_ma:"Wiedergabe in Music Assistant prüfen",inspect_provider_in_ma:"Providerfehler in Music Assistant prüfen",check_ma_api:"MA-API-Verbindung prüfen",inspect_service_health:"Managed-Service-Status prüfen"};
const refresh = document.getElementById("refresh");
const chooser = document.getElementById("ma-server");
const originText = document.getElementById("ma-origin");
const hint = document.getElementById("connection-hint");
const openMA = document.getElementById("open-ma");
let discovered = [];
const pairOrigin = document.getElementById("pair-origin");
const pairStart = document.getElementById("pair-start");
const pairPoll = document.getElementById("pair-poll");
const pairDisconnect = document.getElementById("pair-disconnect");
const pairStatus = document.getElementById("pair-status");
const pairCode = document.getElementById("pair-code");
const pairAdmin = document.getElementById("pair-admin");
let configuredDeviceOrigin = null;
function approvalURL(value) {
  if (configuredDeviceOrigin) return null;
  if (!["pending","connected","expired"].includes(value.state) || !value.origin) return null;
  try {
    const url = new URL(value.origin);
    if (url.protocol !== "https:" || url.username || url.password || url.pathname !== "/" || url.search || url.hash) return null;
    return url.origin + "/managed-music/v1/admin";
  } catch { return null; }
}
let pairBusy = false;
let pairing = {state:"not_connected"};
const pairStates = {not_connected:"Nicht verbunden",pending:"Administratorfreigabe erforderlich",connected:"Statuszugriff verbunden",expired:"Berechtigung abgelaufen",invalid_configuration:"Gültigen, bekannten HTTPS-Ursprung eingeben",pairing_not_supported:"Server unterstützt Pairing noch nicht",unreachable:"Pairing-Schnittstelle nicht erreichbar",invalid_response:"Ungültige Serverantwort",authorization_required:"Freigabe erforderlich",invalid_or_expired:"Code ungültig oder abgelaufen",disconnect_first:"Zuerst bestehende Verbindung trennen",slow_down:"Zu viele Anfragen"};
function renderPairing(value) {
  pairing = value;
  pairStatus.textContent = pairStates[value.state] || "Pairing nicht verfügbar";
  pairCode.textContent = value.state === "pending" ? "Bestätigungscode: " + value.user_code : value.grant_id ? "Berechtigungs-ID: " + value.grant_id : "";
  if (value.origin && ["pending","connected","expired"].includes(value.state)) pairOrigin.value = value.origin;
  const active = ["pending","connected","expired"].includes(value.state);
  pairStart.disabled = pairBusy || active;
  pairOrigin.disabled = pairBusy || active;
  pairPoll.disabled = pairBusy || value.state !== "pending";
  pairDisconnect.disabled = pairBusy || !active;
  pairAdmin.disabled = !approvalURL(value);
  if (configuredDeviceOrigin) {
    pairOrigin.value = configuredDeviceOrigin;
    pairOrigin.disabled = true;
    if (value.state === "pending") pairStatus.textContent += " – Freigabe über Music Assistant in Home Assistant öffnen";
  }
}
async function pairAction(action, body) {
  if (pairBusy) return;
  pairBusy = true;
  renderPairing(pairing);
  let failed = false;
  try {
    const response = await fetch("/pairing/" + action, {
      method:"POST", headers:{"Content-Type":"application/json","X-Managed-UI":"1"},
      body:JSON.stringify(body),cache:"no-store",credentials:"omit"
    });
    if (!response.ok) throw new Error("pairing");
    pairing = await response.json();
  } catch {
    // Preserve any pending/connected state so local disconnect is still available.
    failed = true;
  } finally {
    pairBusy = false;
    renderPairing(pairing);
    if (failed) pairStatus.textContent += " – Anfrage fehlgeschlagen";
  }
}
pairAdmin.addEventListener("click", () => {
  const url = approvalURL(pairing);
  if (url && window.confirm("Freigabe auf deinem bekannten Music-Assistant-Server " + pairing.origin + " öffnen?")) {
    window.open(url, "_blank", "noopener,noreferrer");
  }
});
pairStart.addEventListener("click", () => {
  const origin = pairOrigin.value.trim();
  if (window.confirm("Pairing ausschließlich mit deinem bekannten Music-Assistant-Server " + origin + " starten?")) pairAction("start", {origin});
});
pairPoll.addEventListener("click", () => pairAction("poll", {}));
pairDisconnect.addEventListener("click", () => {
  if (window.confirm("Lokale Berechtigung löschen? Die serverseitige Freigabe muss separat widerrufen werden.")) pairAction("disconnect", {});
});
setInterval(() => { if (!pairBusy && pairing.state === "pending") pairAction("poll", {}); }, 5000);
function selectedOrigin() {
  const value = discovered[Number(chooser.value)]?.reported_https;
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password && url.pathname === "/" && !url.search && !url.hash ? url.origin : null;
  } catch { return null; }
}
function renderConnection() {
  const previous = chooser.value;
  chooser.replaceChildren();
  discovered.forEach((s, i) => {
    const option = document.createElement("option");
    option.value = String(i);
    option.textContent = s.address + " · " + s.version;
    chooser.append(option);
  });
  if (discovered.length && Number(previous) < discovered.length) chooser.value = previous || "0";
  chooser.disabled = !discovered.length;
  const origin = selectedOrigin();
  openMA.disabled = !origin;
  originText.textContent = origin ? "Vom Server gemeldete Adresse (nicht verifiziert): " + origin : "";
  hint.textContent = origin ? "Prüfe, ob dies deine bekannte Music-Assistant-Adresse ist." : (discovered.length ? "Kein eindeutiger HTTPS-Zugang gemeldet. Nutze deinen bekannten Music-Assistant-Zugang in Home Assistant." : "Kein Server erkannt.");
}
chooser.addEventListener("change", () => {
  const origin = selectedOrigin();
  openMA.disabled = !origin;
  originText.textContent = origin ? "Vom Server gemeldete Adresse (nicht verifiziert): " + origin : "";
  hint.textContent = origin ? "Prüfe, ob dies deine bekannte Music-Assistant-Adresse ist." : "Kein eindeutiger HTTPS-Zugang gemeldet.";
});
openMA.addEventListener("click", () => {
  const origin = selectedOrigin();
  if (origin && window.confirm("Ist " + origin + " deine bekannte Music-Assistant-Adresse?")) window.open(origin, "_blank", "noopener,noreferrer");
});
async function update() {
  refresh.disabled = true;
  statusNode.textContent = "Suche läuft …";
  serversNode.replaceChildren();
  poStatus.textContent = "Suche läuft …";
  poAddress.textContent = "";
  try {
    const response = await fetch("/status", {cache: "no-store", credentials: "omit"});
    if (!response.ok) throw new Error("status");
    const result = await response.json();
    configuredDeviceOrigin = result.pairing_configured_origin || null;
    if (!pairBusy && result.pairing) renderPairing(result.pairing);
    managed.textContent = result.stale ? "Statusdaten veraltet – Dienst prüfen" : (states[result.state] || "Unbekannt");
    recovery.textContent = result.stale ? "Keine aktuelle Statusprüfung verfügbar." : (actions[result.next_action] || "Status prüfen");
    events.replaceChildren();
    for (const event of (result.events || []).slice(-8).reverse()) {
      const li = document.createElement("li");
      li.textContent = new Date(event.at).toLocaleString() + ": " + (states[event.from] || event.from) + " → " + (states[event.to] || event.to);
      events.append(li);
    }
    checked.textContent = result.checked_at ? "Letzte Prüfung: " + new Date(result.checked_at).toLocaleString() : "";
    provider.textContent = providerStates[result.provider.state] || "Unbekannt";
    pilotNext.textContent = pilotInstruction(result);
    statusNode.textContent = result.servers.length
      ? "Music Assistant gefunden."
      : "Kein Server an den Standardadressen gefunden.";
    poStatus.textContent = result.po_token.reachable
      ? "PO Token Generator erreichbar."
      : "PO Token Generator nicht erreichbar.";
    poAddress.textContent = result.po_token.address || "";
    discovered = result.stale ? [] : result.servers;
    renderConnection();
    for (const server of result.servers) {
      const row = document.createElement("li");
      row.textContent = (server.addresses || [server.address]).join(" / ") + " · Version " + server.version;
      serversNode.append(row);
    }
  } catch {
    discovered = [];
    renderConnection();
    statusNode.textContent = "Serverprüfung nicht verfügbar.";
    poStatus.textContent = "Status unbekannt.";
    managed.textContent = "Status nicht verfügbar";
    provider.textContent = "Unbekannt";
    pilotNext.textContent = "Statusprüfung nicht verfügbar.";
    checked.textContent = ""
  } finally {
    refresh.disabled = false;
  }
}
refresh.addEventListener("click", update);
update();
setInterval(() => { if (!refresh.disabled) update(); }, 60000);
