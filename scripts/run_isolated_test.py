"""Bounded Windows-only runner for isolated tests, never production launches.

Usage: python -B scripts/run_isolated_test.py --timeout 120 test-output/.../check_gui.py
The test and all descendants belong to a private kill-on-close Windows Job.
No process-name sweeps, project cleanup, database access, or media deletion.
"""
import argparse, os, subprocess, sys, shutil
from pathlib import Path
import win32api, win32con, win32event, win32job, win32process


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout',type=float,default=120)
    parser.add_argument('--min-free-gib',type=float,default=0,help='Required free space for a large experiment')
    parser.add_argument('script');parser.add_argument('args',nargs=argparse.REMAINDER)
    opts=parser.parse_args();root=Path(__file__).resolve().parents[1]
    if opts.min_free_gib<0:parser.error('min-free-gib must not be negative')
    if shutil.disk_usage(root).free < opts.min_free_gib*1024**3:parser.error('Insufficient free space for this experiment')
    script=Path(opts.script).resolve()
    if not script.is_relative_to(root/'test-output') or script.suffix!='.py' or not script.is_file():
        parser.error('Only an existing isolated test-output Python script is allowed')
    if opts.timeout<=0:parser.error('timeout must be positive')
    job=win32job.CreateJobObject(None,'');process=thread=None
    try:
        limits=win32job.QueryInformationJobObject(job,win32job.JobObjectExtendedLimitInformation)
        limits['BasicLimitInformation']['LimitFlags']|=win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job,win32job.JobObjectExtendedLimitInformation,limits)
        env=os.environ.copy();env['VWB_ISOLATED_TEST_GUARD']='1'
        command=subprocess.list2cmdline([sys.executable,'-B',str(script),*opts.args])
        process,thread,pid,_=win32process.CreateProcess(sys.executable,command,None,None,False,win32con.CREATE_SUSPENDED,env,str(root),win32process.STARTUPINFO())
        # Assign BEFORE first instruction: even very fast grandchildren inherit the Job.
        try:win32job.AssignProcessToJobObject(job,process)
        except Exception:
            win32process.TerminateProcess(process,125);raise
        win32process.ResumeThread(thread)
        status=win32event.WaitForSingleObject(process,round(opts.timeout*1000))
        if status==win32event.WAIT_TIMEOUT:
            # Only this isolated Job; no force-close of unrelated Codex/GUI sessions.
            import psutil,win32gui
            try:owned={pid,*[p.pid for p in psutil.Process(pid).children(recursive=True)]}
            except psutil.NoSuchProcess:owned={pid}
            def request_close(hwnd,_):
                if win32process.GetWindowThreadProcessId(hwnd)[1] in owned:
                    win32gui.PostMessage(hwnd,win32con.WM_CLOSE,0,0)
            win32gui.EnumWindows(request_close,None)
            if win32event.WaitForSingleObject(process,3000)==win32event.WAIT_TIMEOUT:
                print('Isolated test timed out; closing its private Job.',file=sys.stderr)
            return 124
        return win32process.GetExitCodeProcess(process)
    finally:
        # Normal, exception, timeout, and runner death all close the non-inherited
        # Job handle. Windows ends any remaining processes from this test only.
        if thread:win32api.CloseHandle(thread)
        win32api.CloseHandle(job)
        if process:win32api.CloseHandle(process)

if __name__=='__main__':raise SystemExit(main())

