"use strict";
const statusNode = document.getElementById("status");
const serversNode = document.getElementById("servers");
const poStatus = document.getElementById("po-status");
const poAddress = document.getElementById("po-address");
const managed = document.getElementById("managed-status");
const checked = document.getElementById("checked-at");
const provider = document.getElementById("provider-status");
const states = {starting:"Initialisierung",ma_unreachable:"Music Assistant nicht erreichbar",po_unreachable:"PO Token Generator nicht erreichbar",ma_authorization_required:"MA-Autorisierung erforderlich",ma_configuration_invalid:"MA-Konfiguration ungültig",provider_setup_required:"Provider nicht geladen",provider_loaded:"Provider geladen – Wiedergabe nicht verifiziert",provider_degraded:"Provider eingeschränkt",provider_status_unknown:"Provider-Status unbekannt",check_failed:"Prüfung fehlgeschlagen"};
const providerStates = {not_configured:"Nicht verbunden",invalid_configuration:"Konfiguration ungültig",authorization_required:"MA-Zugang abgelehnt",not_loaded:"Kein sichtbarer YouTube-Music-Provider geladen",loaded:"Geladen",degraded:"Eingeschränkt",unreachable:"API nicht erreichbar",invalid_response:"Ungültige API-Antwort",unknown:"Unbekannt"};
const recovery = document.getElementById("recovery-action");
const events = document.getElementById("health-events");
const actions = {wait_for_initial_check:"Erste Prüfung abwarten",check_ma_service:"Music-Assistant-Dienst prüfen",check_po_service:"PO-Token-Dienst prüfen",authorize_ma_status:"MA-Statuszugriff autorisieren",correct_ma_configuration:"App-Konfiguration prüfen",open_ma_provider_setup:"Provider in Music Assistant einrichten",verify_playback_in_ma:"Wiedergabe in Music Assistant prüfen",inspect_provider_in_ma:"Providerfehler in Music Assistant prüfen",check_ma_api:"MA-API-Verbindung prüfen",inspect_service_health:"Managed-Service-Status prüfen"};
const refresh = document.getElementById("refresh");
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
    statusNode.textContent = result.servers.length
      ? "Music Assistant gefunden."
      : "Kein Server an den Standardadressen gefunden.";
    poStatus.textContent = result.po_token.reachable
      ? "PO Token Generator erreichbar."
      : "PO Token Generator nicht erreichbar.";
    poAddress.textContent = result.po_token.address || "";
    for (const server of result.servers) {
      const row = document.createElement("li");
      row.textContent = server.address + " · Version " + server.version;
      serversNode.append(row);
    }
  } catch {
    statusNode.textContent = "Serverprüfung nicht verfügbar.";
    poStatus.textContent = "Status unbekannt.";
    managed.textContent = "Status nicht verfügbar";
    provider.textContent = "Unbekannt";
    checked.textContent = ""
  } finally {
    refresh.disabled = false;
  }
}
refresh.addEventListener("click", update);
update();
setInterval(() => { if (!refresh.disabled) update(); }, 60000);
