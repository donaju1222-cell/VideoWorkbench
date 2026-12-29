"""Prevent old PyInstaller hooks from shadowing the Windows ICU API."""
from pathlib import Path
import sys
import pefile

def fix(directory: Path) -> None:
    internal=directory/'_internal'
    core=internal/'PySide6'/'Qt6Core.dll'
    if not core.exists():
        raise RuntimeError('Qt6Core.dll missing from build')
    pe=pefile.PE(str(core),fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
    uses_windows_icu=any(entry.dll.lower()==b'icuuc.dll' and any(i.name==b'ucnv_open' for i in entry.imports) for entry in pe.DIRECTORY_ENTRY_IMPORT)
    pe.close()
    # Unsuffixed imports address the OS ICU API. A suffixed third-party ICU
    # accidentally collected from PATH must not override that OS dependency.
    if uses_windows_icu:
        (internal/'icuuc.dll').unlink(missing_ok=True)
        print('Windows ICU API: removed bundled override')

if __name__=='__main__':fix(Path(sys.argv[1]).resolve())
