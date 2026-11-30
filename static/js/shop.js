// Магазин мерча: галерея товару, кошик без кнопки «Оновити», поле адреси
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

  // Адреса потрібна лише для Нової пошти; самовивіз її ховає.
  var address = document.querySelector('[data-address]');
  if (address) {
    var radios = document.querySelectorAll('input[name=delivery]');
    var sync = function () {
      var picked = document.querySelector('input[name=delivery]:checked');
      address.hidden = picked && picked.value === 'pickup';
    };
    radios.forEach(function (radio) { radio.addEventListener('change', sync); });
    sync();
  }
})();
