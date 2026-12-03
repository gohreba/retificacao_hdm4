"""Regression tests for shared budget UI and session handoff."""
import unittest, zipfile, json
from pathlib import Path
from core import load_project, parse_pdf
from budget import get_workbook
from budget_ui import show_budget_diagnostic, show_budget_retification
from arvoredo import budget_profile, CODE
from traffic import load_budget_package

ROOT=Path(__file__).resolve().parent.parent
class UI:
 def __init__(self,approve=False):self.approve=approve;self.trace=[];self.errors=[];self.downloads=[]
 def __enter__(self):return self
 def __exit__(self,*a):pass
 def subheader(self,*a):pass
 def caption(self,*a):pass
 def info(self,*a):pass
 def warning(self,*a):pass
 def success(self,*a):pass
 def write(self,*a):pass
 def error(self,a):self.errors.append(a)
 def dataframe(self,*a,**k):pass
 def table(self,*a,**k):pass
 def expander(self,*a,**k):return self
 def columns(self,n):return [self]*n
 def metric(self,*a):self.trace.append(('metric',a[0]))
 def checkbox(self,label,**k):self.trace.append(('checkbox',label));return self.approve
 def radio(self,label,options,**k):self.trace.append(('radio',label));return options[0]
 def download_button(self,label,data,**k):self.downloads.append(k['file_name'])
class BudgetUITests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  needed=[ROOT/n for n in ('BNDES 1.zip','pomerode_medicao_047.pdf','aba5_B2_SC-283_diagnostico.zip')]
  if not all(p.exists() for p in needed):raise unittest.SkipTest('Insumos privados não distribuídos.')
  raw,pdf,_=[p.read_bytes() for p in needed];cls.p=load_project(raw,'SC-110');cls.m=parse_pdf(pdf);cls.original=get_workbook(raw,cls.p,{})
  with zipfile.ZipFile(needed[2]) as z:
   w=json.loads(z.read('planilha_valores_cache.json'));cls.m2=json.loads(z.read('diagnostico.json'))['medicao'];cls.p2=budget_profile(w,cls.m2)
 def test_same_controls(self):
  a,b=UI(),UI()
  self.assertTrue(show_budget_diagnostic(a,self.p,self.m,'SC-110'));self.assertTrue(show_budget_diagnostic(b,self.p2,self.m2,CODE))
  show_budget_retification(a,self.p,self.m,'SC-110',self.original);show_budget_retification(b,self.p2,self.m2,CODE,b'no export')
  self.assertEqual(a.trace,b.trace);self.assertFalse(a.errors or b.errors)
 def test_budget_handoff_real_b1(self):
  ui=UI(True);out=show_budget_retification(ui,self.p,self.m,'SC-110',self.original)
  self.assertFalse(ui.errors);self.assertIsNotNone(out);self.assertEqual(len(ui.downloads),2)
  b,a,c,package=out;self.assertEqual(load_budget_package(package,self.original,self.p,self.m,'SC-110'),(b,a,c))
 def test_specific_blocker(self):
  ui=UI();self.assertIsNone(show_budget_retification(ui,None,None,CODE,None,blockers=['Contrato incompatível.']));self.assertEqual(ui.errors,['Contrato incompatível.'])
