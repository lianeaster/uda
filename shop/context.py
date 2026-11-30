from .cart import Cart


def cart(request):
    """Скільки речей у кошику — для лічильника біля «Магазину» в меню Академії."""
    return {'cart_count': len(Cart(request)) if hasattr(request, 'session') else 0}
