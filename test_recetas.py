import unittest
from unittest.mock import Mock
from SistemaRural_PE_nuevo_diseno import RecetaMedica

class TestRecetas(unittest.TestCase):

    def setUp(self):
        self.med = Mock()
        self.med.get_stock.return_value = 100

    def test_cantidad_negativa(self):
        with self.assertRaises(ValueError):
            RecetaMedica("R0001", None, self.med, -5)

    def test_cantidad_decimal(self):
        with self.assertRaises(ValueError):
            RecetaMedica("R0001", None, self.med, 2.5)

    def test_stock_insuficiente(self):
        with self.assertRaises(ValueError):
            RecetaMedica("R0001", None, self.med, 150)

    def test_descuento_stock(self):
        RecetaMedica("R0001", None, self.med, 10)
        self.med.set_stock.assert_called_once_with(90)

if __name__ == "__main__":
    unittest.main()
