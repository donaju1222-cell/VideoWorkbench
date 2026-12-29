import importlib.util,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('pacing',Path(__file__).resolve().parents[1]/'scripts/analyze_periodic_video_pacing.py');pacing=importlib.util.module_from_spec(spec);spec.loader.exec_module(pacing)
def phase(frames,hb):return dict(fps='30/1',frames=frames,heartbeat=hb,updates=[],events=[],elapsed_s=15.,alias='anonymous',mode='list',fixed=False,action='play',position_ms=0,main_cpu_s=1.,initial={},final={},source_correct=True,source_unchanged=True)
class PacingTests(unittest.TestCase):
 def test_continuous_delivery_drop_with_responsive_gui(self):
  frames=[]
  for k in range(15):
   rate=8 if 5<=k<10 else 30
   frames.extend([[k+i/rate,int((k+i/rate)*1e6),0] for i in range(rate)])
  hb=[[i/50,20,.001] for i in range(750)]
  self.assertEqual(pacing.analyze_phase(phase(frames,hb))['low_callback_gui_healthy_intervals'],[[5,10]])
 def test_queued_burst_is_not_proof_of_responsive_gui_low_fps(self):
  frames=[[i/30 if not 5<=i/30<6 else 6.,int(i/30*1e6),0] for i in range(450)]
  hb=[[i/50,20,.001] for i in range(750) if not 5<=i/50<6];hb.append([6.,1020.,.8])
  r=pacing.analyze_phase(phase(frames,hb));self.assertEqual(r['low_callback_gui_healthy_intervals'],[]);self.assertEqual(r['consecutive_low_callback_intervals'],[])
 def test_steady_delivery_no_fabricated_cycle(self):
  frames=[[i/30,int(i/30*1e6),0] for i in range(450)];hb=[[i/50,20,.001] for i in range(750)]
  r=pacing.analyze_phase(phase(frames,hb));self.assertEqual(r['consecutive_low_callback_intervals'],[]);self.assertFalse(r['window_update_data_valid']);self.assertEqual(r['window_update_deficit_intervals'],[])
 def test_wall_grid_boundary_jitter_is_not_low_pacing(self):
  frames=[[i/30+(.0003 if i%2==0 else -.0003),int(i/30*1e6),0] for i in range(450)]
  hb=[[i/50,20,.001] for i in range(750)]
  self.assertEqual(pacing.analyze_phase(phase(frames,hb))['irregular_delivery_intervals'],[])
if __name__=='__main__':unittest.main()
