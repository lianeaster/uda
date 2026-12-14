/* Плеєр навчального відео з водяним знаком (materials/material_watch.html).
 *
 * Кнопки свої, бо штатне «на весь екран» розгортає сам <video>, і знак, що
 * лежить поверх нього, зникає. Тут на весь екран іде вся рамка — відео разом
 * зі знаком. Де Fullscreen API для рамки немає (iPhone), рамка просто
 * розтягується на весь вікно.
 *
 * Знак раз на хвилину переїжджає в інше місце: обрізати його з кадру
 * чи затулити наклейкою на весь запис не вийде.
 */
(function () {
    var player = document.querySelector('[data-player]');
    if (!player) return;

    var video = player.querySelector('video');
    var mark = player.querySelector('[data-mark]');
    var seek = player.querySelector('[data-seek]');
    var time = player.querySelector('[data-time]');
    var speed = player.querySelector('[data-speed]');
    var mute = player.querySelector('[data-mute]');
    var full = player.querySelector('[data-full]');
    var toggles = player.querySelectorAll('[data-toggle]');
    var SPEEDS = [1, 1.25, 1.5, 2];
    var seeking = false;
    var idleTimer;

    function clock(seconds) {
        if (!isFinite(seconds)) return '0:00';
        seconds = Math.floor(seconds);
        var h = Math.floor(seconds / 3600);
        var m = Math.floor(seconds % 3600 / 60);
        var s = String(seconds % 60).padStart(2, '0');
        return h ? h + ':' + String(m).padStart(2, '0') + ':' + s : m + ':' + s;
    }

    function render() {
        player.classList.toggle('is-playing', !video.paused);
        player.classList.toggle('is-muted', video.muted);
        toggles.forEach(function (b) { b.setAttribute('aria-label', video.paused ? 'Відтворити' : 'Пауза'); });
        mute.setAttribute('aria-label', video.muted ? 'Увімкнути звук' : 'Вимкнути звук');
        time.textContent = clock(video.currentTime) + ' / ' + clock(video.duration);
        if (!seeking && video.duration) seek.value = Math.round(video.currentTime / video.duration * 1000);
    }

    function toggle() {
        if (video.paused) video.play(); else video.pause();
    }

    function jump(delta) {
        video.currentTime = Math.max(0, Math.min(video.duration || 0, video.currentTime + delta));
    }

    // --- знак переїжджає -------------------------------------------------
    function moveMark() {
        mark.style.left = (4 + Math.random() * 56) + '%';
        mark.style.top = (6 + Math.random() * 74) + '%';
    }
    moveMark();
    setInterval(moveMark, 60 * 1000);

    // --- кнопки ------------------------------------------------------------
    toggles.forEach(function (b) { b.addEventListener('click', toggle); });
    video.addEventListener('click', toggle);
    ['play', 'pause', 'timeupdate', 'durationchange', 'loadedmetadata', 'volumechange']
        .forEach(function (name) { video.addEventListener(name, render); });

    seek.addEventListener('input', function () {
        seeking = true;
        if (video.duration) time.textContent = clock(seek.value / 1000 * video.duration) + ' / ' + clock(video.duration);
    });
    seek.addEventListener('change', function () {
        if (video.duration) video.currentTime = seek.value / 1000 * video.duration;
        seeking = false;
    });

    speed.addEventListener('click', function () {
        var next = SPEEDS[(SPEEDS.indexOf(video.playbackRate) + 1) % SPEEDS.length] || 1;
        video.playbackRate = next;
        speed.textContent = String(next).replace('.', ',') + '×';
    });

    mute.addEventListener('click', function () { video.muted = !video.muted; });

    // --- на весь екран — уся рамка, разом зі знаком ------------------------
    function fullscreenElement() {
        return document.fullscreenElement || document.webkitFullscreenElement;
    }
    full.addEventListener('click', function () {
        if (player.classList.contains('is-full')) {
            player.classList.remove('is-full');
            document.documentElement.classList.remove('player-locked');
        } else if (fullscreenElement()) {
            (document.exitFullscreen || document.webkitExitFullscreen).call(document);
        } else if (player.requestFullscreen || player.webkitRequestFullscreen) {
            (player.requestFullscreen || player.webkitRequestFullscreen).call(player);
        } else {
            player.classList.add('is-full');
            document.documentElement.classList.add('player-locked');
        }
    });
    // Якщо браузер таки розгорнув сам <video> (подвійний клік у Safari тощо) —
    // згортаємо: без рамки знака не видно.
    ['fullscreenchange', 'webkitfullscreenchange'].forEach(function (name) {
        document.addEventListener(name, function () {
            if (fullscreenElement() === video) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
        });
    });
    video.addEventListener('webkitbeginfullscreen', function () { video.webkitExitFullscreen(); });
    video.addEventListener('dblclick', function (e) { e.preventDefault(); full.click(); });

    // «Зберегти відео як…» живе в контекстному меню.
    player.addEventListener('contextmenu', function (e) { e.preventDefault(); });

    // --- клавіатура --------------------------------------------------------
    player.addEventListener('keydown', function (e) {
        if (e.target === seek) return;
        if (e.key === ' ' || e.key === 'k') { e.preventDefault(); toggle(); }
        else if (e.key === 'ArrowRight') { e.preventDefault(); jump(10); }
        else if (e.key === 'ArrowLeft') { e.preventDefault(); jump(-10); }
        else if (e.key === 'f') { full.click(); }
        else if (e.key === 'm') { video.muted = !video.muted; }
    });

    // --- панель ховається, поки відео йде й мишу не чіпають ----------------
    function wake() {
        player.classList.remove('is-idle');
        clearTimeout(idleTimer);
        idleTimer = setTimeout(function () {
            if (!video.paused) player.classList.add('is-idle');
        }, 2500);
    }
    ['mousemove', 'touchstart', 'keydown'].forEach(function (name) { player.addEventListener(name, wake); });
    video.addEventListener('pause', wake);

    render();
})();
