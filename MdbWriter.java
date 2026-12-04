import com.healthmarketscience.jackcess.*;
import java.io.*;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.math.*;

// Only operates on a temporary copy; allowlist and exact unique key checks.
class MdbWriter {
 static final Map<String,Set<String>> FIELDS=Map.of(
 "Project",Set.of("END_YEAR"),
 "NewSectionDef",Set.of("DURATION","FIN_COST","ECON_COST","YEAR1COST","YEAR2COST","YEAR3COST","YEAR4COST","YEAR5COST"),
 "Improves",Set.of("DURATION","FIN_COST","ECON_COST","COSTST_0","COSTST_1","COSTST_2","COSTST_3","COSTST_4"),
 "Prj_divPeriods",Set.of("START_YEAR","DESC"),"Prj_sectPeriodsDiv",Set.of("NEW_AADT","GROWTHTYPE"),"Prj_sectPeriodsDivVals",Set.of("COMP","GROWTH"),"Prj_sectOptMaint",Set.of("EFF_YEAR"));
 static final Map<String,Set<String>> KEYS=Map.of(
 "Project",Set.of("NAME"),
 "NewSectionDef",Set.of("NEWSECT_ID"),
 "Improves",Set.of("IMPSTD_ID"),"Prj_divPeriods",Set.of("ANALYSISID","ALTTIVE_ID","DIVPD_ID"),
 "Prj_sectPeriodsDiv",Set.of("ANALYSISID","ALTTIVE_ID","SEC_ID","DIVPD_ID"),
 "Prj_sectPeriodsDivVals",Set.of("ANALYSISID","ALTTIVE_ID","SEC_ID","DIVPD_ID","VEH_ID"),"Prj_sectOptMaint",Set.of("ANALYSISID","ALTTIVE_ID","SEC_ID","MAINTIT_ID"));
 // A horizon extension is a separate, single-operation plan, never an unrestricted Project edit.
 static void authorizeProjectHorizon(String action,Map<String,String> key,String field,String old,String value,long operations){
  if(!"UPDATE".equals(action)||!key.keySet().equals(Set.of("NAME"))||key.get("NAME").isBlank()||!"END_YEAR".equals(field)||operations!=1)
   throw new IllegalArgumentException("Project: somente uma atualização de END_YEAR por NAME é autorizada");
  int from=new BigDecimal(old).intValueExact(),to=new BigDecimal(value).intValueExact();
  if(from<1900||from>=to||(to!=2036&&to!=2046))throw new IllegalArgumentException("Project: extensão de horizonte inválida");
 }
 static String decode(String s){return new String(Base64.getDecoder().decode(s),StandardCharsets.UTF_8);}
 static boolean equal(Object a,String b){
  if(a==null)return b.isEmpty();
  if(a instanceof Number){try{double x=((Number)a).doubleValue(),y=Double.parseDouble(b);return Math.abs(x-y)<=Math.max(1e-6,Math.max(Math.abs(x),Math.abs(y))*1.5e-7);}catch(NumberFormatException ex){return false;}}
  return a.toString().equals(b);
 }
 static boolean matches(Row row,Map<String,String> key){for(var e:key.entrySet())if(!equal(row.get(e.getKey()),e.getValue()))return false;return true;}
 static Object convert(Column col,String s){
  BigDecimal n=new BigDecimal(s);
  switch(col.getType()){
   case BYTE:return n.intValueExact();
   case INT:return n.shortValueExact();
   case LONG:return n.intValueExact();
   case FLOAT:float f=n.floatValue();if(!Float.isFinite(f))throw new IllegalArgumentException("Float overflow");return f;
   case DOUBLE:double d=n.doubleValue();if(!Double.isFinite(d))throw new IllegalArgumentException("Double overflow");return d;
   case MONEY:case NUMERIC:return n;
   default:throw new IllegalArgumentException("Tipo numérico não suportado: "+col.getType());
  }
 }
 public static void main(String[] args)throws Exception{
  if(args.length!=2)throw new IllegalArgumentException("Uso: MDB TSV");
  try(Database db=DatabaseBuilder.open(new File(args[0]))){
   List<String> lines=Files.readAllLines(Path.of(args[1]),StandardCharsets.US_ASCII);
   long operations=lines.stream().filter(line->!line.isBlank()).count();
   for(String line:lines){
    if(line.isBlank())continue;
    String[] a=Arrays.stream(line.split("\t",-1)).map(MdbWriter::decode).toArray(String[]::new);
    String action=a[0],table=a[1];int k=Integer.parseInt(a[2]);Map<String,String> key=new LinkedHashMap<>();
    if(a.length<3+2*k+3)throw new IllegalArgumentException("Plano inválido");
    for(int i=0;i<k;i++)key.put(a[3+2*i],a[4+2*i]);
    String field=a[3+2*k],old=a[4+2*k],value=a[5+2*k];
    if(!KEYS.containsKey(table)||!KEYS.get(table).equals(key.keySet()))throw new IllegalArgumentException("Tabela/chave não autorizada");
    if(table.equals("Project"))authorizeProjectHorizon(action,key,field,old,value,operations);
    if(table.equals("NewSectionDef")&&(!action.equals("UPDATE")||!Set.of("1","2").contains(key.get("NEWSECT_ID"))))throw new IllegalArgumentException("NewSectionDef: somente atualização dos dois padrões inspecionados");
    if(action.equals("INSERT")){
     if(table.equals("Improves")||table.equals("NewSectionDef")||table.equals("Prj_sectOptMaint")||!"1".equals(key.get("ALTTIVE_ID"))||!Set.of("1","2").contains(key.get("DIVPD_ID")))throw new IllegalArgumentException("Inserção não autorizada");
     Table t=db.getTable(table);if(t==null)throw new IllegalStateException("Tabela ausente");
     for(Row r:t)if(matches(r,key))throw new IllegalStateException("Chave já existe");
     int pos=6+2*k;int n=Integer.parseInt(a[pos++]);if(a.length!=pos+2*n||n!=t.getColumns().size())throw new IllegalArgumentException("Colunas de inserção inválidas");
     Map<String,String> row=new HashMap<>();for(int i=0;i<n;i++)if(row.put(a[pos+2*i],a[pos+2*i+1])!=null)throw new IllegalArgumentException("Coluna duplicada");
     for(var e:key.entrySet())if(!e.getValue().equals(row.get(e.getKey())))throw new IllegalArgumentException("Chave divergente");
     Object[] values=new Object[n];for(Column col:t.getColumns()){
      String val=row.get(col.getName());if(val==null)throw new IllegalArgumentException("Coluna ausente");
      values[col.getColumnIndex()]=col.getType()==DataType.TEXT?val:convert(col,val);
     }
     t.addRow(values);continue;
    }
    if(a.length!=6+2*k)throw new IllegalArgumentException("Plano inválido");
    if(action.equals("UPDATE")){if(!FIELDS.get(table).contains(field))throw new IllegalArgumentException("Campo não autorizado");if(Set.of("DESC","GROWTH","GROWTHTYPE","EFF_YEAR").contains(field)&&!"1".equals(key.get("ALTTIVE_ID")))throw new IllegalArgumentException("Campo novo só autorizado no Projeto");}
    else if(!action.equals("DELETE")||table.equals("Improves")||table.equals("NewSectionDef")||table.equals("Prj_sectOptMaint")||!key.get("ALTTIVE_ID").equals("0"))throw new IllegalArgumentException("Exclusão não autorizada");
    Table t=db.getTable(table);if(t==null)throw new IllegalStateException("Tabela ausente");
    if(table.equals("Project")&&t.getRowCount()!=1)throw new IllegalStateException("MDB deve conter um único Project");
    int count=0;for(Row r:t)if(matches(r,key))count++;
    if(count!=1)throw new IllegalStateException("Chave não única: "+table+key);
    Cursor c=t.getDefaultCursor();c.reset();boolean done=false;
    while(c.moveToNextRow()){
     Row r=c.getCurrentRow();if(!matches(r,key))continue;
     if(action.equals("DELETE"))c.deleteCurrentRow();
     else{if(!equal(r.get(field),old))throw new IllegalStateException("Valor anterior divergente: "+table+field);Column col=t.getColumn(field);c.setCurrentRowValue(col,col.getType()==DataType.TEXT?value:convert(col,value));}
     done=true;break;
    }
    if(!done)throw new IllegalStateException("Registro não localizado");
   }
   db.flush();
  }
 }
}
