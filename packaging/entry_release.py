import sys
if '--create-shortcut' in sys.argv:
    from video_workbench.shortcut import main as create_shortcut
    raise SystemExit(create_shortcut())
from video_workbench.__main__ import main
sys.argv.extend(['--channel','release'])
raise SystemExit(main())
