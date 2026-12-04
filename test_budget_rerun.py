"""Regression: ZIP metadata must not invalidate write approval on reruns."""
import io, json, time, unittest, zipfile
from unittest.mock import patch
from pathlib import Path
from budget_ui import make_budget_package, show_budget_retification
from core import sha,load_project,parse_pdf
from budget import get_workbook
from traffic import load_budget_package
from test_budget_ui import UI

class RerunTests(unittest.TestCase):
 def test_legacy_bug_and_fixed_package(self):
  def legacy():
   out=io.BytesIO()
   with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('orcamento.xlsx',b'payload')
   return out.getvalue()
  def run():
   pkg=make_budget_package('orcamento.xlsx',b'payload',{'resultado':{'global_economico':100}},[{'valor':100}])
   audit={'sha_pacote_orcamento':sha(pkg),'operacoes':[{'old':2026,'new':2027}]}
   return pkg,sha(json.dumps(audit).encode())
  with patch('zipfile.time.localtime',return_value=time.struct_time((2026,12,4,10,0,0,4,338,0))):
   old1=legacy();a=run()
  with patch('zipfile.time.localtime',return_value=time.struct_time((2026,12,4,10,0,4,4,338,0))):
   old2=legacy();b=run()
  self.assertNotEqual(sha(old1),sha(old2));self.assertEqual(a,b)
  with zipfile.ZipFile(io.BytesIO(a[0])) as z:self.assertIsNone(z.testzip());self.assertEqual(z.read('orcamento.xlsx'),b'payload')
 def test_content_changes_invalidate(self):
  base=make_budget_package('x.xlsx',b'x',{'a':1},[{'v':1}])
  for changed in (make_budget_package('x.xlsx',b'y',{'a':1},[{'v':1}]),make_budget_package('x.xlsx',b'x',{'a':2},[{'v':1}]),make_budget_package('x.xlsx',b'x',{'a':1},[{'v':2}])):
   self.assertNotEqual(sha(base),sha(changed))
 def test_actual_budget_ui_two_reruns(self):
  root=Path(__file__).resolve().parent.parent
  z=root/'BNDES 1.zip'; pdf=root/'pomerode_medicao_047.pdf'
  if not z.exists() or not pdf.exists():self.skipTest('Insumos privados não distribuídos.')
  raw=z.read_bytes();p=load_project(raw,'SC-110');m=parse_pdf(pdf.read_bytes());original=get_workbook(raw,p,{})
  with patch('zipfile.time.localtime',return_value=time.struct_time((2026,12,4,10,0,0,4,338,0))):a=show_budget_retification(UI(True),p,m,'SC-110',original)
  with patch('zipfile.time.localtime',return_value=time.struct_time((2026,12,4,10,0,4,4,338,0))):b=show_budget_retification(UI(True),p,m,'SC-110',original)
  self.assertIsNotNone(a);self.assertEqual(a,b);self.assertEqual(load_budget_package(a[3],original,p,m,'SC-110'),a[:3])
