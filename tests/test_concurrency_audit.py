from decimal import Decimal

from audit.run import WINDOW_NS, expected_ledger, peak_overlap, rolling_peaks


def attempt(start, finish, *, status=200, fault=None):
    return {
        "received_ns": start,
        "finished_ns": finish,
        "wire_bytes": 1000,
        "output_cap": 512,
        "input_tokens": 200,
        "output_tokens": 120,
        "status": status,
        "fault": fault,
    }


def test_provider_receipts_audit_the_half_open_window_and_unsettled_tokens():
    attempts = [attempt(0, 5), attempt(4, 8), attempt(WINDOW_NS, WINDOW_NS + 5)]
    assert rolling_peaks(attempts) == {"rpm": 2, "retained_tpm": 640, "admission_tpm": 3216}
    assert rolling_peaks([attempt(0, 1), attempt(WINDOW_NS, WINDOW_NS + 1)])["rpm"] == 1
    assert peak_overlap(attempts, "received_ns", "finished_ns") == 2


def test_confirmed_and_uncertain_are_reconstructed_from_provider_receipts():
    attempts = [
        attempt(0, 1),
        attempt(1, 2, status=429, fault="429"),
        attempt(2, 3, status=500, fault="500"),
        attempt(3, 10, fault="timeout"),
    ]
    assert expected_ledger(attempts, Decimal(1), Decimal(2)) == {
        "confirmed": Decimal("0.000440"),
        "uncertain": Decimal("0.004240"),
        "reserved": Decimal(0),
        "known_input_tokens": 200,
        "known_output_tokens": 120,
    }
