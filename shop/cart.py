"""Кошик — у сесії, без входу: купує будь-хто з сайту.

У сесії лежить лише {"<id товару>|<розмір>": кількість}. Назви й ціни щоразу
беруться з бази, тож кошик не тримає застарілих цін. Товар, який зняли з
публікації чи з наявності, з кошика просто зникає; варіант (розмір,
фасування), якого в товару більше немає, — теж.
"""

from dataclasses import dataclass

from .models import Product

SESSION_KEY = 'shop_cart'
MAX_QUANTITY = 20


@dataclass
class Line:
    key: str
    product: Product
    size: str
    quantity: int

    @property
    def price(self):
        return self.product.price_for(self.size)

    @property
    def subtotal(self):
        return None if self.price is None else self.price * self.quantity


class Cart:
    def __init__(self, request):
        self.session = request.session
        self.data = dict(self.session.get(SESSION_KEY, {}))

    @staticmethod
    def key(product, size=''):
        return f'{product.pk}|{size}'

    def add(self, product, size='', quantity=1):
        key = self.key(product, size)
        self.data[key] = min(self.data.get(key, 0) + quantity, MAX_QUANTITY)
        self._save()

    def update(self, key, quantity):
        if key not in self.data:
            return
        if quantity <= 0:
            del self.data[key]
        else:
            self.data[key] = min(quantity, MAX_QUANTITY)
        self._save()

    def clear(self):
        self.data = {}
        self._save()

    def lines(self):
        ids = {key.split('|', 1)[0] for key in self.data}
        products = Product.objects.published().filter(in_stock=True).in_bulk(
            [int(pk) for pk in ids if pk.isdigit()])
        lines = []
        for key, quantity in self.data.items():
            pk, _, size = key.partition('|')
            product = products.get(int(pk)) if pk.isdigit() else None
            if product is not None and size in (product.size_list or ['']):
                lines.append(Line(key, product, size, quantity))
        return lines

    def __len__(self):
        return sum(self.data.values())

    @staticmethod
    def total(lines):
        """Сума кошика; None, якщо хоч в одного товару ціни ще немає."""
        subtotals = [line.subtotal for line in lines]
        return None if None in subtotals else sum(subtotals)

    def _save(self):
        self.session[SESSION_KEY] = self.data
        self.session.modified = True
