/* floating-edit-btn.js — кнопки «Редактировать» и «Модерация» на каждой странице.
 * Подключается в mkdocs.yml как extra_javascript.
 *
 * - «✎ Редактировать» — всегда видна, ведёт на /ui/edit/<slug>
 * - «🛡 Модерация» — только для залогиненных с ролью moderator/admin
 */
(function () {
  function currentSlug() {
    var p = window.location.pathname;
    p = p.replace(/\/+$/, '').replace(/^\/+/, '');
    if (!p || p === 'index.html') return 'index';
    return p;
  }

  var btnStyle = {
    zIndex: 9999,
    padding: '10px 16px',
    background: '#ff6b2c',
    color: '#fff',
    borderRadius: '8px',
    textDecoration: 'none',
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    fontSize: '14px',
    fontWeight: '600',
    boxShadow: '0 4px 12px rgba(0,0,0,.3)',
    opacity: '0.9',
    display: 'inline-block',
  };
  var modBtnStyle = Object.assign({}, btnStyle, { background: '#1e2a4a', marginLeft: '8px' });

  function hoverify(a) {
    a.onmouseenter = function () { a.style.opacity = '1'; };
    a.onmouseleave = function () { a.style.opacity = '0.9'; };
  }

  function makeEditBtn() {
    var a = document.createElement('a');
    a.href = '/ui/edit/' + currentSlug();
    a.innerHTML = '✎ Редактировать';
    a.title = 'Предложить правку';
    Object.assign(a.style, btnStyle);
    hoverify(a);
    return a;
  }

  function makeModBtn() {
    var a = document.createElement('a');
    a.href = '/ui/moderation.html';
    a.innerHTML = '🛡 Модерация';
    a.title = 'Очередь модерации';
    Object.assign(a.style, modBtnStyle);
    hoverify(a);
    return a;
  }

  function checkModerator() {
    return fetch('/api/v1/auth/me', { credentials: 'include' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (u) {
        if (!u) return null;
        return (u.roles.indexOf('moderator') !== -1 || u.roles.indexOf('admin') !== -1) ? u : null;
      })
      .catch(function () { return null; });
  }

  function mount() {
    var container = document.createElement('div');
    container.style.cssText = 'position:fixed;bottom:20px;right:20px;z-index:9999;';
    var edit = makeEditBtn();
    container.appendChild(edit);

    // проверяем, модератор ли пользователь
    checkModerator().then(function (u) {
      if (u) container.appendChild(makeModBtn());
    });

    document.body.appendChild(container);
  }

  if (document.body) mount();
  else document.addEventListener('DOMContentLoaded', mount);
})();