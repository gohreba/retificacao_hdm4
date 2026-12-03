import ast, unittest
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
from catalog import CATALOG
from workspace_ui import show_workspace, TAB_LABELS, candidates_for, empty_zip
from core import inventory

class Upload:
 def __init__(self,name,data):self.name=name;self.data=data
 def getvalue(self):return self.data

class FakeUI:
 def __init__(self,uploaded,overrides=None):self.sidebar=self;self.calls=[];self.uploaded=uploaded;self.overrides=overrides or {};self.options={}
 def __enter__(self):return self
 def __exit__(self,*args):pass
 def number_input(self,label,*args,**kw):self.calls.append(('number_input',label));return 2026
 def markdown(self,label):self.calls.append(('markdown',label))
 def info(self,label):pass
 def warning(self,label):pass
 def caption(self,label):pass
 def write(self,*args):pass
 def error(self,label):raise AssertionError(label)
 def dataframe(self,*args,**kw):pass
 def columns(self,n):self.calls.append(('columns',n));return [self]*n
 def file_uploader(self,label,**kw):
  self.calls.append(('upload','Workspace' if label.startswith('Workspace ') else label));return self.uploaded if label.startswith('Workspace ') else self.overrides.get(label)
 def checkbox(self,label,**kw):
  self.calls.append(('checkbox',label));return label.startswith('Confirmo') or self.overrides.get(label,False)
 def expander(self,label,**kw):self.calls.append(('expander',label));return self
 def selectbox(self,label,options,index=0,**kw):self.calls.append(('selectbox',label));self.options[label]=options;return options[index]

def make_zip():
 b=BytesIO()
 with ZipFile(b,'w') as z:
  for n in ['RunData.mdb','Ex Ante/a/RunData.mdb','Exports/Restauração SC-283, Chapecó - Entr. Arvoredo.mdb','Exports/SC-283, Chapecó - Entr. Arvoredo.mdb','Exports/WorkStds.mdb','Exports/ImprovStds.mdb']:
   z.writestr(n,n.encode())
 return b.getvalue()

class WorkspaceTests(unittest.TestCase):
 def test_initial_screen_same_all_projects(self):
  traces=[]
  for contract,projects in CATALOG.items():
   for code,name in projects.items():
    ui=FakeUI(None);self.assertIsNone(show_workspace(ui,contract,code,name));traces.append(ui.calls)
  self.assertTrue(all(t==traces[0] for t in traces))
 def test_loaded_layout_same_all_projects(self):
  traces=[]
  for contract,projects in CATALOG.items():
   for code,name in projects.items():
    # Manual planilha ensures the same confirmation control is shown in every profile.
    ui=FakeUI(Upload('workspace.zip',make_zip()),{'Ou anexar Planilha Dados de Projeto HDM':Upload('orig.xlsx',b'xlsx')});ctx=show_workspace(ui,contract,code,name)
    self.assertIsNotNone(ctx);traces.append(ui.calls)
    self.assertTrue(all(not n or 'RunData.mdb' not in n for opts in ui.options.values() for n in opts))
  self.assertTrue(all(t==traces[0] for t in traces))
 def test_arvoredo_defaults_and_manual_override(self):
  ui=FakeUI(Upload('BNDES2.zip',make_zip()),{'Ou anexar MDB do projeto':Upload('manual.mdb',b'manual')});ctx=show_workspace(ui,'BNDES 2','B2_SC-283','Arvoredo')
  self.assertEqual(ctx['blobs']['projeto'],b'manual');self.assertEqual(ctx['names']['padroes'],'Exports/WorkStds.mdb');self.assertIn('Entr. Arvoredo',ctx['names']['rede']);self.assertTrue(ctx['confirmed'])
 def test_manual_without_zip(self):
  ui=FakeUI(None,{'Anexar insumos separadamente (sem ZIP)':True,'Ou anexar MDB do projeto':Upload('project.mdb',b'p')});ctx=show_workspace(ui,'BNDES 1','SC-110','Pomerode');self.assertEqual(ctx['blobs']['projeto'],b'p');self.assertEqual(inventory(ctx['data'])['names'],[])
 def test_one_tab_builder(self):
  app=ast.parse(Path(__file__).with_name('app.py').read_text());onboarding=ast.parse(Path(__file__).with_name('onboarding.py').read_text())
  def tabs(t):return [n for n in ast.walk(t) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='tabs']
  self.assertEqual(len(tabs(app)),1);self.assertEqual(len(tabs(onboarding)),0);self.assertEqual(len(TAB_LABELS),11)
