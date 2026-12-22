"""Оплата замовлень магазину карткою через WayForPay (https://wiki.wayforpay.com).

Як іде платіж:

1. Людина оформлює замовлення (або відкриває посилання від менеджера). Сторінка
   `shop:pay` малює форму з підписаними полями (`purchase_fields`) і сама
   надсилає її на `secure.wayforpay.com/pay` — там людина вводить картку.
2. WayForPay шле результат на `serviceUrl` (`/api/payment/callback`) — JSON
   із підписом. Лише цьому запиту віримо: перевіряємо підпис і суму, ставимо
   замовленню «Оплачене» й відповідаємо підписаним `accept`. Без правильної
   відповіді WayForPay повторює запит до 4 днів.
3. Людину WayForPay повертає на `approvedUrl` чи `declinedUrl` з кабінету
   (`/payment/success`, `/payment/failed`). Якщо колбек ще не дійшов, сторінка
   питає статус сама (`check_status`), а потім показує подяку.

Номер платежу (orderReference) — `UDA-<№ замовлення>-<час>`: свій на кожну
спробу, бо WayForPay не приймає двічі той самий номер, а людина може
повторити оплату після відмови банку. За номером знаходимо замовлення.

Ключі — в оточенні (`WAYFORPAY_MERCHANT_ACCOUNT`, `WAYFORPAY_SECRET_KEY`).
Це єдина оплата в магазині: поки ключів немає, сайт лише приймає замовлення.
"""

import hashlib
import hmac
import json
import logging
import re
import time
from decimal import Decimal, InvalidOperation
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.utils import timezone

log = logging.getLogger(__name__)

PAY_URL = 'https://secure.wayforpay.com/pay'
API_URL = 'https://api.wayforpay.com/api'
TIMEOUT = 10

APPROVED = 'Approved'
# Гроші ще не списані, але й відмови немає: антифрод, обробка.
PENDING = {'Pending', 'InProcessing', 'WaitingAuthComplete'}
# Після них «Оплачене» знімаємо: гроші повернули клієнтові.
REFUNDED = {'Refunded', 'Voided', 'RefundInProcessing'}

REFERENCE = re.compile(r'^UDA-(\d+)-\d+$')


def enabled():
    return bool(settings.WAYFORPAY_MERCHANT_ACCOUNT and settings.WAYFORPAY_SECRET_KEY)


def sign(*values):
    """HMAC-MD5 рядка «a;b;c» секретним ключем мерчанта — так підписує WayForPay."""
    message = ';'.join(str(value) for value in values)
    return hmac.new(settings.WAYFORPAY_SECRET_KEY.encode(), message.encode(), hashlib.md5).hexdigest()


def new_reference(order):
    return f'UDA-{order.pk}-{int(time.time())}'


def order_pk(reference):
    match = REFERENCE.match(reference or '')
    return int(match.group(1)) if match else None


def _phone(phone):
    digits = re.sub(r'\D', '', phone)
    return f'38{digits}' if len(digits) == 10 and digits.startswith('0') else digits


def purchase_fields(order, reference, service_url):
    """Поля форми на secure.wayforpay.com/pay — у тому порядку, як їх підписують."""
    items = list(order.items.all())
    names = [f'{item.name}, {item.size}' if item.size else item.name for item in items]
    counts = [item.quantity for item in items]
    prices = [item.price for item in items]
    if sum(item.subtotal or 0 for item in items) != order.total or None in prices:
        # Суму погодив менеджер (товар без ціни, знижка): рядки з нею не зійдуться,
        # тож WayForPay бачить одну позицію на всю суму.
        names, counts, prices = [f'Замовлення №{order.pk}, магазин Академії'], [1], [order.total]
    order_date = int(order.created_at.timestamp())
    account, domain = settings.WAYFORPAY_MERCHANT_ACCOUNT, settings.WAYFORPAY_DOMAIN
    first, _, last = order.name.strip().partition(' ')
    fields = [
        ('merchantAccount', account),
        ('merchantDomainName', domain),
        ('merchantTransactionSecureType', 'AUTO'),
        ('merchantSignature', sign(account, domain, reference, order_date, order.total, 'UAH',
                                   *names, *counts, *prices)),
        ('orderReference', reference),
        ('orderDate', order_date),
        ('amount', order.total),
        ('currency', 'UAH'),
        ('language', 'UA'),
        ('serviceUrl', service_url),
        *(('productName[]', name) for name in names),
        *(('productPrice[]', price) for price in prices),
        *(('productCount[]', count) for count in counts),
        ('clientFirstName', first),
        ('clientLastName', last.strip()),
        ('clientPhone', _phone(order.phone)),
    ]
    if order.email:
        fields.append(('clientEmail', order.email))
    return fields


