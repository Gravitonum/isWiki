/* docs/js/rag-chat.js — виджет «ИИ-советник попаданца» для базы знаний isWiki */
(function () {
  'use strict';

  var API_CHAT_URL = '/api/v1/chat/completions';

  var QUICK_QUESTIONS = [
    'Как сделать железо из руды?',
    'Чего не хватает для паровой машины?',
    'Как получить стекло?',
    'Как сделать порох и какие риски?'
  ];

  var messagesHistory = [];
  var isStreaming = false;
  var authState = null; // null | 'authed' | 'anon'

  // Проверка авторизации: true при валидной сессии, иначе false.
  function checkAuth() {
    return fetch('/api/v1/auth/me', { credentials: 'include' })
      .then(function (r) { return r.ok; })
      .catch(function () { return false; });
  }

  // Простой markdown-парсер для форматирования ответов
  function renderMarkdown(md) {
    if (!md) return '';
    var escaped = md
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');

    // Заголовки ###, ##, #
    escaped = escaped.replace(/^### (.*$)/gim, '<h4 style="margin:8px 0 4px;font-size:14px;font-weight:700;">$1</h4>');
    escaped = escaped.replace(/^## (.*$)/gim, '<h3 style="margin:10px 0 6px;font-size:15px;font-weight:700;">$1</h3>');
    escaped = escaped.replace(/^# (.*$)/gim, '<h2 style="margin:12px 0 6px;font-size:16px;font-weight:700;">$1</h2>');

    // Жирный и курсив
    escaped = escaped.replace(/\*\*(.*?)\*\*/gim, '<strong>$1</strong>');
    escaped = escaped.replace(/\*(.*?)\*/gim, '<em>$1</em>');

    // Ссылки: [текст](/url/)
    escaped = escaped.replace(/\[([^\]]+)\]\(([^)]+)\)/gim, '<a href="$2" target="_blank" rel="noopener">$1</a>');

    // Инлайн код
    escaped = escaped.replace(/`([^`]+)`/gim, '<code style="background:rgba(0,0,0,0.06);padding:2px 4px;border-radius:3px;font-size:12px;">$1</code>');

    // Списки
    escaped = escaped.replace(/^\s*-\s+(.*$)/gim, '<li style="margin-left:16px;">$1</li>');
    escaped = escaped.replace(/^\s*\d+\.\s+(.*$)/gim, '<li style="margin-left:16px;">$1</li>');

    // Переносы строк
    escaped = escaped.replace(/\n\n/g, '<div style="height:8px;"></div>');
    escaped = escaped.replace(/\n/g, '<br>');

    return escaped;
  }

  function createChatUI() {
    // 1. Кнопка-лаунчер
    var launcher = document.createElement('button');
    launcher.id = 'ragChatLauncher';
    launcher.className = 'rag-chat-launcher';
    launcher.setAttribute('aria-label', 'Открыть ИИ-советник');
    launcher.innerHTML =
      '<svg viewBox="0 0 24 24"><path d="M12 2C6.477 2 2 6.477 2 12c0 1.821.487 3.53 1.338 5L2.5 21.5l4.646-.826A9.957 9.957 0 0012 22c5.523 0 10-4.477 10-10S17.523 2 12 2zm1 14h-2v-2h2v2zm0-4h-2V7h2v5z"/></svg>' +
      '<span>💬 Советник</span>';

    // 2. Окно чата
    var windowEl = document.createElement('div');
    windowEl.id = 'ragChatWindow';
    windowEl.className = 'rag-chat-window';
    windowEl.innerHTML =
      '<div class="rag-chat-header">' +
        '<div class="rag-chat-header-info">' +
          '<div class="rag-chat-header-title">ИИ-Советник попаданца</div>' +
          '<div class="rag-chat-header-sub">Энциклопедия технологий «Мир наизнанку»</div>' +
        '</div>' +
        '<div class="rag-chat-header-actions">' +
          '<button class="rag-chat-btn-icon" id="ragChatClear" title="Очистить диалог">↺</button>' +
          '<button class="rag-chat-btn-icon" id="ragChatClose" title="Закрыть">✕</button>' +
        '</div>' +
      '</div>' +
      '<div class="rag-chat-messages" id="ragChatMessages"></div>' +
      '<div class="rag-chat-input-area">' +
        '<div class="rag-chat-input-row">' +
          '<input type="text" class="rag-chat-input" id="ragChatInput" placeholder="Спросить о технологии или узком месте..." autocomplete="off">' +
          '<button class="rag-chat-send-btn" id="ragChatSend" aria-label="Отправить">' +
            '<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/></svg>' +
          '</button>' +
        '</div>' +
        '<div class="rag-chat-disclaimer">Советник анализирует статьи базы знаний и выявляет узкие места</div>' +
      '</div>';

    document.body.appendChild(launcher);
    document.body.appendChild(windowEl);

    var messagesEl = windowEl.querySelector('#ragChatMessages');
    var inputEl = windowEl.querySelector('#ragChatInput');
    var sendBtn = windowEl.querySelector('#ragChatSend');
    var closeBtn = windowEl.querySelector('#ragChatClose');
    var clearBtn = windowEl.querySelector('#ragChatClear');

    function toggleChat() {
      var isOpen = windowEl.classList.contains('open');
      if (isOpen) {
        windowEl.classList.remove('open');
        return;
      }
      windowEl.classList.add('open');
      // Проверяем авторизацию при каждом открытии (в т.ч. вход в другой вкладке).
      checkAuth().then(function (authed) {
        authState = authed ? 'authed' : 'anon';
        if (authed) setAuthedUI();
        else renderAuthGate();
      });
    }

    launcher.addEventListener('click', toggleChat);
    closeBtn.addEventListener('click', function () {
      windowEl.classList.remove('open');
    });

    clearBtn.addEventListener('click', function () {
      if (authState !== 'authed') return; // аноним не должен сбрасывать экран авторизации
      messagesHistory = [];
      messagesEl.innerHTML = '';
      showWelcomeMessage();
    });

    function scrollToBottom() {
      messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function showWelcomeMessage() {
      var welcomeDiv = document.createElement('div');
      welcomeDiv.className = 'rag-chat-msg assistant';
      welcomeDiv.innerHTML =
        '<div>Приветствую, прогрессор! Я отвечу на любые вопросы по технологическим цепочкам, материалам и узким местам развития.</div>' +
        '<div style="margin-top:8px;font-size:12px;font-weight:600;opacity:0.8;">Частые вопросы:</div>' +
        '<div class="rag-chat-chips" id="ragChatChips"></div>';

      messagesEl.appendChild(welcomeDiv);

      var chipsContainer = welcomeDiv.querySelector('#ragChatChips');
      QUICK_QUESTIONS.forEach(function (q) {
        var chip = document.createElement('button');
        chip.className = 'rag-chat-chip';
        chip.textContent = q;
        chip.addEventListener('click', function () {
          inputEl.value = q;
          handleSend();
        });
        chipsContainer.appendChild(chip);
      });

      scrollToBottom();
    }

    // Экран для неавторизованных: приглашение войти вместо чата.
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

    // Возвращаем активный ввод авторизованному пользователю.
    function setAuthedUI() {
      inputEl.disabled = false;
      sendBtn.disabled = false;
      if (messagesHistory.length === 0) {
        messagesEl.innerHTML = ''; // убираем экран авторизации, если он был
        showWelcomeMessage();
      }
    }

    async function handleSend() {
      var text = inputEl.value.trim();
      if (!text || isStreaming) return;

      // Очищаем инпут
      inputEl.value = '';
      inputEl.disabled = true;
      sendBtn.disabled = true;
      isStreaming = true;

      // Добавляем сообщение пользователя в UI
      var userMsgEl = document.createElement('div');
      userMsgEl.className = 'rag-chat-msg user';
      userMsgEl.textContent = text;
      messagesEl.appendChild(userMsgEl);

      // Добавляем плейсхолдер сообщения ассистента с индикатором загрузки
      var assistantMsgEl = document.createElement('div');
      assistantMsgEl.className = 'rag-chat-msg assistant';
      assistantMsgEl.innerHTML =
        '<div class="rag-content"><div class="rag-typing-dots"><span></span><span></span><span></span></div></div>' +
        '<div class="rag-chat-sources" style="display:none;">' +
          '<div class="rag-chat-sources-title">📚 Первоисточники базы знаний:</div>' +
          '<div class="rag-sources-list"></div>' +
        '</div>';
      messagesEl.appendChild(assistantMsgEl);
      scrollToBottom();

      var contentEl = assistantMsgEl.querySelector('.rag-content');
      var sourcesEl = assistantMsgEl.querySelector('.rag-chat-sources');
      var sourcesListEl = assistantMsgEl.querySelector('.rag-sources-list');

      messagesHistory.push({ role: 'user', content: text });

      var assistantText = '';
      var hasReceivedDelta = false;

      try {
        var response = await fetch(API_CHAT_URL, {
          method: 'POST',
          credentials: 'include',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            messages: messagesHistory,
            stream: true,
            temperature: 0.2,
          }),
        });

        if (!response.ok) {
          var errorData = await response.text();
          throw new Error('Ошибка сервера [' + response.status + ']: ' + errorData);
        }

        var reader = response.body.getReader();
        var decoder = new TextDecoder('utf-8');
        var buffer = '';

        while (true) {
          var res = await reader.read();
          if (res.done) break;
          buffer += decoder.decode(res.value, { stream: true });

          var lines = buffer.split('\n\n');
          buffer = lines.pop(); // неполный хвост остается в буфере

          for (var i = 0; i < lines.length; i++) {
            var block = lines[i].trim();
            if (!block) continue;

            var eventMatch = block.match(/^event:\s*(\w+)/);
            var dataMatch = block.match(/data:\s*(.+)$/m);

            var eventType = eventMatch ? eventMatch[1] : 'message';
            var dataContent = dataMatch ? dataMatch[1] : '';

            if (eventType === 'context') {
              try {
                var sources = JSON.parse(dataContent);
                if (sources && sources.length > 0) {
                  sourcesListEl.innerHTML = '';
                  sources.forEach(function (src) {
                    var a = document.createElement('a');
                    a.className = 'rag-chat-source-item';
                    a.href = '/' + src.slug.replace(/^\/+|\/+$/g, '') + '/';
                    a.target = '_blank';
                    a.textContent = src.title;
                    sourcesListEl.appendChild(a);
                  });
                  sourcesEl.style.display = 'block';
                }
              } catch (e) {
                console.error('Ошибка парсинга источников:', e);
              }
            } else if (eventType === 'delta') {
              try {
                var deltaObj = JSON.parse(dataContent);
                if (deltaObj && deltaObj.delta) {
                  if (!hasReceivedDelta) {
                    contentEl.innerHTML = '';
                    hasReceivedDelta = true;
                  }
                  assistantText += deltaObj.delta;
                  contentEl.innerHTML = renderMarkdown(assistantText);
                  scrollToBottom();
                }
              } catch (e) {
                console.error('Ошибка парсинга дельты:', e);
              }
            } else if (eventType === 'done' || dataContent === '[DONE]') {
              break;
            }
          }
        }

        if (!hasReceivedDelta && assistantText === '') {
          contentEl.innerHTML = 'Ответ сформирован.';
        }

        messagesHistory.push({ role: 'assistant', content: assistantText });

      } catch (err) {
        console.error('Chat error:', err);
        contentEl.innerHTML = '<span style="color:#ef4444;">⚠️ Произошла ошибка при обращении к советнику. Попробуйте снова чуть позже.</span>';
      } finally {
        isStreaming = false;
        inputEl.disabled = false;
        sendBtn.disabled = false;
        inputEl.focus();
        scrollToBottom();
      }
    }

    sendBtn.addEventListener('click', handleSend);
    inputEl.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        handleSend();
      }
    });
  }

  function mount() {
    if (document.getElementById('ragChatLauncher')) return;
    if (!document.body) return;
    createChatUI();
  }

  // Поддержка Material for MkDocs (instant navigation)
  if (typeof document$ !== 'undefined') {
    document$.subscribe(mount);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mount);
  } else {
    mount();
  }
})();
