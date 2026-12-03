import unittest
from catalog import CATALOG,effective_start
from core import PROJECTS
from improvements import schedule_values
from decimal import Decimal
from pathlib import Path
import ast
class CatalogTests(unittest.TestCase):
 def test_catalog(self):
  self.assertEqual([len(v) for v in CATALOG.values()],[2,4,3]);codes=[k for v in CATALOG.values() for k in v];self.assertEqual(len(codes),len(set(codes)));self.assertEqual(set(PROJECTS),set(CATALOG['BNDES 1']))
 def test_schedule(self):
  self.assertEqual(effective_start('SC-283','2'),2023);self.assertEqual(schedule_values(2023,2026,5,100),[25,25,25,25,0]);self.assertEqual(schedule_values(2022,2026,5,100),[20]*5);self.assertEqual(sum(schedule_values(2024,2026,5,100)),Decimal(100));self.assertIsNone(effective_start('B2_SC-283','2'))
 def test_all_downloads_prefixed(self):
  for file in ('app.py','budget_ui.py','improvements.py','mdb_writer.py','dashboard.py','onboarding.py'):
   source=Path(__file__).with_name(file).read_text()
   for node in ast.walk(ast.parse(source)):
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='download_button':
     expr=next(k.value for k in node.keywords if k.arg=='file_name');self.assertIn('aba',ast.unparse(expr),file)
