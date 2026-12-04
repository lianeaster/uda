/* Редактор новин Академії — «аркуш» як у Blogger
   (core/templates/core/manage/post_form.html).

   Текст набирають просто на аркуші (contenteditable), панель угорі —
   форматування браузера (execCommand). Перед відправкою HTML аркуша
   лягає в приховане поле `body`; сервер його ще раз чистить
   (core/richtext.py), тож тут чистимо лише вставлене — щоб уже на аркуші
   не було шрифтів і кольорів з Word чи чужого сайту.

   Фото (кнопкою, перетягуванням чи з буфера) одразу вантажаться на сервер,
   на аркуш іде їхня адреса. */
(function () {
    var form = document.querySelector('[data-editor-form]');
    if (!form) return;

    var paper = form.querySelector('[data-editor]');
    var field = form.querySelector('textarea[name="body"]');
    var toolbar = form.querySelector('[data-editor-toolbar]');
    var blockSelect = toolbar.querySelector('[data-block]');
    var quoteButton = toolbar.querySelector('[data-action="quote"]');
    var imageInput = toolbar.querySelector('[data-image-input]');
    var statusLine = form.querySelector('[data-editor-status]');
    var csrf = form.querySelector('[name="csrfmiddlewaretoken"]').value;
    var uploadUrl = form.dataset.uploadUrl;

    var SAFE_HREF = /^(https?:\/\/|mailto:|tel:|\/|#)/i;
    var SAFE_SRC = /^(\/media\/|https:\/\/)/i;
    var YOUTUBE = /(?:youtube(?:-nocookie)?\.com\/(?:embed\/|shorts\/|live\/|watch\?(?:.*&)?v=)|youtu\.be\/)([\w-]{6,20})/;

    var savedRange = null;
    var dirty = false;
    var leaving = false;
    var uploading = 0;

    document.execCommand('defaultParagraphSeparator', false, 'p');
    document.execCommand('styleWithCSS', false, false);

    function escapeHtml(text) {
        return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function isEmpty() {
        return !paper.textContent.trim() && !paper.querySelector('img, iframe, hr');
    }

    // Порожній аркуш — порожній абзац: інакше перший рядок ляже голим текстом.
    function ensureParagraph() {
        var html = paper.innerHTML.trim();
        if (html && html !== '<br>') return;
        paper.innerHTML = '<p><br></p>';
        if (document.activeElement === paper) {
            var range = document.createRange();
            range.setStart(paper.firstChild, 0);
            range.collapse(true);
            var selection = getSelection();
            selection.removeAllRanges();
            selection.addRange(range);
        }
    }

    function refreshPlaceholder() {
        paper.classList.toggle('is-empty', isEmpty());
    }

    function changed() {
        dirty = true;
        refreshPlaceholder();
    }

    function status(text) {
        statusLine.textContent = text || '';
    }

    // --- виділення: кнопки панелі не мають його губити -------------------

    function selectionInPaper() {
        var selection = getSelection();
        return selection.rangeCount > 0 && paper.contains(selection.anchorNode);
    }

    function saveSelection() {
        if (selectionInPaper()) savedRange = getSelection().getRangeAt(0).cloneRange();
    }

    // Курсор ще на аркуші (кнопки панелі фокус не забирають) — лишаємо як є:
    // збережене виділення могло відстати, бо selectionchange приходить із
    // запізненням. Повертаємо його, лише коли фокус справді йшов геть.
    function restoreSelection() {
        var inPaper = selectionInPaper();
        paper.focus();
        if (inPaper || !savedRange) return;
        placeRange(savedRange);
    }

    function placeRange(range) {
        var selection = getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
        savedRange = range;
    }

    function closest(selector) {
        if (!selectionInPaper()) return null;
        var node = getSelection().anchorNode;
        var element = node.nodeType === 1 ? node : node.parentElement;
        var found = element && element.closest(selector);
        return found && paper.contains(found) ? found : null;
    }

    function exec(command, value) {
        restoreSelection();
        document.execCommand(command, false, value);
        saveSelection();
        changed();
        updateState();
    }

    // Кнопки панелі світяться, коли курсор у жирному, у списку тощо.
    function updateState() {
        if (!selectionInPaper()) return;
        toolbar.querySelectorAll('[data-cmd][aria-pressed]').forEach(function (button) {
            var on = false;
            try { on = document.queryCommandState(button.dataset.cmd); } catch (error) { /* старий браузер */ }
            button.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        var block = closest('h2, h3, p');
        blockSelect.value = block && block.tagName !== 'P' ? block.tagName.toLowerCase() : 'p';
        quoteButton.setAttribute('aria-pressed', closest('blockquote') ? 'true' : 'false');
    }

    document.addEventListener('selectionchange', function () {
        saveSelection();
        updateState();
    });

    // --- дії панелі ---------------------------------------------------------

    function unwrapQuote(quote) {
        var hasBlocks = quote.querySelector('p, h2, h3, ul, ol');
        var target = hasBlocks ? null : document.createElement('p');
        while (quote.firstChild) {
            if (target) target.appendChild(quote.firstChild);
            else quote.parentNode.insertBefore(quote.firstChild, quote);
        }
        if (target) quote.parentNode.insertBefore(target, quote);
        quote.remove();
        changed();
        updateState();
    }

    var actions = {
        link: function () {
            restoreSelection();
            var anchor = closest('a');
            var hasText = !getSelection().isCollapsed;
            var url = prompt('Адреса посилання (порожньо — прибрати посилання):',
                anchor ? anchor.getAttribute('href') : 'https://');
            if (url === null) return;
            url = url.trim();
            if (!url || url === 'https://') {
                if (anchor) {
                    var range = document.createRange();
                    range.selectNodeContents(anchor);
                    placeRange(range);
                }
                exec('unlink');
                return;
            }
            if (!SAFE_HREF.test(url)) {
                url = (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(url) ? 'mailto:' : 'https://') + url;
            }
            if (anchor) {
                anchor.setAttribute('href', url);
                changed();
            } else if (hasText) {
                exec('createLink', url);
            } else {
                exec('insertHTML', '<a href="' + escapeHtml(url) + '">' + escapeHtml(url) + '</a>');
            }
        },
        image: function () {
            imageInput.click();
        },
        video: function () {
            var url = prompt('Посилання на відео з YouTube:');
            if (!url) return;
            var match = YOUTUBE.exec(url);
            if (!match) {
                alert('Це не схоже на посилання на відео YouTube.');
                return;
            }
            exec('insertHTML', '<figure><iframe src="https://www.youtube-nocookie.com/embed/'
                + match[1] + '" title="Відео" allowfullscreen></iframe></figure><p><br></p>');
        },
        quote: function () {
            var quote = closest('blockquote');
            if (quote) unwrapQuote(quote);
            else exec('formatBlock', '<blockquote>');
        },
        clear: function () {
            exec('removeFormat');
            exec('formatBlock', '<p>');
        },
    };

    // mousedown не забирає фокус з аркуша — виділення лишається на місці.
    toolbar.addEventListener('mousedown', function (event) {
        if (event.target.closest('button')) event.preventDefault();
    });
    toolbar.addEventListener('click', function (event) {
        var button = event.target.closest('button');
        if (!button) return;
        if (button.dataset.cmd) exec(button.dataset.cmd);
        else if (actions[button.dataset.action]) actions[button.dataset.action]();
    });
    blockSelect.addEventListener('change', function () {
        exec('formatBlock', '<' + blockSelect.value + '>');
    });

    // --- фото -----------------------------------------------------------------

    function upload(file) {
        var data = new FormData();
        data.append('image', file);
        return fetch(uploadUrl, {
            method: 'POST', body: data, credentials: 'same-origin',
            headers: { 'X-CSRFToken': csrf },
        }).then(function (response) {
            return response.json().catch(function () { return {}; }).then(function (json) {
                if (!response.ok || !json.url) {
                    throw new Error(json.error || 'Фото не завантажилось. Спробуйте ще раз.');
                }
                return json.url;
            });
        });
    }

    function uploadFiles(files) {
        files = Array.prototype.filter.call(files, function (file) { return /^image\//.test(file.type); });
        if (!files.length) return;
        uploading += 1;
        status(files.length > 1 ? 'Завантажую фото (' + files.length + ')…' : 'Завантажую фото…');
        files.reduce(function (chain, file) {
            return chain.then(function () { return upload(file); }).then(function (url) {
                exec('insertHTML', '<img src="' + escapeHtml(url) + '" alt="">');
            });
        }, Promise.resolve()).catch(function (error) {
            alert(error.message);
        }).finally(function () {
            uploading -= 1;
            status('');
        });
    }

    imageInput.addEventListener('change', function () {
        uploadFiles(imageInput.files);
        imageInput.value = '';
    });

    function caretAt(x, y) {
        if (document.caretRangeFromPoint) return document.caretRangeFromPoint(x, y);
        var position = document.caretPositionFromPoint && document.caretPositionFromPoint(x, y);
        if (!position) return null;
        var range = document.createRange();
        range.setStart(position.offsetNode, position.offset);
        range.collapse(true);
        return range;
    }

    paper.addEventListener('dragover', function (event) {
        if (Array.prototype.indexOf.call(event.dataTransfer.types, 'Files') !== -1) event.preventDefault();
    });
    paper.addEventListener('drop', function (event) {
        var files = event.dataTransfer && event.dataTransfer.files;
        if (!files || !files.length) return;
        event.preventDefault();
        var range = caretAt(event.clientX, event.clientY);
        if (range && paper.contains(range.startContainer)) placeRange(range);
        uploadFiles(files);
    });

    // --- вставка: лишаємо те саме, що й сервер ------------------------------

    var KEEP = {
        P: 'p', DIV: 'p', H1: 'h2', H2: 'h2', H3: 'h3', H4: 'h3', H5: 'h3', H6: 'h3',
        B: 'strong', STRONG: 'strong', I: 'em', EM: 'em', U: 'u', S: 's', STRIKE: 's', DEL: 's',
        A: 'a', UL: 'ul', OL: 'ol', LI: 'li', BLOCKQUOTE: 'blockquote', BR: 'br', HR: 'hr', IMG: 'img',
    };
    var DROP = /^(SCRIPT|STYLE|META|LINK|TITLE|HEAD|NOSCRIPT|TEMPLATE|SVG|OBJECT|EMBED|IFRAME|BUTTON|SELECT|TEXTAREA|O:P)$/;

    function cleanInto(source, target) {
        Array.prototype.forEach.call(source.childNodes, function (child) {
            if (child.nodeType === 3) {
                target.appendChild(document.createTextNode(child.nodeValue));
                return;
            }
            if (child.nodeType !== 1) return;
            var tag = child.tagName.toUpperCase();
            if (DROP.test(tag)) return;
            var style = child.getAttribute('style') || '';
            var name = KEEP[tag];
            // Google Docs обгортає все в <b style="font-weight:normal">, а
            // жирне й курсив позначає стилем <span>.
            if (tag === 'B' && /font-weight:\s*(normal|400)/.test(style)) name = null;
            if (tag === 'SPAN' && /font-weight:\s*(bold|[6-9]00)/.test(style)) name = 'strong';
            else if (tag === 'SPAN' && /font-style:\s*italic/.test(style)) name = 'em';
            if (!name) {
                cleanInto(child, target);
                return;
            }
            var element = document.createElement(name);
            if (name === 'a') {
                var href = (child.getAttribute('href') || '').trim();
                if (!SAFE_HREF.test(href)) {
                    cleanInto(child, target);
                    return;
                }
                element.setAttribute('href', href);
            }
            if (name === 'img') {
                var src = (child.getAttribute('src') || '').trim();
                if (!SAFE_SRC.test(src)) return;
                element.setAttribute('src', src);
                element.setAttribute('alt', child.getAttribute('alt') || '');
            }
            cleanInto(child, element);
            target.appendChild(element);
        });
    }

    paper.addEventListener('paste', function (event) {
        var clipboard = event.clipboardData;
        if (!clipboard) return;
        var html = clipboard.getData('text/html');
        var files = clipboard.files || [];
        if (files.length && !html) {
            event.preventDefault();
            saveSelection();
            uploadFiles(files);
            return;
        }
        if (!html) return;
        event.preventDefault();
        var parsed = new DOMParser().parseFromString(html, 'text/html');
        var holder = document.createElement('div');
        cleanInto(parsed.body, holder);
        saveSelection();
        exec('insertHTML', holder.innerHTML);
    });

    // --- решта форми ----------------------------------------------------------

    paper.addEventListener('focus', ensureParagraph);
    paper.addEventListener('input', function () {
        ensureParagraph();
        changed();
    });
    form.addEventListener('input', function (event) {
        if (event.target !== paper) dirty = true;
    });

    var coverInput = form.querySelector('input[type="file"][name="cover"]');
    var coverPreview = form.querySelector('[data-cover-preview]');
    if (coverInput && coverPreview) {
        coverInput.addEventListener('change', function () {
            var file = coverInput.files[0];
            if (!file) return;
            coverPreview.src = URL.createObjectURL(file);
            coverPreview.hidden = false;
            dirty = true;
        });
    }

    form.addEventListener('submit', function (event) {
        if (uploading) {
            event.preventDefault();
            alert('Зачекайте — фото ще завантажується.');
            return;
        }
        field.value = isEmpty() ? '' : paper.innerHTML;
    });

    // Зберегли, опублікували чи видалили — сторінка піде, і це не втрата.
    // Попередній перегляд відкривається в новій вкладці й редактор не лишає.
    document.addEventListener('submit', function (event) {
        if (event.defaultPrevented) return;
        if (event.target.id === 'delete-form' || (event.submitter && event.submitter.hasAttribute('data-leave'))) {
            leaving = true;
        }
    });
    window.addEventListener('beforeunload', function (event) {
        if (!dirty || leaving) return;
        event.preventDefault();
        event.returnValue = '';
    });

    document.addEventListener('keydown', function (event) {
        if (!(event.ctrlKey || event.metaKey)) return;
        var key = event.key.toLowerCase();
        if (key === 's') {
            event.preventDefault();
            var save = form.querySelector('[data-save]');
            if (form.requestSubmit) form.requestSubmit(save);
            else save.click();
        } else if (key === 'k' && document.activeElement === paper) {
            event.preventDefault();
            actions.link();
        }
    });

    refreshPlaceholder();
})();
