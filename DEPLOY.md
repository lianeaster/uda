# Деплой на AWS Lightsail

Покрокова інструкція для чистого інстансу. Робиться один раз; оновлення
версії — в кінці, окремим коротким розділом.

Домен у прикладах — `uda.org.ua`, шлях до проєкту — `/srv/uda`,
користувач — `uda`. Замінити на свої.

---

## 0. Що ми розгортаємо

| | |
|---|---|
| Інстанс | Lightsail, Frankfurt (eu-central-1), Debian 12 (bookworm), план 2 GB / 2 vCPU / 60 GB |
| База | PostgreSQL 15 на тому ж інстансі, підтюнений під 2 GB |
| Застосунок | gunicorn під systemd (2 воркери), сокет у `/run/uda/` |
| Фронт | nginx: TLS, статика, медіа |
| Медіа | локальний диск (бакет — пізніше, код до цього готовий) |
| Навчальні файли | локальний диск, `/srv/uda/learning/`, віддає nginx після перевірки доступу в Django |
| Доступ | поки без домену, по http на IP; `DJANGO_SECURE_SSL="0"` |

---

## 1. Інстанс у консолі Lightsail

1. **Create instance** → регіон **Frankfurt (eu-central-1)**.
2. **Linux/Unix** → **OS Only** → **Debian 12** (або Ubuntu 24.04 LTS).
   Не брати готовий Django/Bitnami образ: там нестандартна структура каталогів.
   Системний Python у Debian 12 — 3.11, і всі зафіксовані пакети його
   підтримують (кожен вимагає ≥3.10).
3. План **$10/міс (2 GB RAM, 2 vCPU, 60 GB SSD)**.
   Запасу памʼяті тут майже немає, тому swap і тюнінг Postgres нижче —
   не побажання, а умова стабільної роботи. На $20 (4 GB / 80 GB) було б
   вільніше, і збільшувати план завжди дешевше до того, як зʼявились дані.
4. Імʼя: `uda-prod`. Create.
5. **Networking → Create static IP** → прикріпити до інстансу.
   Поки прикріплений — безкоштовний. Без нього IP злетить при перезапуску.
6. **Networking → IPv4 Firewall**: лишити SSH (22), HTTP (80), HTTPS (443).
   Більше нічого не відкривати — Postgres назовні не потрібен.
7. **Snapshots → Enable automatic snapshots**.
8. У реєстратора домену: A-запис `uda.org.ua` → статичний IP.
   Те саме для `www`. Дочекатися поширення: `dig +short uda.org.ua`.

---

## 2. Базова підготовка сервера

Зайти: консольний SSH у Lightsail або `ssh -i ключ.pem admin@<IP>`.
У Debian-образах Lightsail користувач за замовчуванням — `admin`, а не `ubuntu`.

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-venv python3-dev build-essential \
                    postgresql postgresql-contrib libpq-dev \
                    nginx git certbot python3-certbot-nginx
sudo timedatectl set-timezone Europe/Kyiv
```

**Swap.** Образи Lightsail ідуть без нього. Це різниця між «gunicorn на мить
вперся в памʼять» і «OOM killer убив процес»:

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

**Автоматичні оновлення безпеки:**

```bash
sudo apt install -y unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades
```

---

## 3. Користувач і каталоги

Застосунок не має ходити від `ubuntu` чи `root`:

```bash
sudo adduser --system --group --home /srv/uda uda
sudo usermod -a -G www-data uda
```

---

## 4. PostgreSQL

```bash
sudo -u postgres psql
```

У psql (пароль підставити свій, згенерований, не з прикладу):

```sql
CREATE USER uda WITH PASSWORD 'СЮДИ_ДОВГИЙ_ПАРОЛЬ';
CREATE DATABASE uda OWNER uda ENCODING 'UTF8';
-- Дрібні оптимізації Django: не питати часовий пояс у кожної сесії.
ALTER ROLE uda SET client_encoding TO 'utf8';
ALTER ROLE uda SET default_transaction_isolation TO 'read committed';
ALTER ROLE uda SET timezone TO 'UTC';
\q
```

Postgres слухає лише `localhost` за замовчуванням — так і лишаємо.

### Тюнінг під 2 GB

Типові налаштування розраховані на виділений сервер. Тут на машині ще
gunicorn і nginx, тож Postgres треба вкоротити:

```bash
sudo cp /srv/uda/deploy/postgresql-tuning.conf \
        /etc/postgresql/15/main/conf.d/10-uda.conf
