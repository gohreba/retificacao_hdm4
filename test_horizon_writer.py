"""Regression for the Java authorization that blocked the complementary MDB in v1.7.0."""
import copy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from logical168 import horizon_operation
from mdb_writer import apply_expected, verify_database

ROOT = Path(__file__).parent

class HorizonWriterTests(unittest.TestCase):
 def test_horizon_readback(self):
  row={'NAME':'Restauração SC-110, Pomerode - Pé da Serra - VARIAÇÃO vmd','START_YEAR':'2022','END_YEAR':'2033','NETWORK':'Rede original'}
  db={'catalog':['Project','Other'],'tables':{'Project':{'columns':list(row),'rows':[row]},'Other':{'columns':['A'],'rows':[{'A':'1'}]}}}
  op=horizon_operation(db,'SC-110',2036)
  after=apply_expected(db,[op]);self.assertTrue(verify_database(db,after,[op]));self.assertEqual(row['END_YEAR'],'2033')
  self.assertEqual(after['tables']['Project']['rows'][0]['END_YEAR'],'2036')
  for field,val in [('START_YEAR','2027'),('NETWORK','Outra')]:
   altered=copy.deepcopy(after);altered['tables']['Project']['rows'][0][field]=val
   with self.assertRaises(ValueError):verify_database(db,altered,[op])
  with self.assertRaises(ValueError):horizon_operation(db,'SC-110',2030)
 def test_java_allowlist_and_guard(self):
  source=(ROOT/'MdbWriter.java').read_text()
  self.assertIn('"Project",Set.of("END_YEAR")',source)
  self.assertIn('"Project",Set.of("NAME")',source)
  self.assertIn('if(table.equals("Project"))authorizeProjectHorizon(action,key,field,old,value,operations);',source)
  self.assertIn('if(table.equals("Project")&&t.getRowCount()!=1)',source)
 @unittest.skipUnless(shutil.which('java'),'Java indisponível')
 def test_java_guard_behavior(self):
  # Execute the actual production guard in isolation, without Jackcess or Maven.
  source=(ROOT/'MdbWriter.java').read_text()
  guard=source[source.index(' static void authorizeProjectHorizon('):source.index(' static String decode(')]
  java='''import java.util.*; import java.math.*; class HorizonTest {\n'''+guard+'''
   static void reject(String action,Map<String,String> key,String field,String old,String value,long count){
    try {authorizeProjectHorizon(action,key,field,old,value,count);}catch(RuntimeException e){return;}throw new AssertionError("Accepted invalid plan");
   }
   public static void main(String[] args){
    var key=Map.of("NAME","Pomerode");
    authorizeProjectHorizon("UPDATE",key,"END_YEAR","2033","2036",1);
    authorizeProjectHorizon("UPDATE",key,"END_YEAR","2045","2046",1);
    reject("INSERT",key,"END_YEAR","2033","2036",1);
    reject("DELETE",key,"END_YEAR","2033","2036",1);
    reject("UPDATE",key,"START_YEAR","2022","2036",1);
    reject("UPDATE",Map.of("PROJECT_ID","0"),"END_YEAR","2033","2036",1);
    reject("UPDATE",key,"END_YEAR","2033","2036",2);
    reject("UPDATE",key,"END_YEAR","2036","2036",1);
    reject("UPDATE",key,"END_YEAR","2040","2036",1);
    reject("UPDATE",key,"END_YEAR","2033","2099",1);
    reject("UPDATE",key,"END_YEAR","2033","2036.5",1);
   }
  }'''
  with tempfile.TemporaryDirectory() as temp:
   path=Path(temp)/'HorizonTest.java';path.write_text(java)
   p=subprocess.run(['java',str(path)],capture_output=True,text=True,timeout=30)
   self.assertEqual(p.returncode,0,p.stderr)
