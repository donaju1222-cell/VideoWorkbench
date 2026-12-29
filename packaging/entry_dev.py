import sys
from video_workbench.__main__ import main
sys.argv.extend(['--channel','dev'])
raise SystemExit(main())