sudo systemctl restart postgresql
```

Перевірити, що застосувалось:

```bash
sudo -u postgres psql -c "SHOW shared_buffers;" -c "SHOW max_connections;"
```

---

## 5. Код і віртуальне середовище

```bash
sudo -u uda git clone <URL_РЕПО> /srv/uda
cd /srv/uda
sudo -u uda python3 -m venv .venv
sudo -u uda .venv/bin/pip install --upgrade pip
sudo -u uda .venv/bin/pip install -r requirements.txt
```

---

## 6. Оточення

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"   # ключ
sudo cp /srv/uda/.env.example /etc/uda.env
sudo nano /etc/uda.env      # заповнити ключ, домени, пароль до бази
                            # значення — у подвійних лапках, як у зразку

# Читати має лише root і застосунок: усередині пароль до бази й секретний ключ.
sudo chown root:uda /etc/uda.env
sudo chmod 640 /etc/uda.env
```

Далі всі команди `manage.py` йдуть через обгортку `deploy/manage.sh` — вона
сама підхоплює `/etc/uda.env` і працює з каталогом проєкту. Перевірити конфіг:

```bash
sudo -u uda /srv/uda/deploy/manage.sh check --deploy
```

Має бути `System check identified no issues`. Якщо скаржиться на
`DJANGO_SECRET_KEY` — ключ не заповнено.

### Оплата замовлень карткою (WayForPay)

У `/etc/uda.env` — `WAYFORPAY_MERCHANT_ACCOUNT` і `WAYFORPAY_SECRET_KEY` з
кабінету WayForPay (Налаштування мерчанта). Це єдиний спосіб оплати в
магазині: поки ключів немає, сайт лише приймає замовлення. Адреси в кабінеті:

| Поле в кабінеті | Значення |
|---|---|
| Service URL | `https://ufic.com.ua/api/payment/callback` |
| approvedUrl | `https://ufic.com.ua/payment/success` |
| declinedUrl, скасування | `https://ufic.com.ua/payment/failed` |
| POST на returnUrl | вимкнено |

Service URL сайт ще й передає в кожному платежі сам. Оплачене карткою
замовлення стає «Оплаченим» без менеджера; подробиці — `shop/wayforpay.py`.
Перевірка ззовні: `curl -s -o /dev/null -w '%{http_code}' -X POST
https://ufic.com.ua/api/payment/callback` дає `400` (запит без підпису
відхилено, отже адреса жива).

---

## 7. База: міграції і дані

```bash
sudo -u uda /srv/uda/deploy/manage.sh migrate
```

### Перенести наявні дані з локальної SQLite

Якщо в локальній базі є потрібний контент (картки «Про мене», викладачі,
групи), то **на своїй машині**:

```bash
.venv/bin/python manage.py dumpdata \
    --natural-foreign --natural-primary \
    --exclude contenttypes --exclude auth.Permission \
    --exclude admin.logentry --exclude sessions \
    --indent 2 > dump.json
```

Виключення обовʼязкові: `contenttypes` і `auth.Permission` Django створює сам
під час `migrate`, і без `--exclude` вони конфліктують при завантаженні.

Залити на сервер і прийняти:

```bash
scp dump.json admin@<IP>:/tmp/dump.json
sudo mv /tmp/dump.json /srv/uda/dump.json && sudo chown uda:uda /srv/uda/dump.json
sudo -u uda /srv/uda/deploy/manage.sh loaddata dump.json
sudo rm /srv/uda/dump.json
```

### Медіа копіюється окремо

Каталог `media/` у `.gitignore`, тож з клоном репозиторію фото **не приїдуть**.
Зараз це 19 файлів, десь мегабайт. З локальної машини:

```bash
rsync -avz --rsync-path="sudo rsync" media/ admin@<IP>:/srv/uda/media/
ssh admin@<IP> "sudo chown -R uda:www-data /srv/uda/media"
```

### Суперкористувач

```bash
sudo -u uda /srv/uda/deploy/manage.sh createsuperuser
```

Якщо дані заливалися через `loaddata`, адміністратор уже може бути серед них —
тоді цей крок пропустити.

---

## 8. Статика

