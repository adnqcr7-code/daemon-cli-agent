from src.pricing import total_with_tax_a, total_with_tax_b


def test_both_totals_apply_20_percent_tax():
    assert total_with_tax_a(100) == 120
    assert total_with_tax_b(100) == 120
