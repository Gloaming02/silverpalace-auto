import unittest
from sample_sale import measure


class SaleSampleTest(unittest.TestCase):
    def test_intervening_income_does_not_count(self):
        for refund in (0, 3, 6):
            result = measure((10,1,6),(4,2,6),(18,3,6),(18+refund,2,6))
            self.assertEqual(result, dict(cost=6, refund=refund, ratio=refund/6))

    def test_invalid_readings(self):
        for end in [(18,3,6),(18,1,6),(18,2,5),(17,2,6)]:
            with self.assertRaises(ValueError):
                measure((10,1,6),(4,2,6),(18,3,6),end)
