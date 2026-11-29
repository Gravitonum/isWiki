# Советник: доступ только для авторизованных — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Анонимный посетитель видит виджет Советника, но при открытии получает приглашение авторизоваться со ссылкой на форму логина; залогиненный работает как прежде.

**Architecture:** Только фронтенд. Виджет `docs/js/rag-chat.js` при каждом открытии проверяет `GET /api/v1/auth/me` (с `credentials: 'include'`) и рендерит либо обычный чат, либо экран-приглашение. Бэкенд уже требует сессию — не трогаем. Стили — в `docs/css/rag-chat.css`.

**Tech Stack:** Ванильный JS (IIFE, без сборщика), CSS, MkDocs Material.

**Spec:** `superpowers/specs/2026-11-29-advisor-auth-gate-design.md`

## Global Constraints

- Без изменений бэкенда: `POST /api/v1/chat/completions` уже под `get_current_user` (`services/api/app/routers/chat.py:32`).
- Виджет остаётся видимым для всех; скрывать лаунчер для анонимов нельзя.
- Ссылка на логин: `/ui/auth.html?next=<текущий путь>` (auth.html поддерживает `next`, `services/api/app/static/ui/auth.html:138`).
- Тексты — на русском, в стиле виджета.
- Нет JS-тест-раннера в проекте; проверка — `node --check` + ручная проверка в браузере. Не добавлять тест-фреймворк.

## Review Focus

- **Аноним открывает чат** → видит приглашение войти, инпут и отправка `disabled`, чипсов нет. (Task 1)
- **Сетевая ошибка `/auth/me`** → трактуется как аноним (не ломает страницу). (Task 1)
- **Залогиненный** → поведение не изменилось: welcome + чипсы, инпут активен. (Task 1)
- **Повторное открытие после логина в другой вкладке** → подхватывает новое состояние (проверка при каждом открытии). (Task 1)
- **Тёмная тема** → экран-приглашение читаем (фон/текст/кнопка). (Task 2)

---

### Task 1: Гейт авторизации в виджете

**Files:**
- Modify: `docs/js/rag-chat.js`
- Test: нет JS-раннера; проверка `node --check` + вручную

**Interfaces:**
- Consumes: `GET /api/v1/auth/me` → 200 при сессии, 401 без.
- Produces: функции `checkAuth(): Promise<boolean>`, `renderAuthGate(): void`, `setAuthedUI(): void`; переменная `authState` (`null | 'authed' | 'anon'`); DOM-узел `.rag-chat-login-btn` (класс для Task 2).

- [ ] **Step 1: Добавить `credentials: 'include'` в чат-запрос**

В `handleSend()` в `fetch(API_CHAT_URL, {...})` добавить в объект опций:
`credentials: 'include',`

- [ ] **Step 2: Добавить `checkAuth` и состояние**

Рядом с `var isStreaming = false;` добавить `var authState = null;`.
Добавить функцию:
```js
function checkAuth() {
  return fetch('/api/v1/auth/me', { credentials: 'include' })
    .then(function (r) { return r.ok; })
    .catch(function () { return false; });
}
```

- [ ] **Step 3: Добавить `renderAuthGate` и `setAuthedUI`**

Внутри `createChatUI()` (после `showWelcomeMessage`) добавить:
```js
function renderAuthGate() {
  messagesEl.innerHTML = '';
  var gate = document.createElement('div');
  gate.className = 'rag-chat-msg assistant';
  var next = encodeURIComponent(window.location.pathname);
  gate.innerHTML =
    '<div><strong>Нужна авторизация.</strong></div>' +
    '<div style="margin-top:6px;">Советник доступен только авторизованным пользователям. Войдите, чтобы получать ответы.</div>' +
    '<div style="margin-top:10px;"><a class="rag-chat-login-btn" href="/ui/auth.html?next=' + next + '">Войти</a></div>';
  messagesEl.appendChild(gate);
  inputEl.disabled = true;
  sendBtn.disabled = true;
  scrollToBottom();
}

function setAuthedUI() {
  inputEl.disabled = false;
  sendBtn.disabled = false;
  if (messagesHistory.length === 0) showWelcomeMessage();
}
```

- [ ] **Step 4: Переписать `toggleChat` — проверка при каждом открытии**

Заменить тело `toggleChat` на:
```js
function toggleChat() {
  var isOpen = windowEl.classList.contains('open');
  if (isOpen) { windowEl.classList.remove('open'); return; }
  windowEl.classList.add('open');
  checkAuth().then(function (authed) {
    authState = authed ? 'authed' : 'anon';
    if (authed) setAuthedUI();
    else renderAuthGate();
  });
}
```

- [ ] **Step 5: Проверить синтаксис**

Run: `node --check docs/js/rag-chat.js`
Expected: без вывода, код 0.

- [ ] **Step 6: Ручная проверка (браузер)**

Открыть сайт (например `http://localhost:8080/`), в режиме без сессии открыть Советник → видно «Нужна авторизация» + кнопка «Войти», инпут неактивен. Кнопка ведёт на `/ui/auth.html?next=...`. Залогиниться → вернуться на страницу → Советник работает как раньше.

- [ ] **Step 7: Commit**

```bash
git add docs/js/rag-chat.js
git commit -m "feat: гейт авторизации в виджете Советника"
```

---

### Task 2: Стили экрана-приглашения

**Files:**
- Modify: `docs/css/rag-chat.css`
- Test: нет JS-раннера; проверка `node --check` не применим — визуальная проверка

**Interfaces:**
- Consumes: класс `.rag-chat-login-btn` из Task 1.
- Produces: стили `.rag-chat-login-btn` (светлая + тёмная тема).

- [ ] **Step 1: Добавить стили кнопки входа**

В конец `docs/css/rag-chat.css` добавить:
```css
.rag-chat-login-btn {
  display: inline-block;
  padding: 8px 16px;
  background: #4f46e5;
  color: #ffffff;
  border-radius: 8px;
  text-decoration: none !important;
  font-weight: 600;
  font-size: 13px;
}
.rag-chat-login-btn:hover { background: #4338ca; }

[data-md-color-scheme="slate"] .rag-chat-login-btn {
  background: #6366f1;
  color: #ffffff;
}
[data-md-color-scheme="slate"] .rag-chat-login-btn:hover { background: #818cf8; }
```

- [ ] **Step 2: Визуальная проверка**

Открыть сайт без сессии, открыть Советник в светлой и тёмной теме → кнопка «Войти» читаема, не сливается с фоном.

- [ ] **Step 3: Commit**

```bash
git add docs/css/rag-chat.css
git commit -m "style: кнопка входа на экране авторизации Советника"
```