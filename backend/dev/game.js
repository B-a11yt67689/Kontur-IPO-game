import { el, money, showFinances } from "./finance.js";

const api = "http://127.0.0.1:8000";
const id = new URL(location.href).searchParams.get("session");
const $ = s => document.querySelector(s);
const roles = {cto:"Технический директор", cmo:"Директор по маркетингу", people:"Пипл-менеджер", cfo:"Финансовый директор"};
const phases = {lobby:"Лобби", preparation:"Подготовка команды", act_one:"Решения первого акта",
  act_one_finance:"Финансы первого акта", act_one_completed:"Итог первого акта", act_one_bankrupt:"Банкротство"};
const prefix = "/sessions/" + id;
const key = "ipo." + id + ".";
let token = sessionStorage.getItem(key + "participant");
let view, adminToken, adminPath, refreshId = 0, inFlight = false;

async function request(path, token, method = "GET", body) {
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(api + path, {method, headers, body:JSON.stringify(body), cache:"no-store"});
  const payload = await res.json();
  if (!res.ok) {
    const labels = {401:"Требуется повторный вход",403:"Действие доступно другой роли",409:"Состояние игры изменилось",422:"Проверьте данные формы"};
    const error = new Error((labels[res.status] ?? "Ошибка API") + " (HTTP " + res.status + ")" + (payload.code ? " · " + payload.code : ""));
    error.status = res.status;
    throw error;
  }
  return payload;
}

function handleError(error) {
  $("#status").textContent = error.message || "Не удалось связаться с сервером";
}

function onForm(selector, run) {
  const form = $(selector);
  form.onsubmit = async e => {
    e.preventDefault();
    e.submitter.disabled = true;
    try { await run(Object.fromEntries(new FormData(form))); }
    catch (error) { handleError(error); }
    finally { e.submitter.disabled = false; }
  };
}

function click(button, run) {
  button.onclick = async () => {
    button.disabled = true;
    try { await run(); } catch (error) { handleError(error); }
    finally { button.disabled = false; }
  };
}

function setupAdmin() {
  $("#login").hidden = false;
  onForm("#login", async body => {
    adminToken = (await request("/auth/login", null, "POST", body)).access_token;
    $("#login").reset(); $("#login").hidden = true; $("#create").hidden = false;
    $("#status").textContent = "";
  });
  onForm("#create", async body => {
    const table = await request("/sessions", adminToken, "POST", body);
    adminPath = "/sessions/" + table.id;
    const link = new URL(location.href);
    link.searchParams.set("session", table.id);
    $("#invite-url").value = link.href;
    $("#title").textContent = table.name;
    $("#admin").hidden = false; $("#prepare").hidden = false;
    $("#captain").hidden = true; $("#start").hidden = true;
    $("#status").textContent = "Стол создан. Передайте ссылку игрокам.";
  });
  click($("#copy"), async () => {
    try { await navigator.clipboard.writeText($("#invite-url").value); $("#status").textContent = "Приглашение скопировано"; }
    catch { $("#invite-url").select(); $("#status").textContent = "Скопируйте выделенную ссылку"; }
  });
  click($("#prepare"), async () => {
    await request(adminPath + "/preparation/start", adminToken, "POST");
    $("#prepare").hidden = true; $("#captain").hidden = false;
    $("#status").textContent = "Попросите капитана передать свой UUID из лобби.";
  });
  onForm("#captain", async body => {
    await request(adminPath + "/preparation/captain", adminToken, "PUT", body);
    $("#start").hidden = false;
    $("#status").textContent = "Капитан назначен. Запустите акт, когда игроки займут четыре роли.";
  });
  click($("#start"), async () => {
    await request(adminPath + "/acts/1/start", adminToken, "POST");
    $("#start").hidden = true; $("#captain").hidden = true; $("#status").textContent = "Первый акт начался";
  });
}

function send(action, fields = {}) {
  if (inFlight || sessionStorage.getItem(key + "pending")) return;
  const body = { action, ...fields, command_id:crypto.randomUUID(), expected_version:view.version };
  sessionStorage.setItem(key + "pending", JSON.stringify(body));
  return retry();
}

async function retry() {
  const pending = sessionStorage.getItem(key + "pending");
  if (!pending || inFlight) return;
  inFlight = true;
  render();
  try {
    await request(prefix + "/acts/1/commands", token, "POST", JSON.parse(pending));
    sessionStorage.removeItem(key + "pending");
    $("#status").textContent = "";
  } catch (error) {
    if (error.status >= 400 && error.status < 500) sessionStorage.removeItem(key + "pending");
    handleError(error);
  } finally {
    inFlight = false;
    try { await refresh(); } catch (error) { handleError(error); }
    render();
  }
}

