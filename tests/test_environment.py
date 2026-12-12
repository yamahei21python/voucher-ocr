from voucher_ocr.reading.engines.environment import classify_vendor


def test_classify_vendor():
    assert classify_vendor(["NVIDIA GeForce RTX 4060"]) == "nvidia"
    assert classify_vendor(["Intel(R) Iris(R) Xe Graphics"]) == "intel"
    assert classify_vendor(["AMD Radeon Graphics"]) == "amd"
    assert classify_vendor(["Apple M2"]) == "apple"
    assert classify_vendor(["Mystery GPU"]) == "unknown"
    assert classify_vendor([]) == "none"
