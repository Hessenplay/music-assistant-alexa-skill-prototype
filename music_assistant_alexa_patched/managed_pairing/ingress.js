"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const form = byId("operation"), action = byId("action"), identifier = byId("identifier");
  const confirm = byId("confirm"), button = byId("submit"), result = byId("result");
  let busy = false;
  action.addEventListener("change", () => {
    byId("identifier-label").textContent = action.value === "approve" ? "Pairing-Code" : "Berechtigungs-ID";
    identifier.value = ""; confirm.checked = false; result.textContent = "";
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (busy || !confirm.checked) return;
    if (location.protocol !== "https:") {
      result.textContent = "Bitte den geschützten HTTPS-Zugang zu Home Assistant verwenden."; return;
    }
    const op = action.value, id = identifier.value.trim(), code = id.toUpperCase().replace(/-/g,"");
    if (op === "approve" ? !/^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$/.test(code)
        : op !== "revoke" || !/^[a-f0-9]{32}$/.test(id)) {
      result.textContent = "Code oder Berechtigungs-ID ungültig."; return;
    }
    busy = true; button.disabled = true; action.disabled = true;
    try {
      const response = await fetch("./" + op, {method:"POST",
        headers:{"Content-Type":"application/json","X-Managed-Approval":"1"},
        body:JSON.stringify(op === "approve" ? {user_code:code,confirm_scope:"ytmusic.status.read"} : {grant_id:id}),
        mode:"same-origin", credentials:"same-origin", referrerPolicy:"origin", redirect:"error", cache:"no-store"});
      const data = await response.json();
      const messages = {approved:"Freigabe erteilt.",already_approved:"Bereits freigegeben.",
        revoked:"Berechtigung widerrufen.",forbidden:"Zugriff verweigert.",
        invalid_or_expired:"Code ungültig oder abgelaufen.",rate_limited:"Zu viele Anfragen."};
      result.textContent = (messages[data.state] || "Vorgang fehlgeschlagen.") + (data.state === "forbidden" && data.reason ? " (" + data.reason + ")" : "");
      if (response.ok && ["approved","revoked","already_approved"].includes(data.state)) identifier.value = "";
    } catch { result.textContent = "Ingress-Anfrage fehlgeschlagen."; }
    finally { busy = false; button.disabled = false; action.disabled = false; confirm.checked = false; }
  });
})();