function render() {
  if (!view) return;
  $("#title").textContent = phases[view.phase];
  $("#identity").textContent = [view.name, roles[view.role], view.is_captain ? "Капитан" : null].filter(Boolean).join(" · ");
  const game = $("#game");
  game.replaceChildren();
  const pending = !!sessionStorage.getItem(key + "pending");
  $("#retry").hidden = !pending || inFlight;
  game.inert = pending || inFlight;
  if (view.result || view.phase === "act_one_finance") {
    game.append(showFinances(view, send));
    return;
  }
  const roster = el("section", undefined, "panel");
  roster.append(el("h2", "Команда"));
  const list = el("ul");
  for (const player of view.participants) {
    const role = Object.keys(roles).find(k => view.roles[k] === player.id);
    list.append(el("li", player.display_name + (role ? " · " + roles[role] : "")));
  }
  roster.append(list);
  if (["lobby","preparation"].includes(view.phase)) {
    const label = el("label", "Ваш UUID для назначения капитаном");
    const field = el("input"); field.readOnly = true; field.value = view.participant_id;
    label.append(field); roster.append(label);
  }
  game.append(roster);
  if (view.available_actions.includes("select_role")) {
    const box = el("section", undefined, "panel");
    box.append(el("h2", "Выбрать роль"));
    const group = el("div", undefined, "actions");
    for (const [code, name] of Object.entries(roles)) {
      if (view.roles[code]) continue;
      const button = el("button", name);
      click(button, async () => {
        try { await request(prefix + "/preparation/roles/" + code, token, "PUT", {participant_id:view.participant_id}); }
        finally { await refresh(); }
      });
      group.append(button);
    }
    box.append(group); game.append(box);
  }
  if (view.phase !== "act_one") return;
  const info = el("section", undefined, "panel");
  info.append(el("h2","Состояние акта"), el("p","Клиенты: " + view.act.clients + " · Баланс: " + money(view.act.balance)),
    el("p","Стартовая карточка №" + view.act.starting_bonus.roll + " · " + view.act.starting_bonus.description));
  if (view.marketing_decision) info.append(el("p","Маркетинг подтверждён"));
  game.append(info);
  if (view.available_actions.includes("confirm_marketing")) {
    const form = el("form");
    form.innerHTML = '<h2>Решение по маркетингу</h2><label><span><input type="checkbox" name="seo" checked> Нанять Junior SEO</span></label><label>Рекламный трафик Junior (пусто — без рекламы)<input type="number" min="0" step="1" name="traffic"></label><button>Подтвердить маркетинг</button>';
    form.onsubmit = e => {
      e.preventDefault();
      const raw = form.elements.traffic.value;
      const fields = {advertising_clients:raw === "" ? null : Number(raw)};
      if (!Object.keys(view.marketing_roster).length) fields.hire_seo = form.elements.seo.checked;
      send("confirm_marketing", fields);
    };
    if (Object.keys(view.marketing_roster).length) {
      form.elements.seo.checked = !!view.marketing_roster.seo;
      form.elements.seo.disabled = true;
      form.elements.traffic.disabled = !view.marketing_roster.advertising;
      form.elements.traffic.required = !!view.marketing_roster.advertising;
    }
    game.append(form);
  }
  if (view.available_actions.includes("prepare_finances")) {
    const b = el("button","Перейти к финансам"); b.onclick = () => send("prepare_finances");
    game.append(b);
  }
}

async function refresh() {
  const seq = ++refreshId;
  const next = await request(prefix + "/state", token);
  if (seq !== refreshId) return;
  view = next; render();
}

async function connect() {
  let socket;
  const reconnect = () => {
    $("#socket-status").textContent = "Восстанавливаем соединение";
    window.setTimeout(connect, 1500);
  };
  try {
    await refresh();
    const {ticket} = await request(prefix + "/lobby/ws-ticket", token, "POST");
    socket = new WebSocket(api.replace("http:", "ws:") + prefix + "/lobby/ws", ["ipo-lobby-v1","ticket." + ticket]);
    socket.onopen = () => { $("#socket-status").textContent = "Обновления подключены"; };
    socket.onmessage = () => refresh().catch(handleError);
    socket.onclose = reconnect;
  } catch (error) {
    if (error.status === 401) {
      sessionStorage.removeItem(key + "participant"); sessionStorage.removeItem(key + "pending");
      $("#join").hidden = false; $("#game").replaceChildren(); $("#retry").hidden = true; view = null;
    } else { reconnect(); }
    handleError(error);
  }
}

if (id === null) setupAdmin();
else if (/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) {
  $("#retry").onclick = retry;
  $("#title").textContent = "Вход за стол";
  onForm("#join", async body => {
    const member = await request(prefix + "/participants", null, "POST", body);
    token = member.participant_credential;
    sessionStorage.setItem(key + "participant", token);
    $("#join").hidden = true; $("#status").textContent = "";
    await connect();
  });
  if (token) connect(); else $("#join").hidden = false;
} else $("#status").textContent = "В приглашении указан некорректный UUID стола";
