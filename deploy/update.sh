#!/usr/bin/env bash
# Оновити сайт на сервері: код, залежності, база, статика, перезапуск, перевірка.
#
#   sudo bash /srv/uda/deploy/update.sh
#
# Можна запускати повторно: що вже зроблено, вдруге не робиться. На першій же
# помилці зупиняється. Воркери перезапускаються лише після міграцій, тож до
# того моменту сайт працює на попередній версії.
# Змінювали /etc/uda.env — потрібен ще `sudo systemctl restart uda` (reload
# оточення не перечитує, див. DEPLOY.md).

set -euo pipefail

APP_DIR=${UDA_APP_DIR:-/srv/uda}
ENV_FILE=${UDA_ENV_FILE:-/etc/uda.env}
BACKUP_DIR=${UDA_BACKUP_DIR:-/var/backups/uda}
DOMAIN=ufic.com.ua
PAGES=(/ /academy/ /academy/courses/ /academy/constructor/ /academy/shop/ /academy/shop/cart/ /login/)

STEP=''
DUMP=''

step() { STEP=$1; echo; echo "== $1"; }
app() { sudo -u uda "$@"; }
manage() { app "$APP_DIR/deploy/manage.sh" "$@"; }

finish() {
    local code=$?
    if [[ $code == 0 ]]; then return; fi
    echo
    echo "ЗУПИНЕНО на кроці «${STEP}». Надішліть увесь цей вивід."
    if [[ -n "$DUMP" ]]; then echo "Копія бази до міграції: $DUMP"; fi
}

backup_db() {
    mkdir -p "$BACKUP_DIR"
    # Окремо від щоденного бекапу: той має одне ім'я на день і перезаписався б.
    local file
    file="$BACKUP_DIR/db-before-update-$(date +%F-%H%M%S).dump"
    (
        set -a
        # shellcheck disable=SC1090
        source "$ENV_FILE"
        set +a
        PGPASSWORD="$DJANGO_DB_PASSWORD" pg_dump --format=c --file="$file" \
            --host="${DJANGO_DB_HOST:-127.0.0.1}" --port="${DJANGO_DB_PORT:-5432}" \
            --username="${DJANGO_DB_USER:-uda}" "$DJANGO_DB_NAME"
    )
    chmod 600 "$file"
    DUMP=$file
    echo "Копія бази: $DUMP ($(du -h "$DUMP" | cut -f1))"
}

# Просимо nginx на цій самій машині, але за справжнім доменом і сертифікатом.
fetch() { curl -sS --max-time 20 --resolve "$DOMAIN:443:127.0.0.1" "$@"; }

check_site() {
    local bad=0 code page css
    for page in "${PAGES[@]}"; do
        code=$(fetch -o /dev/null -w '%{http_code}' "https://$DOMAIN$page" || true)
        if [[ "$code" == 200 ]]; then echo "  ок   $page"; else echo "  ПОМИЛКА $code  $page"; bad=1; fi
    done
    # Адресу Адміністративної платформи не друкуємо: цей вивід пересилають.
    page=$(set +u; source "$ENV_FILE"; echo "${UDA_OFFICE_PATH:-office}")
    code=$(fetch -o /dev/null -w '%{http_code}' "https://$DOMAIN/$page/login/" || true)
    if [[ "$code" == 200 ]]; then echo '  ок   вхід Адміністративної платформи'; else echo "  ПОМИЛКА $code  вхід Адміністративної платформи"; bad=1; fi
    # Стилі зі сторінки справді віддаються — інакше сайт був би без верстки.
    css=$(fetch "https://$DOMAIN/academy/shop/" | grep -o '/static/css/shop[^"]*\.css' | head -n 1 || true)
    code=$(fetch -o /dev/null -w '%{http_code}' "https://$DOMAIN$css" || true)
    if [[ -n "$css" && "$code" == 200 ]]; then echo "  ок   $css"; else echo "  ПОМИЛКА $code  стилі магазину"; bad=1; fi
    return "$bad"
}

# Усе у функції: bash дочитує її до кінця ще до запуску, тож `git pull` може
# спокійно замінити й сам цей файл.
main() {
    if [[ "$(id -u)" != 0 ]]; then echo "Запустіть через sudo: sudo bash $0" >&2; exit 1; fi
    trap finish EXIT
    cd "$APP_DIR"

    step '1/7 Код'
    app git pull --ff-only
    app git log --oneline -1

    step '2/7 Залежності'
    app .venv/bin/pip install --quiet --disable-pip-version-check -r requirements.txt
    manage check

    step '3/7 Копія бази'
    if manage migrate --check >/dev/null 2>&1; then
        echo 'Нових міграцій немає — копія не потрібна.'
    else
        backup_db
    fi

    step '4/7 Статика'
    manage collectstatic --noinput | tail -n 1

    step '5/7 Міграції'
    manage migrate --noinput

    step '6/7 Перезапуск'
    systemctl reload uda
    sleep 5
    systemctl is-active uda

    step '7/7 Перевірка сайту'
    check_site

    echo
    echo 'ГОТОВО: сайт оновлено.'
}

main "$@"
exit
