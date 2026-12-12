"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const form = byId("operation"), action = byId("action"), identifier = byId("identifier");
  const password = byId("password"), username = byId("username"), confirm = byId("confirm");
  const button = byId("submit"), result = byId("result");
  let busy = false;
  function show(message) { result.textContent = message; }
  function change() {
    byId("identifier-label").textContent = action.value === "approve" ? "Pairing-Code" : "Berechtigungs-ID";
    identifier.value = ""; confirm.checked = false; show("");
  }
  action.addEventListener("change", change);
  async function post(path, body, token) {
    // All requests remain on the exact Music Assistant origin. Never follow redirects.
    const headers = {"Content-Type":"application/json"};
    if (token) headers.Authorization = "Bearer " + token;
    const r = await fetch(path, {method:"POST", headers, body:JSON.stringify(body),
      redirect:"error", cache:"no-store", credentials:"omit", referrerPolicy:"no-referrer", mode:"same-origin"});
    let value = {};
    try { value = await r.json(); } catch {}
    return {ok:r.ok, status:r.status, value};
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (busy || !confirm.checked || location.protocol !== "https:") return;
    const operation = action.value;
    const id = identifier.value.trim();
    const code = id.toUpperCase().replace(/-/g,"");
    if (operation === "approve" ? !/^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{8}$/.test(code)
        : operation !== "revoke" || !/^[a-f0-9]{32}$/.test(id)) {
      show("Code oder Berechtigungs-ID ungültig."); return;
    }
    busy = true; button.disabled = true; action.disabled = true;
    let token = null, message = "Vorgang fehlgeschlagen.";
    try {
      // Use MA's own built-in authentication and rate limiter; no separate password store.
      const loginRequest = post("/auth/login", {provider_id:"builtin", device_name:"Managed Music approval",
        credentials:{username:username.value, password:password.value}});
      password.value = "";
      const login = await loginRequest;
      if (!login.ok || login.value.success !== true || typeof login.value.token !== "string") {
        message = "Native Music-Assistant-Anmeldung fehlgeschlagen.";
        return;
      }
      token = login.value.token;
      if (login.value.user?.role !== "admin") {
        message = "Administratorrechte sind erforderlich."; return;
      }
      const payload = operation === "approve" ? {user_code:code, confirm_scope:"ytmusic.status.read"} : {grant_id:id};
      const response = await post("/managed-music/v1/" + operation, payload, token);
      const state = response.value.state;
      const messages = {approved:"Freigabe erteilt. Der Auth Manager kann sie jetzt abrufen.",
        already_approved:"Code wurde bereits freigegeben.", revoked:"Serverseitige Berechtigung widerrufen (falls vorhanden).",
        invalid_or_expired:"Code oder Berechtigung ungültig oder abgelaufen.",
        forbidden:"Music Assistant hat den Zugriff verweigert.", rate_limited:"Zu viele Anfragen. Später erneut versuchen."};
      message = messages[state] || (response.status === 403 ? messages.forbidden : "Music Assistant konnte den Vorgang nicht abschließen.");
      if (response.ok && ["approved","revoked","already_approved"].includes(state)) identifier.value = "";
    } catch { message = "Music Assistant nicht erreichbar oder Anfrage abgelehnt."; }
    finally {
      password.value = ""; confirm.checked = false;
      if (token) {
        try {
          const logout = await post("/auth/logout", {}, token);
          if (!logout.ok || logout.value.success !== true) throw new Error("logout");
        } catch { message += " Sitzung konnte nicht widerrufen werden. Bitte in MA die Sitzung „Managed Music approval“ widerrufen."; }
      }
      token = null; busy = false; button.disabled = false; action.disabled = false; show(message);
    }
  });
})();