```bash
sudo -u uda /srv/uda/deploy/manage.sh collectstatic --noinput
```

---

## 9. gunicorn під systemd

```bash
sudo cp /srv/uda/deploy/uda.service /etc/systemd/system/uda.service
sudo systemctl daemon-reload
sudo systemctl enable --now uda
systemctl status uda
```

Має бути `active (running)`. Якщо ні — `journalctl -u uda -n 50`.

---

## 10. nginx

Спершу зʼясувати, якої розкладки тут nginx — вона залежить від того, з якого
репозиторію він прийшов:

```bash
grep -E "^\s*include" /etc/nginx/nginx.conf
```

**Якщо в include є `conf.d/*.conf`, а `sites-enabled` немає** (так у пакетах
з nginx.org):

```bash
sudo cp /srv/uda/deploy/nginx.conf /etc/nginx/conf.d/uda.conf
sudo mv /etc/nginx/conf.d/default.conf /etc/nginx/conf.d/default.conf.disabled
```

**Якщо є `sites-enabled`** (пакети Debian/Ubuntu):

```bash
sudo cp /srv/uda/deploy/nginx.conf /etc/nginx/sites-available/uda
sudo ln -s /etc/nginx/sites-available/uda /etc/nginx/sites-enabled/uda
sudo rm -f /etc/nginx/sites-enabled/default
```

Далі в обох випадках:

```bash
sudo nginx -t && sudo systemctl reload nginx
sudo -u uda mkdir -p /srv/uda/media
sudo chown -R uda:www-data /srv/uda/staticfiles /srv/uda/media
```

Покласти конфіг у каталог, якого немає в `include`, — найтихіша з можливих
помилок: `nginx -t` пройде, `reload` пройде, а сайт і далі показуватиме
дефолтну сторінку, бо server-блок просто не завантажився.

Перевірити, що підхопилось саме наше:

```bash
curl -s http://127.0.0.1/ | grep -o '<title>[^<]*'
```

## 11. HTTPS

### Поки домену немає

Сертифікат Let's Encrypt видається лише на доменне імʼя, на IP — ні. Тому
в `/etc/uda.env` тримаємо `DJANGO_SECURE_SSL="0"`: редирект на https і
secure-куки вимкнені, решта захисту (`DEBUG=0`, nosniff, `X-Frame-Options`,
перевірка хостів) працює.

Сайт відкривається по `http://<IP>`. Логін працює. `check --deploy` при цьому
показує чотири попередження — W004, W008, W012, W016 — і це очікувано: усі
чотири саме про TLS.

Поки сайт живе так, паролі ходять відкритим текстом. Для налаштування й
наповнення це прийнятно, для реальних 500 користувачів — ні. Домен варто
завести до того, як у системі зʼявляться справжні люди.

### Коли домен зʼявиться

1. A-запис домену → статичний IP, дочекатися: `dig +short <домен>`
2. Вписати домен у nginx замість `server_name _;`
3. Отримати сертифікат:

```bash
sudo certbot --nginx -d <домен> -d www.<домен>
```

4. У `/etc/uda.env` замінити IP на домен і увімкнути TLS:

```
DJANGO_ALLOWED_HOSTS="<домен>,www.<домен>"
DJANGO_SECURE_SSL="1"
```

5. Перезапустити й перевірити:

```bash
sudo systemctl reload nginx
sudo systemctl restart uda
sudo -u uda /srv/uda/deploy/manage.sh check --deploy   # має бути чисто
sudo certbot renew --dry-run
```

**Порядок важливий.** Якщо увімкнути `DJANGO_SECURE_SSL="1"` до того, як
сертифікат виданий, сайт піде в нескінченний редирект на https, якого ще немає.

## 12. Бекапи

```bash
sudo cp /srv/uda/deploy/backup.sh /usr/local/bin/uda-backup
sudo chmod +x /usr/local/bin/uda-backup
sudo /usr/local/bin/uda-backup        # прогнати руками, переконатися що працює
```

Планування — таймером systemd. Через `cron` теж можна, але на мінімальних
образах цього пакета може не бути, а systemd є завжди:

```bash
sudo cp /srv/uda/deploy/uda-backup.service /etc/systemd/system/
sudo cp /srv/uda/deploy/uda-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now uda-backup.timer
systemctl list-timers uda-backup.timer --no-pager
```

