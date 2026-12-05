"""P11: the retry helper, with a fake clock: no test waits for real."""
import unittest

from hotel_booking.api_retry import RetryableError, with_backoff


class FakeClock:
    def __init__(self) -> None:
        self.seconds = 0.0
        self.sleeps_ms: list[float] = []
        self.ceilings_ms: list[float] = []

    def now(self) -> float:
        return self.seconds

    def sleep(self, seconds: float) -> None:
        self.sleeps_ms.append(round(seconds * 1000, 3))
        self.seconds += seconds

    def wait_at_the_ceiling(self, low: float, high: float) -> float:
        self.ceilings_ms.append(high)
        return high  # the longest wait full jitter allows


class RetryTests(unittest.TestCase):
    def test_backoff_doubles_the_ceiling_with_full_jitter_and_then_succeeds(self):
        clock = FakeClock()
        attempts = []

        def flaky():
            attempts.append(1)
            if len(attempts) < 4:
                raise RetryableError("timeout")
            return "201 R101"

        result = with_backoff(flaky, deadline_ms=60_000, wait=lambda low, high: high / 2,
                              sleep=clock.sleep, now=clock.now)

        self.assertEqual("201 R101", result)
        self.assertEqual(4, len(attempts))
        self.assertEqual([50, 100, 200], clock.sleeps_ms)  # half of 100, 200, 400 ms

    def test_backoff_stops_at_the_deadline_not_after_a_number_of_attempts(self):
        clock = FakeClock()
        attempts = []

        def always_down():
            attempts.append(1)
            raise RetryableError("503")

        with self.assertRaises(RetryableError):
            with_backoff(always_down, deadline_ms=10_000, wait=clock.wait_at_the_ceiling,
                         sleep=clock.sleep, now=clock.now)

        # 100+200+400+800+1600+3200 = 6300 ms; another 3200 would end at 9500 (allowed);
        # the next 3200 would end at 12700 > 10000, so it stops without sleeping.
        self.assertEqual([100, 200, 400, 800, 1600, 3200, 3200], clock.sleeps_ms)
        self.assertEqual([100, 200, 400, 800, 1600, 3200, 3200, 3200], clock.ceilings_ms)
        self.assertEqual(8, len(attempts))
        self.assertLessEqual(clock.seconds * 1000, 10_000)


if __name__ == "__main__":
    unittest.main()
