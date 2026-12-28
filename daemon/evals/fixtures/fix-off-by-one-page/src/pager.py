def page(items, number, size):
    return items[(number - 1) * size:number*size + 1]
