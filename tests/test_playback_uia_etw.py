"""Private diagnostic parser tests; no Windows/UI/media side effects."""
import importlib.util,json,tempfile,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('uia_diagnostic',Path(__file__).resolve().parents[1]/'scripts/summarize_playback_uia_etw.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
class UiaEtwParserTests(unittest.TestCase):
 def test_client_emitter_is_distinct_from_payload_target(self):
  xml='''<Events xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><Event><System><EventID>509</EventID><Execution ProcessID="101"/><TimeCreated SystemTime="2026-11-17T00:00:00+00:00"/></System><EventData><Data Name="ProcessId"> 202</Data><Data Name="MethodName">UiaNode_BulkFetch</Data><Data Name="InstanceId">7</Data></EventData></Event><Event><System><EventID>510</EventID><Execution ProcessID="101"/><TimeCreated SystemTime="2026-11-17T00:00:01+00:00"/></System><EventData><Data Name="ProcessId">202</Data><Data Name="InstanceId">7</Data><Data Name="MethodName">UiaNode_BulkFetch</Data></EventData></Event><Event><System><EventID>509</EventID><Execution ProcessID="202"/></System><EventData><Data Name="ProcessId">303</Data></EventData></Event><Event><System><EventID>517</EventID><Execution ProcessID="202"/></System><EventData><Data Name="MethodName">Navigate</Data></EventData></Event></Events>'''
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'events.xml';p.write_text(xml,encoding='utf8');r=mod.summarize(p,202)
  self.assertEqual(len(r['calls']),3);self.assertEqual(r['calls'][0]['emitter_pid'],101);self.assertEqual(r['calls'][0]['target_pid'],202)
  self.assertEqual(r['counts'][0]['count'],1);self.assertEqual(r['paired_client_calls'][0]['elapsed_s'],1.0)
 def test_other_process_provider_is_not_attributed_to_target(self):
  xml='''<Events xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><Event><System><EventID>517</EventID><Execution ProcessID="999"/></System><EventData><Data Name="MethodName">Navigate</Data></EventData></Event></Events>'''
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'events.xml';p.write_text(xml,encoding='utf8');r=mod.summarize(p,202)
  self.assertEqual(r['calls'],[])
if __name__=='__main__':unittest.main()
