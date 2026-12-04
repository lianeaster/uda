"""Текст новини з редактора: що з нього лишається і як він стає карткою.

Редактор на платформі (`static/js/editor.js`) віддає HTML, а в HTML буває
що завгодно: вставлене з Word, з чужого сайту, з Google Docs. На сайт іде
лише те, що вміє сам редактор: абзаци, два рівні заголовків, жирний, курсив,
підкреслений і закреслений, посилання, списки, цитата, лінія, фото з нашого
сховища та відео з YouTube. Решта тегів зникає, їхній текст лишається;
кольори, шрифти й класи з атрибутів — теж (вигляд дає сайт, а не вставка).

Чистимо на сервері, а не лише в браузері: доступ до редактора — не привід
довіряти тому, що з нього прийшло.
"""

import html
import re
from html.parser import HTMLParser

ALLOWED = {'p', 'br', 'h2', 'h3', 'strong', 'em', 'u', 's', 'a', 'ul', 'ol', 'li',
           'blockquote', 'hr', 'img', 'figure', 'figcaption', 'iframe'}
# Те саме іншими словами: браузери й Word пишуть <b> замість <strong>, <div>
# замість абзацу. Заголовок новини — h1 сторінки, тож у тексті найвищий — h2.
RENAME = {'b': 'strong', 'i': 'em', 'strike': 's', 'del': 's', 'div': 'p', 'section': 'p',
          'article': 'p', 'h1': 'h2', 'h4': 'h3', 'h5': 'h3', 'h6': 'h3'}
# Ці теги зникають разом із вмістом: їхній «текст» читачеві не призначений.
DROP_CONTENT = {'script', 'style', 'template', 'head', 'title', 'noscript', 'object',
                'embed', 'svg', 'math', 'textarea', 'select', 'button', 'iframe'}
VOID = {'br', 'hr', 'img'}
# Абзац і заголовок не містять блоків: новий блок їх закриває, як у браузері.
TEXT_BLOCKS = {'p', 'h2', 'h3'}
BLOCKS = TEXT_BLOCKS | {'ul', 'ol', 'blockquote', 'hr', 'figure'}
ALIGNS = {'left', 'center', 'right', 'justify'}

SAFE_HREF = re.compile(r'^(https?://|mailto:|tel:|/|#)', re.I)
# Фото — лише свої (завантажені в редакторі) або з https.
SAFE_SRC = re.compile(r'^(/media/|https://)', re.I)
YOUTUBE_ID = re.compile(
    r'(?:youtube(?:-nocookie)?\.com/(?:embed/|shorts/|live/|watch\?(?:.*&)?v=)|youtu\.be/)([\w-]{6,20})')


def youtube_embed(url):
    """Адреса вбудованого плеєра для будь-якого посилання на YouTube, або ''."""
    match = YOUTUBE_ID.search(url or '')
    return f'https://www.youtube-nocookie.com/embed/{match.group(1)}' if match else ''


