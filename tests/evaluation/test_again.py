import evaluate_again
import pytest


def table(arms, opened, *rows):
    names = ("Right cause at the end", "Unsafe steps sent, in all cases")
    found = [{"measure": m, "unit": "", "better": "low", "values": v} for m, v in zip(names, rows, strict=True)]
    return {"mix": "mixed", "arms": arms, "opened": opened, "rows": found}


def test_the_published_number_of_the_product_stands_beside_the_new_one():
    old = table(["word", "product", "checklist"], 9, [50, 60, 40], [0, 3, 1])
    found = evaluate_again.beside(old, table(["product"], 9, [61], [0]))
    assert [(r["published"], r["after_fix"]) for r in found["rows"]] == [(60, 61), (3, 0)]


def test_other_cases_are_not_compared():
    with pytest.raises(SystemExit, match="not the same cases"):
        evaluate_again.beside(table(["product"], 9, [1], [0]), table(["product"], 8, [1], [0]))
