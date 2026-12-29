using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading.Tasks;

namespace VidCoderCommon;

public static class CommonUtilities
{
	public static readonly string FileWatcherPipeName = "VidCoderAPlusLabFileWatcher." + Environment.UserName;

	private const string AppDataFolderName = "VidCoderWorkbench";
    public static string HostRoot => Environment.GetEnvironmentVariable("WORKBENCH_HOST_ROOT") ?? throw new InvalidOperationException("WORKBENCH_HOST_ROOT required");
    public static string AutomationPipeName => "VidCoderWorkbench." + Environment.GetEnvironmentVariable("WORKBENCH_HOST_KEY");

	public static bool Beta
	{
		get
		{
#if BETA
			return true;
#else
			return false;
#endif
		}
	}

	public static bool DebugMode
	{
		get
		{
#if DEBUG
			return true;
#else
			return false;
#endif
		}
	}

	public static string VelopackAppId => Beta ? "VidCoder.Beta" : "VidCoder.Stable";

	public static string LocalAppFolder
	{
		get
		{
			return Path.Combine(
				Path.Combine(HostRoot, "local"),
				VelopackAppId);
		}
	}

	public static string AppFolder => GetAppFolder(Beta);

	public static string GetAppFolder(bool beta)
	{
		string folder = Path.Combine(Path.Combine(HostRoot, "roaming"), AppDataFolderName);

		if (beta)
		{
			folder += "-Beta";
		}

		return folder;
	}

	public static string LogsFolder
	{
		get
		{
			string logFolder = Path.Combine(AppFolder, "Logs");
			if (!Directory.Exists(logFolder))
			{
				Directory.CreateDirectory(logFolder);
			}

			return logFolder;
		}
	}

	public static string ProgramPath => Assembly.GetExecutingAssembly().Location;

	public static string ProgramFolder => Path.GetDirectoryName(ProgramPath);
}