Остання команда має показати дату наступного запуску.

Раз на квартал — тестове відновлення. Бекап, який жодного разу не
відновлювали, бекапом вважати не можна.

## 13. Навчальні файли

Розділ платформи «Навчальні матеріали» тримає файли в окремій папці — не в
`media/`: медіа nginx віддає кожному, хто знає адресу, а ці файли бачить лише
той, кому дозволено.

```
/srv/uda/learning/
    files/        усе, крім відео
    video/        відео-файли — окремо, бо в щоденний бекап не йдуть
    programs/     }
    literature/   } файли, додані до появи папок
```

Папки, які люди бачать на сторінці «Матеріали», — лише записи в базі, на
диску їх немає: перейменувати й переносити можна будь-що. `files/` платформа
створить сама.

Назви файлів на диску випадкові (`3f9c….pdf`) — справжню назву тримає база,
з нею файл і завантажується. Тож розкладати файли руками прямо в папку
марно: платформа їх не побачить. Додає менеджер — через сторінку «Матеріали».

Хто що бачить, обирає менеджер для кожного файла: **для всіх** (студенти,
викладачі, менеджери), **для викладачів і менеджерів**, **лише для
менеджерів**. Супер-адмін бачить усе, як менеджер.

Як віддається файл: Django перевіряє доступ і відповідає заголовком
`X-Accel-Redirect: /_learning/…`, а сам файл шле nginx з `internal`-локації
(ззовні цієї адреси немає). Так відео перемотується, а воркери gunicorn не
зайняті, поки хтось тягне гігабайт.

### Увімкнути один раз

```bash
cd /srv/uda && sudo -u uda git pull
sudo -u uda mkdir -p /srv/uda/learning/{programs,literature,video}
sudo chown -R uda:www-data /srv/uda/learning
sudo chmod 750 /srv/uda/learning
```

nginx мусить читати папку (група `www-data`), але віддає її лише через
`internal`-локацію.

**nginx.** Живий конфіг certbot уже доповнив своїми рядками, тож **не
копіювати** `deploy/nginx.conf` поверх. Дві нові локації (`/_learning/` і
`= /materials/add/`, текст — у `deploy/nginx.conf`) лежать окремим файлом
`/etc/nginx/uda-learning.conf`, а в `/etc/nginx/conf.d/uda.conf` перед
`location / {` стоїть один рядок:

```nginx
    include /etc/nginx/uda-learning.conf;
```

Файл — не в `conf.d/`: звідти nginx підхоплює все на рівні `http`, а
`location` там не можна. Після правок:

```bash
sudo nginx -t && sudo systemctl reload nginx
sudo nginx -T 2>/dev/null | grep -nE "uda-learning|_learning|materials/add|client_max_body_size"
```

Остання команда — перевірка того, що nginx **справді** читає, а не що
лежить у файлі: мають бути `include`, обидві локації, `25m` і `4g`.
Ззовні: `curl -s -o /dev/null -w "%{http_code}" -X POST -H "Content-Length: 62914560" https://<домен>/materials/add/`
має не відповісти 413 (а повиснути в очікуванні файла).

**gunicorn.** Таймаут піднято до 300 с — інакше відео на кілька гігабайтів
обривається на півдорозі:

```bash
sudo cp /srv/uda/deploy/uda.service /etc/systemd/system/uda.service
sudo systemctl daemon-reload
```

**Бекап.** Скрипт архівує ще й навчальні файли (без `video/`):

```bash
sudo cp /srv/uda/deploy/backup.sh /usr/local/bin/uda-backup
```

Далі — звичайне оновлення версії (нижче): `migrate`, `collectstatic`, і
`restart` замість `reload`, бо змінився юніт.

Перевірити: зайти менеджером → «Матеріали» → додати PDF → «Відкрити» має
показати його в браузері. Відкрити ту саму адресу з вікна інкогніто — має
кинути на вхід. А `curl -I https://<домен>/_learning/programs/` — 404.

### Місце на диску

Диск інстансу — 60 GB на все: систему, базу, медіа й бекапи. Година відео
в 1080p — 1–3 GB. Програми й література вміщаються без думок, а відео —
ні: десяток-два лекцій заберуть половину диска. До великих заливок:

