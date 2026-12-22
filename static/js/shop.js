// Магазин: галерея товару, кошик без кнопки «Оновити», поле адреси
// лише для Нової пошти. Без скрипта все працює формами — він лише зручність.
(function () {
  // Галерея: мініатюра підставляє своє фото в головне.
  document.querySelectorAll('[data-gallery]').forEach(function (gallery) {
    var main = gallery.querySelector('[data-gallery-main]');
    gallery.querySelectorAll('[data-gallery-thumb]').forEach(function (thumb) {
      thumb.addEventListener('click', function () {
        main.src = thumb.dataset.galleryThumb;
        gallery.querySelectorAll('.shop-thumb').forEach(function (t) {
          t.classList.toggle('is-active', t === thumb);
        });
      });
    });
  });

  // Варіант зі своєю ціною (фасування, об'єм): обрали — ціна вгорі стала його.
  var price = document.querySelector('[data-price]');
  document.querySelectorAll('[data-option-price]').forEach(function (option) {
    var input = option.querySelector('input');
    var sync = function () { if (input.checked) price.textContent = option.dataset.optionPrice; };
    input.addEventListener('change', sync);
    sync();
  });

  // Перехід на оплату WayForPay: форма з підписаними полями йде сама.
  document.querySelectorAll('[data-autosubmit]').forEach(function (form) { form.submit(); });

  // Кошик: змінили кількість — форма йде сама, кнопка «Оновити» не потрібна.
  document.querySelectorAll('[data-cart-form]').forEach(function (form) {
    var button = form.querySelector('[data-cart-update]');
    if (button) button.hidden = true;
    var timer;
    form.querySelectorAll('input[type=number]').forEach(function (input) {
      input.addEventListener('change', function () {
        clearTimeout(timer);
        timer = setTimeout(function () { form.submit(); }, 400);
      });
    });
  });

  // Адреса потрібна лише для Нової пошти; самовивіз і «погодити» її ховають.
  var address = document.querySelector('[data-address]');
  if (address) {
    var radios = document.querySelectorAll('input[name=delivery]');
    var sync = function () {
      var picked = document.querySelector('input[name=delivery]:checked');
      address.hidden = picked && picked.value !== 'nova_poshta';
    };
    radios.forEach(function (radio) { radio.addEventListener('change', sync); });
    sync();
  }

  // «Скопіювати» біля IBAN і призначення платежу на сторінці подяки.
  document.querySelectorAll('[data-copy]').forEach(function (button) {
    button.addEventListener('click', function () {
      navigator.clipboard.writeText(button.dataset.copy).then(function () {
        button.textContent = 'Скопійовано';
        setTimeout(function () { button.textContent = 'Скопіювати'; }, 1500);
      });
    });
  });

  // Каталог: змінили сортування, наявність чи ціну — форма йде сама.
  document.querySelectorAll('[data-filters]').forEach(function (form) {
    var button = form.querySelector('[data-filters-submit]');
    if (button) button.hidden = true;
    var timer;
    form.addEventListener('change', function () { form.submit(); });
    form.querySelectorAll('input[type=number]').forEach(function (input) {
      input.addEventListener('input', function () {
        clearTimeout(timer);
        timer = setTimeout(function () { form.submit(); }, 900);
      });
    });
  });

  // Нова пошта: місто з підказками, потім відділення цього міста. Ref
  // обраного — у приховані поля; дописали руками — Ref стирається, бо він
  // уже не про те, що в полі.
  document.querySelectorAll('[data-np]').forEach(function (box) {
    var city = box.querySelector('[name=np_city]');
    var cityRef = box.querySelector('[name=np_city_ref]');
    var place = box.querySelector('[name=np_warehouse]');
    var placeRef = box.querySelector('[name=np_warehouse_ref]');
    var hint = box.querySelector('[data-np-hint]');
    var offline = false;

    function load(url, params) {
      var query = Object.keys(params).map(function (k) {
        return k + '=' + encodeURIComponent(params[k]);
      }).join('&');
      return fetch(url + '?' + query, { headers: { Accept: 'application/json' } })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (!data.ok) { offline = true; hint.hidden = false; }
          return data.items || [];
        })
        .catch(function () { return []; });
    }

    function suggest(input, list, fetchItems, label, pick) {
      var items = [], active = -1, seq = 0, timer;
      list.id = input.id + '-list';
      input.setAttribute('role', 'combobox');
      input.setAttribute('aria-autocomplete', 'list');
      input.setAttribute('aria-controls', list.id);
      input.setAttribute('aria-expanded', 'false');

      function close() {
        list.hidden = true;
        active = -1;
        input.setAttribute('aria-expanded', 'false');
        input.removeAttribute('aria-activedescendant');
      }
      function highlight(i) {
        var options = list.children;
        if (!options.length) return;
        active = (i + options.length) % options.length;
        Array.prototype.forEach.call(options, function (o, j) {
          o.setAttribute('aria-selected', j === active ? 'true' : 'false');
        });
        input.setAttribute('aria-activedescendant', options[active].id);
        options[active].scrollIntoView({ block: 'nearest' });
      }
      function choose(i) {
        pick(items[i]);
        close();
      }
      function show(found) {
        items = found;
        list.innerHTML = '';
        found.forEach(function (item, i) {
          var li = document.createElement('li');
          var text = label(item);
          li.id = list.id + '-' + i;
          li.setAttribute('role', 'option');
          li.textContent = text[0];
          if (text[1]) {
            var sub = document.createElement('span');
            sub.textContent = text[1];
            li.appendChild(sub);
          }
          // mousedown, а не click: інакше blur поля закриє список раніше.
          li.addEventListener('mousedown', function (e) { e.preventDefault(); choose(i); });
          list.appendChild(li);
        });
        list.hidden = !found.length;
        input.setAttribute('aria-expanded', found.length ? 'true' : 'false');
        active = -1;
      }
      function refresh() {
        if (offline) return;
        var mine = ++seq;
        fetchItems(input.value).then(function (found) {
          if (mine === seq && document.activeElement === input) show(found);
        });
      }
      input.addEventListener('input', function () {
        clearTimeout(timer);
        timer = setTimeout(refresh, 250);
      });
      input.addEventListener('focus', refresh);
      input.addEventListener('blur', function () { setTimeout(close, 120); });
      input.addEventListener('keydown', function (e) {
        if (list.hidden) return;
        if (e.key === 'ArrowDown') { e.preventDefault(); highlight(active + 1); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); highlight(active - 1); }
        else if (e.key === 'Enter' && active >= 0) { e.preventDefault(); choose(active); }
        else if (e.key === 'Escape') { close(); }
      });
    }

    city.addEventListener('input', function () {
      cityRef.value = '';
      placeRef.value = '';
    });
    place.addEventListener('input', function () { placeRef.value = ''; });

    suggest(city, box.querySelector('[data-np-list=city]'), function (q) {
      return q.trim().length < 2 ? Promise.resolve([]) : load(box.dataset.citiesUrl, { q: q });
    }, function (c) {
      return [c.name, c.area ? c.area + ' обл.' : ''];
    }, function (c) {
      var changed = cityRef.value !== c.ref;
      city.value = c.name;
      cityRef.value = c.ref;
      if (changed) { place.value = ''; placeRef.value = ''; }
      place.focus();
    });

    // Без обраного міста відділень не підказуємо: шукати нема де.
    suggest(place, box.querySelector('[data-np-list=warehouse]'), function (q) {
      return cityRef.value ? load(box.dataset.warehousesUrl, { city: cityRef.value, q: q }) : Promise.resolve([]);
    }, function (w) {
      return [w.name, ''];
    }, function (w) {
      place.value = w.name;
      placeRef.value = w.ref;
    });
  });
})();
