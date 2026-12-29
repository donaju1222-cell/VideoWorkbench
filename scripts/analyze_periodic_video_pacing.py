"""Anonymous delivery time-series analysis. Callback pacing is not displayed FPS.
Thresholds detect candidate intervals, not a diagnosis or human visual verdict.
"""
import collections,json,math,statistics,sys
from fractions import Fraction
from pathlib import Path

def percentile(values,q):
 values=sorted(values)
 return values[int((len(values)-1)*q)] if values else None

def runs(bins,predicate,minimum=3):
 result=[];current=[]
 for row in bins:
  if predicate(row):current.append(row['second'])
  else:
   if len(current)>=minimum:result.append([current[0],current[-1]+1])
   current=[]
 if len(current)>=minimum:result.append([current[0],current[-1]+1])
 return result

def analyze_phase(phase):
 fps=float(Fraction(phase['fps']));frames=phase['frames'];elapsed=phase['elapsed_s'];by=collections.defaultdict(list);heart=collections.defaultdict(list);update=collections.Counter(int(x) for x in phase.get('updates',[]))
 deltas=collections.defaultdict(list);pts_deltas=collections.defaultdict(list);groups=collections.Counter()
 for i,x in enumerate(frames):
  by[int(x[0])].append(x)
  if i==0 or x[0]-frames[i-1][0]>=.25/fps:groups[int(x[0])]+=1
 for a,b in zip(frames,frames[1:]):
  deltas[int(b[0])].append((b[0]-a[0])*1000);pts_deltas[int(b[0])].append((b[1]-a[1])/1000)
 for h in phase['heartbeat']:heart[int(h[0])].append(h)
 bins=[]
 for k in range(1,int(elapsed)):
  f=by[k];h=heart[k];bins.append({'second':k,'callbacks':len(f),'callback_groups':groups[k],'delivery_slots':len(set(int(x[0]*fps) for x in f)),'pts_first_us':f[0][1] if f else None,'pts_last_us':f[-1][1] if f else None,'pts_step_p50_max_ms':[percentile(pts_deltas[k],.5),max(pts_deltas[k],default=0)],'callback_gap_p95_max_ms':[percentile(deltas[k],.95),max(deltas[k],default=0)],'gui_max_ms':max((x[1] for x in h),default=None),'gui_cpu_s':sum(x[2] for x in h),'update_requests':update[k]})
 low=lambda x:x['callbacks']<fps*.65
 irregular=lambda x:x['callback_groups']<fps*.7
 healthy=lambda x:x['gui_max_ms'] is not None and x['gui_max_ms']<100
 windows_valid=bool(phase.get('updates'))
 positions=[x for x in phase['events'] if x[1]=='position'];runtime_ops=[x for x in phase['events'] if x[1] in ('source_changed','video_output_changed','error')]
 return {'alias':phase['alias'],'mode':phase['mode'],'fixed_size':phase['fixed'],'action':phase['action'],'start_position_ms':phase['position_ms'],'duration_s':elapsed,'fps_reference':fps,'frames':len(frames),'gui_max_ms':max((x[1] for x in phase['heartbeat']),default=0),'gui_cpu_s':phase['main_cpu_s'],'callback_gap_p50_p95_max_ms':[percentile([z for x in deltas.values() for z in x],.5),percentile([z for x in deltas.values() for z in x],.95),max((z for x in deltas.values() for z in x),default=0)],'consecutive_low_callback_intervals':runs(bins,low),'low_callback_gui_healthy_intervals':runs(bins,lambda x:low(x) and healthy(x)),'irregular_delivery_intervals':runs(bins,irregular),'irregular_delivery_gui_healthy_intervals':runs(bins,lambda x:irregular(x) and healthy(x)),'window_update_data_valid':windows_valid,'window_update_deficit_intervals':runs(bins,lambda x:windows_valid and x['update_requests']<fps*.65 and x['callbacks']>=fps*.8 and healthy(x)),'video_window_event_types':phase.get('window_event_types',{}),'geometry_events':[x for x in phase['events'] if x[1]=='surface_or_geometry'],'runtime_output_or_error_events':runtime_ops,'position_start_end':[positions[0][2],positions[-1][2]] if positions else None,'initial':phase['initial'],'final':phase['final'],'source_correct':phase['source_correct'] and phase['source_unchanged'],'seconds':bins,'interpretation':'Three consecutive whole-second candidate bins; callbacks below 65% nominal or callback groups below 70% (adjacent callbacks <0.25 nominal interval grouped). GUI healthy <100ms heartbeat max. Groups are a callback burstiness metric, not presented frames; wall-grid slots retained for diagnostics only because quantization can alias regular jitter. Ignore startup/partial final bins; VFR needs PTS interpretation.'}

if __name__=='__main__':
 source=Path(sys.argv[1]);data=json.loads(source.read_text(encoding='utf8'));out={'pid':data['pid'],'baseline':data['baseline'],'screens':data['screens'],'phases':[analyze_phase(p) for p in data['phases']]};Path(sys.argv[2]).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
 for p in out['phases']:print(p['alias'],p['mode'],'healthy low',p['low_callback_gui_healthy_intervals'],'all low',p['consecutive_low_callback_intervals'],'irregular',p['irregular_delivery_intervals'])
