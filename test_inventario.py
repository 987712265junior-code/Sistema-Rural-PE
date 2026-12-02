import unittest
from SistemaRural_PE_nuevo_diseno import Medicamento

class TestInventario(unittest.TestCase):

    def setUp(self):
        self.med = Medicamento("F0001", "Paracetamol", 50)

    def test_stock_negativo(self):
        with self.assertRaises(ValueError):
            self.med.set_stock(-10)

    def test_stock_decimal(self):
        with self.assertRaises(ValueError):
            self.med.set_stock(5.5)

    def test_stock_valido(self):
        self.med.set_stock(100)
        self.assertEqual(self.med.get_stock(), 100)

if __name__ == "__main__":
    unittest.main()
