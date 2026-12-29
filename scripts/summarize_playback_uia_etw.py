"""Stream UIAutomation ETW XML; preserve client/target PID roles and no UI text.
Usage: python scripts/summarize_playback_uia_etw.py trace.xml TARGET_PID output.json
The 509 payload ProcessId is a target, not the System Execution emitter PID.
"""
import sys,json,collections,datetime,xml.etree.ElementTree as ET
from pathlib import Path

def summarize(path,target):
 ns={'e':'http://schemas.microsoft.com/win/2004/08/events/event'}
 counts=collections.Counter();calls=[];emitters=collections.Counter();missing=collections.Counter()
 for _,node in ET.iterparse(path,events=('end',)):
  if node.tag!='{'+ns['e']+'}Event':continue
  system=node.find('e:System',ns)
  if system is None:node.clear();continue
  identifier=system.findtext('e:EventID',default='',namespaces=ns);ex=system.find('e:Execution',ns);stamp=system.find('e:TimeCreated',ns)
  pid=int(ex.get('ProcessID','0')) if ex is not None else 0
  data={d.get('Name'):d.text or '' for d in node.findall('e:EventData/e:Data',ns)}
  try:server=int(data.get('ProcessId','0').strip() or 0)
  except ValueError:server=0
  relevant=(identifier in ('509','510') and server==target) or (identifier in ('517','518','519','520','521','522') and pid==target)
  if relevant:
   method=data.get('MethodName','');counts[(identifier,pid,method)]+=1;emitters[pid]+=1
   if len(calls)<100000:calls.append({'event':identifier,'emitter_pid':pid,'target_pid':server,'thread_id':int(ex.get('ThreadID','0')) if ex is not None else 0,'time':stamp.get('SystemTime') if stamp is not None else None,'fields':data})
  node.clear()
 starts={};pairs=[]
 for call in calls:
  key=(call['emitter_pid'],call['fields'].get('InstanceId'))
  if call['event']=='509':starts[key]=call
  elif call['event']=='510' and key in starts:
   first=starts.pop(key)
   try:elapsed=(datetime.datetime.fromisoformat(call['time'])-datetime.datetime.fromisoformat(first['time'])).total_seconds()
   except (ValueError,TypeError):elapsed=None
   pairs.append({'client_pid':call['emitter_pid'],'target_pid':target,'method':call['fields'].get('MethodName'),'instance_id':key[1],'start':first['time'],'end':call['time'],'elapsed_s':elapsed})
 return {'target_pid':target,'counts':[{'event':k[0],'emitter_pid':k[1],'method':k[2],'count':v} for k,v in counts.most_common()],'emitters':dict(emitters),'calls':calls,'paired_client_calls':pairs,'calls_truncated':len(calls)==100000,'limitations':'Circular ETL bounded window only. Request duration and PID roles must be interpreted with provider metadata. No claim that all UIA traffic is slow.'}
if __name__=='__main__':
 result=summarize(sys.argv[1],int(sys.argv[2]));Path(sys.argv[3]).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8');print('target',result['target_pid'],'events',sum(result['emitters'].values()),'methods',len(result['counts']))