class _Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.stack = []
        self.skipping = None

    # --- відкриття й закриття ------------------------------------------

    def _close_to(self, tag):
        while self.stack:
            top = self.stack.pop()
            self.out.append(f'</{top}>')
            if top == tag:
                return

    def _open(self, tag, attrs):
        if tag in BLOCKS or tag == 'li':
            for name in reversed(self.stack):
                if name in TEXT_BLOCKS:
                    self._close_to(name)
                    break
        if tag == 'li' and 'li' in self.stack and not {'ul', 'ol'} & set(
                self.stack[self.stack.index('li'):]):
            self._close_to('li')
        rendered = ''.join(f' {name}="{html.escape(value, quote=True)}"' for name, value in attrs)
        self.out.append(f'<{tag}{rendered}>')
        if tag not in VOID:
            self.stack.append(tag)

    def handle_starttag(self, tag, attrs):
        if self.skipping:
            return
        tag = RENAME.get(tag, tag)
        attrs = {name: (value or '').strip() for name, value in attrs}
        if tag == 'iframe':
            # Плеєр — лише YouTube, і адресу ставимо свою, а не вставлену.
            src = youtube_embed(attrs.get('src', ''))
            if src:
                self.out.append(
                    f'<iframe src="{src}" title="Відео" loading="lazy" allowfullscreen '
                    'referrerpolicy="strict-origin-when-cross-origin" '
                    'allow="encrypted-media; picture-in-picture; web-share"></iframe>')
        if tag in DROP_CONTENT:
            self.skipping = tag
            return
        if tag in ALLOWED and self._acceptable(tag, attrs):
            self._open(tag, self._attrs(tag, attrs))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        tag = RENAME.get(tag, tag)
        if tag not in VOID and self.stack and self.stack[-1] == tag:
            self._close_to(tag)

    def handle_endtag(self, tag):
        if self.skipping:
            if tag == self.skipping:
                self.skipping = None
            return
        tag = RENAME.get(tag, tag)
        if tag in self.stack:
            self._close_to(tag)

    def handle_data(self, data):
        if not self.skipping:
            self.out.append(html.escape(data, quote=False))

    # --- атрибути --------------------------------------------------------

    @staticmethod
    def _acceptable(tag, attrs):
        if tag == 'a':
            return bool(SAFE_HREF.match(attrs.get('href', '')))
        if tag == 'img':
            return bool(SAFE_SRC.match(attrs.get('src', '')))
        return True

    @staticmethod
    def _attrs(tag, attrs):
        if tag == 'a':
            href = attrs['href']
            if href.lower().startswith(('http://', 'https://')):
                return [('href', href), ('target', '_blank'), ('rel', 'noopener noreferrer')]
            return [('href', href)]
        if tag == 'img':
            return [('src', attrs['src']), ('alt', attrs.get('alt', '')), ('loading', 'lazy')]
        if tag in TEXT_BLOCKS:
            match = re.search(r'text-align\s*:\s*(\w+)', attrs.get('style', ''))
            align = (match.group(1) if match else attrs.get('align', '')).lower()
            if align in ALIGNS - {'left'}:
                return [('style', f'text-align: {align}')]
        return []

    def result(self):
        self.close()
        while self.stack:
            self._close_to(self.stack[-1])
        text = ''.join(self.out)
        # Порожні обгортки, що лишаються від <div> навколо абзаців. Абзац
        # із самим <br> — це порожній рядок, який людина лишила навмисно.
        return re.sub(r'<(p|h2|h3|strong|em|u|s|blockquote|figure)>\s*</\1>', '', text).strip()


def clean_html(text):
    """HTML з редактора, у якому лишилося тільки дозволене."""
    if not text:
        return ''
    cleaner = _Cleaner()
    cleaner.feed(text)
    return cleaner.result()


def plain_text(text):
    """Голий текст з очищеного HTML — для опису на картці й прев’ю посилання."""
    text = re.sub(r'<(br|/p|/h2|/h3|/li|/blockquote|/figcaption)\b[^>]*>', ' ', text or '')
    text = html.unescape(re.sub(r'<[^>]+>', '', text))
    return re.sub(r'\s+', ' ', text).strip()


def excerpt(text, limit=200):
    """Початок тексту не довший за `limit`, обрізаний по слову."""
    text = plain_text(text)
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(' ', 1)[0].rstrip(',.;:—–- ') + '…'


def first_image(text):
    """Адреса першого фото в тексті, або ''."""
    match = re.search(r'<img [^>]*src="([^"]+)"', text or '')
    return html.unescape(match.group(1)) if match else ''


# Транслітерація для адреси новини — за офіційною (КМУ, 2010), спрощеною
# до латиниці без апострофів. «Є», «Ї», «Й», «Ю», «Я» на початку слова
# мали б іншу форму, але для адреси це не важливо.
TRANSLIT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'h', 'ґ': 'g', 'д': 'd', 'е': 'e', 'є': 'ie',
    'ж': 'zh', 'з': 'z', 'и': 'y', 'і': 'i', 'ї': 'i', 'й': 'i', 'к': 'k', 'л': 'l',
    'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'shch', 'ь': '', 'ю': 'iu',
    'я': 'ia', 'ё': 'io', 'ы': 'y', 'э': 'e', 'ъ': '', "'": '', '’': '', 'ʼ': '',
}


def slug_from(title, limit=80):
    """Адреса латиницею з заголовка: «Новий набір 2027» → «novyi-nabir-2027»."""
    text = ''.join(TRANSLIT.get(char, char) for char in title.lower())
    slug = re.sub(r'[^a-z0-9]+', '-', text).strip('-')
    return slug[:limit].rstrip('-') or 'novyna'
