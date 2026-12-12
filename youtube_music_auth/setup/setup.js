"use strict";
const statusNode = document.getElementById("status");
const serversNode = document.getElementById("servers");
const poStatus = document.getElementById("po-status");
const poAddress = document.getElementById("po-address");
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
    statusNode.textContent = result.servers.length
      ? "Music Assistant gefunden. Autorisierung noch nicht eingerichtet."
      : "Kein Server an den Standardadressen gefunden.";
    poStatus.textContent = result.po_token.reachable
      ? "PO Token Generator erreichbar."
      : "PO Token Generator nicht erreichbar.";
    poAddress.textContent = result.po_token.address;
    for (const server of result.servers) {
      const row = document.createElement("li");
      row.textContent = server.address + " · Version " + server.version;
      serversNode.append(row);
    }
  } catch {
    statusNode.textContent = "Serverprüfung nicht verfügbar.";
    poStatus.textContent = "Status unbekannt."
  } finally {
    refresh.disabled = false;
  }
}
refresh.addEventListener("click", update);
update();