def _amount(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def verify(data):
    """Чи справді це WayForPay: наш мерчант і правильний підпис відповіді."""
    if not enabled() or data.get('merchantAccount') != settings.WAYFORPAY_MERCHANT_ACCOUNT:
        return False
    expected = sign(*(data.get(name, '') for name in (
        'merchantAccount', 'orderReference', 'amount', 'currency',
        'authCode', 'cardPan', 'transactionStatus', 'reasonCode')))
    return hmac.compare_digest(expected, str(data.get('merchantSignature', '')))


def apply(order, data):
    """Записати в замовлення результат платежу (з колбека чи CHECK_STATUS).

    «Оплачене» ставимо лише на Approved у гривнях і з сумою замовлення.
    Пізніша відмова іншої спроби вже оплачене замовлення не чіпає.
    """
    status = data.get('transactionStatus', '')
    reference = data.get('orderReference', '')
    if order.paid_at and status not in REFUNDED and status != APPROVED:
        return
    order.payment_reference = reference
    order.payment_status = status
    if status == APPROVED:
        if data.get('currency') != 'UAH' or _amount(data.get('amount')) != Decimal(order.total or 0):
            log.error('WayForPay: сума %s %s не збігається із замовленням №%s (%s грн)',
                      data.get('amount'), data.get('currency'), order.pk, order.total)
            order.payment_status = 'AmountMismatch'
        elif not order.paid_at:
            order.paid_at = timezone.now()
            if order.status in (order.Status.NEW, order.Status.CONFIRMED):
                order.status = order.Status.PAID
    elif status in REFUNDED:
        order.paid_at = None
        if order.status == order.Status.PAID:
            order.status = order.Status.CONFIRMED
    order.save(update_fields=['payment_reference', 'payment_status', 'paid_at', 'status', 'updated_at'])


def accept(reference):
    """Відповідь на колбек: без неї WayForPay шле той самий запит ще 4 дні."""
    now = int(time.time())
    return {'orderReference': reference, 'status': 'accept', 'time': now,
            'signature': sign(reference, 'accept', now)}


class Unavailable(Exception):
    pass


def check_status(reference):
    """Спитати WayForPay про платіж напряму — коли колбек ще не дійшов."""
    if not (enabled() and settings.WAYFORPAY_ONLINE):
        raise Unavailable('оплату не налаштовано або мережу вимкнено')
    account = settings.WAYFORPAY_MERCHANT_ACCOUNT
    payload = json.dumps({
        'transactionType': 'CHECK_STATUS',
        'merchantAccount': account,
        'orderReference': reference,
        'merchantSignature': sign(account, reference),
        'apiVersion': 1,
    }).encode()
    request = Request(API_URL, data=payload, headers={
        'Content-Type': 'application/json', 'User-Agent': 'uda-platform'})
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            # Суми — рядком, як прийшли: підпис рахували саме з них.
            data = json.load(response, parse_float=str)
    except (URLError, OSError, ValueError) as error:
        raise Unavailable(error) from error
    if data.get('orderReference') != reference or not verify(data):
        raise Unavailable(f'неочікувана відповідь: {data.get("reason") or data}')
    return data
