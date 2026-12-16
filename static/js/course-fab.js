/* Круглий віджет конструктора курсів (templates/includes/course_fab.html).
   Ховається, щоб не заважати читати:
   - коли на екрані вже є конструктор, його блок чи підвал;
   - на вузькому екрані — поки сторінку гортають униз (вертається при
     гортанні вгору). На широкому він стоїть на полі й не ховається.
   Підказку-підпис показує раз за сесію, на кілька секунд. */
(function () {
  const fab = document.querySelector('[data-course-fab]');
  if (!fab) return;

  // Ширше за це поле праворуч від тексту (контейнер 1200px) вміщає кружок.
  const wide = matchMedia('(min-width: 1360px)');
  const blockers = new Set();
  let scrolledAway = false;
  let lastY = window.scrollY;
  let ticking = false;

  function update() {
    fab.classList.toggle('is-hidden', blockers.size > 0 || scrolledAway);
  }

  if ('IntersectionObserver' in window) {
    const seen = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) blockers.add(entry.target);
        else blockers.delete(entry.target);
      });
      update();
    }, { rootMargin: '0px 0px -80px 0px' });
    document.querySelectorAll('#konstruktor, .cc-app, .builder, .uf-footer')
      .forEach((el) => seen.observe(el));
  }

  function onScroll() {
    ticking = false;
    const y = window.scrollY;
    const dy = y - lastY;
    if (Math.abs(dy) < 8) return;
    lastY = y;
    const next = !wide.matches && dy > 0 && y > 160;
    if (next !== scrolledAway) {
      scrolledAway = next;
      update();
    }
  }

  window.addEventListener('scroll', () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(onScroll);
    }
  }, { passive: true });

  wide.addEventListener('change', () => {
    scrolledAway = false;
    update();
  });

  update();

  // Підказка: що це за кружок — один раз за сесію, коли він уперше на виду.
  try {
    if (!sessionStorage.getItem('courseFabHint')) {
      setTimeout(() => {
        if (fab.classList.contains('is-hidden')) return;
        sessionStorage.setItem('courseFabHint', '1');
        fab.classList.add('is-hinting');
        setTimeout(() => fab.classList.remove('is-hinting'), 3500);
      }, 1500);
    }
  } catch (e) { /* приватний режим без sessionStorage — без підказки */ }
})();