- дивитися `df -h /` — тримати вільними щонайменше 10 GB;
- стискати відео перед заливкою (720p, H.264 — у 3–4 рази менше);
- оригінали відео тримати поза сервером: у щоденний бекап вони не входять.

Коли відео стане багато — переносити його в бакет (див. «Що далі»).

## Оновлення версії

Одна команда — код, залежності, копія бази (якщо є міграції), статика,
міграції, перезапуск і перевірка сторінок:

```bash
sudo bash /srv/uda/deploy/update.sh
```

Скрипт зупиняється на першій помилці, повторний запуск безпечний. Копії бази
перед міграціями — `/var/backups/uda/db-before-update-*.dump`. Те саме руками:

```bash
cd /srv/uda
sudo -u uda git pull
sudo -u uda .venv/bin/pip install -r requirements.txt
sudo -u uda /srv/uda/deploy/manage.sh migrate
sudo -u uda /srv/uda/deploy/manage.sh collectstatic --noinput
sudo systemctl reload uda
```

`reload` замість `restart` — gunicorn піднімає нових воркерів і гасить старих,
поточні запити не обриваються.

**Змінили `/etc/uda.env` — лише `restart`.** `reload` змінні оточення не
перечитує: нові воркери отримують старі. Так було з ключами WayForPay — код
уже на сервері, а кнопки «Оплатити карткою» немає.

```bash
sudo systemctl restart uda
```

**Статика оновлюється в людей одразу.** nginx кешує `/static/` на 30 днів, тож
на проді `collectstatic` дописує до назви кожного файла хеш його вмісту
(`style.css` → `style.426d8b978518.css`, див. `config/storage.py`), а сторінки
посилаються саме на такі назви. Змінився файл — змінилась адреса, і старий кеш
не заважає. Тому порядок важливий: спершу `collectstatic`, потім `reload` —
адреси воркери беруть зі свіжого `staticfiles/staticfiles.json`.

---

## Якщо щось не працює

| Симптом | Куди дивитися |
|---|---|
| 502 Bad Gateway | `journalctl -u uda -n 50` — застосунок не піднявся або nginx не дістає сокет |
| 400 Bad Request | домен не вписаний у `DJANGO_ALLOWED_HOSTS` |
| Сайт без стилів | не робили `collectstatic`, або права на `staticfiles/` |
| Після деплою стара верстка | `reload` зробили до `collectstatic` — повторити обидва по черзі |
| Дефолтна сторінка nginx | конфіг лежить у каталозі, якого немає в `include` — див. крок 10 |
| Фото 404 | права на `media/`, або файли не скопійовані (крок 7) |
| Навчальний файл 404 | у nginx немає `location /_learning/`, або права на `learning/` (крок 13) |
| Навчальний файл порожній, 0 байтів | те саме: Django відповів X-Accel-Redirect, а nginx його не підхопив |
| Відео не завантажується, 413 | у nginx немає `location = /materials/add/` з `client_max_body_size 4g` (крок 13) |
| 403 на формах | `DJANGO_CSRF_TRUSTED_ORIGINS` — але зазвичай виводиться сам з `ALLOWED_HOSTS` |
| Нескінченний редирект | `DJANGO_SECURE_SSL="1"` без сертифіката — поставити `"0"` і перезапустити |
| 500 без пояснень | `journalctl -u uda -n 100` — трейсбеки пишуться в журнал |
| Сайт раптом «задумався» | `free -h` і графік CPU у Lightsail: могли скінчитися burst-кредити |

---

## Що далі

Коли дійде до бібліотеки — медіа переїжджає в Lightsail bucket. Код до цього
готовий: у базі лежать відносні шляхи, шаблони ходять через `.photo.url`,
жорстких `/media/` ніде немає. Міграція = синхронізувати файли в бакет,
змінити `STORAGES`, прибрати `location /media/` з nginx.

Навчальні файли поки свідомо лежать на диску інстансу (`/srv/uda/learning/`,
крок 13) — так захотіли, щоб усе для навчання було в одній папці на сервері.
Програми й література важать мало. Відео — перший кандидат у бакет:
коли його стане більше за 15–20 GB, переносимо. Для навчальних файлів це не
лише зміна `STORAGES`: віддачу через nginx (`X-Accel-Redirect`) треба буде
замінити на підписані тимчасові посилання бакета.
Фото профілів там можуть жити роками, бібліотека — ні.
