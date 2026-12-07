// resources-map.js — интерактивная карта месторождений (Leaflet + OpenStreetMap).
// Подключается в mkdocs.yml через extra_javascript (пара к docs/js/resources-data.js).
// Работает и с navigation.instant: ждёт появления #resource-map в DOM и
// пересчитывает размер карты при изменении контейнера.
(function () {
  // Цвет маркера по типу ресурса.
  var TYPES = {
    'Топливное': '#37474f',   // уголь, нефть, газ, битуминозные пески
    'Металлы': '#d84315',     // железо, медь, никель, золото, литий, марганец
    'Нерудные': '#1565c0',    // апатит и прочие промышленные минералы
    'Самоцветы': '#6a1b9a'    // алмазы и прочие поделочные/ювелирные
  };

  // Состояние карты по умолчанию: все точки включены,
  // центр — Москва, масштаб ~500 км от центра (зум 7 при обычной ширине окна).
  var DEFAULT_CENTER = [55.75, 37.62];
  var DEFAULT_ZOOM = 7;

  var map = null;

  function popupHtml(r) {
    var h = '<div class="map-popup">';
    h += '<strong>' + r.name + '</strong><br>';
    h += '<span class="badge badge-ru">' + r.region + '</span> ';
    h += '<span class="badge badge-modern">' + r.type + '</span><br>';
    if (r.since) h += '<b>Когда:</b> ' + r.since + '<br>';
    if (r.volume) h += '<b>Объёмы:</b> ' + r.volume + '<br>';
    if (r.note) h += '<em>' + r.note + '</em><br>';
    if (r.link) h += '<a href="' + r.link + '">Статья в вики &rarr;</a>';
    return h + '</div>';
  }

  function init() {
    var el = document.getElementById('resource-map');
    if (!el || el.dataset.mapReady === '1') return;
    if (typeof L === 'undefined') {
      el.innerHTML = '<p>Не удалось загрузить скрипт карты (Leaflet). Обновите страницу.</p>';
      return;
    }
    el.dataset.mapReady = '1';

    var data = window.ISWIKI_RESOURCES || [];
    // Атрибуция OSM обязательна по Tile Usage Policy — выводим её подписью
    // под картой в разметке страницы (атрибуцию Leaflet убрали: для UI не нужна).
    var mapOpts = { scrollWheelZoom: true, attributionControl: false };
    map = L.map(el, mapOpts).setView(DEFAULT_CENTER, DEFAULT_ZOOM);

    // Тайлы tile.openstreetmap.org: запросы из браузера несут заголовок Referer —
    // этого достаточно для идентификации клиента (требование Tile Usage Policy OSM).
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19
    }).addTo(map);

    // Все маркеры на карте сразу: цвет — тип ресурса,
    // регион виден в карточке точки (бейдж во всплывающем окне).
    var all = L.layerGroup();
    data.forEach(function (r) {
      var color = TYPES[r.type] || '#607d8b';
      var marker = L.circleMarker([r.lat, r.lon], {
        radius: 8,
        color: '#ffffff',
        weight: 2,
        fillColor: color,
        fillOpacity: 0.85
      }).bindPopup(popupHtml(r));
      all.addLayer(marker);
    });
    all.addTo(map);

    // Ссылка для отладки/встраивания из других скриптов страницы.
    window.resourceMap = map;

    // Material может заменить контент (instant navigation) — пересчитываем размер.
    if (window.ResizeObserver) {
      new ResizeObserver(function () { if (map) map.invalidateSize(); }).observe(el);
    }
    window.addEventListener('resize', function () { if (map) map.invalidateSize(); });
  }

  // Скрипты extra_javascript грузятся в <head> до появления body:
  // ждём DOM и следим за заменой контента при navigation.instant.
  function boot() {
    init();
    if (window.MutationObserver) {
      new MutationObserver(init).observe(document.documentElement, { childList: true, subtree: true });
    } else {
      document.addEventListener('DOMContentLoaded', init);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
