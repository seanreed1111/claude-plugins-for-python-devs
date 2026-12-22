import time

from shop.receipts import Receipt


def test_receipt_age_counts_whole_seconds() -> None:
    receipt = Receipt(total="9.99")

    time.sleep(1)

    assert receipt.age_seconds() == 1
