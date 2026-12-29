# Build dependencies

Use Python 3.11 on Windows x64. Install packaging/requirements-release-lock.txt in a virtual environment. Download the matching runtime ZIP from the same release; then run `python scripts/restore_dependencies.py --bundle <runtime.zip>`. This restores exact native inputs without a private historical archive. The public development tools use the same FFmpeg as the release.

To rebuild modified VidCoder, use vendor/VidCoder sources and its GPL license, the .NET SDK required by its target, Directory.Packages.props, and the corresponding HandBrake source/build materials. Runtime restoration and rebuilding every upstream binary are distinct operations.
