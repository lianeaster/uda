"""Міста й відділення Нової пошти для форми замовлення.

Довідники Нової пошти (`Address.getCities`, `AddressGeneral.getWarehouses`)
відповідають і без ключа; якщо в оточенні є `NOVA_POSHTA_API_KEY`, він іде в
запит — знадобиться, коли дійде до створення накладних. Відповіді кешуємо на
добу: довідник міняється рідко, а кожна літера в полі — це запит.

API не відповів — повертаємо порожній список і `ok=False`: форма лишає поля
звичайними текстовими, і людина вписує місто й відділення сама.
"""

import json
import logging
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

API_URL = 'https://api.novaposhta.ua/v2.0/json/'
TIMEOUT = 5
CACHE_FOR = 60 * 60 * 24
LIMIT = 20


class Unavailable(Exception):
    pass


def call(model, method, properties):
    if not settings.NOVA_POSHTA_ONLINE:
        raise Unavailable('мережу вимкнено (NOVA_POSHTA_ONLINE)')
    payload = json.dumps({
        'apiKey': settings.NOVA_POSHTA_API_KEY,
        'modelName': model,
        'calledMethod': method,
        'methodProperties': properties,
    }).encode()
    request = Request(API_URL, data=payload, headers={
        'Content-Type': 'application/json', 'User-Agent': 'uda-platform'})
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            data = json.load(response)
    except (URLError, OSError, ValueError) as error:
        raise Unavailable(error) from error
    if not data.get('success'):
        raise Unavailable(data.get('errors'))
    return data['data']


def _cached(key, fetch):
    found = cache.get(key)
    if found is not None:
        return found, True
    try:
        found = fetch()
    except Unavailable as error:
        log.warning('Нова пошта не відповіла: %s', error)
        return [], False
    cache.set(key, found, CACHE_FOR)
    return found, True


def cities(query):
    """Міста, чия назва починається з `query`: [{ref, name, area}]; і чи відповів API."""
    query = query.strip()
    if len(query) < 2:
        return [], True
    return _cached(f'np-cities:{query.lower()}', lambda: [
        {'ref': city['Ref'], 'name': city['Description'], 'area': city.get('AreaDescription', '')}
        for city in call('Address', 'getCities', {'FindByString': query, 'Limit': str(LIMIT)})
    ])


def warehouses(city_ref, query=''):
    """Відділення й поштомати міста: [{ref, name, number}]; і чи відповів API.

    `query` — номер чи шматок адреси; порожній — перші відділення міста.
    """
    if not city_ref:
        return [], True
    query = query.strip()
    return _cached(f'np-warehouses:{city_ref}:{query.lower()}', lambda: [
        {'ref': place['Ref'], 'name': place['Description'], 'number': place.get('Number', '')}
        for place in call('AddressGeneral', 'getWarehouses', {
            'CityRef': city_ref, 'FindByString': query, 'Limit': '50', 'Language': 'UA'})
    ])
