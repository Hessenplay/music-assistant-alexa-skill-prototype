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
    managed.textContent = states[result.state] || "Unbekannt";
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
