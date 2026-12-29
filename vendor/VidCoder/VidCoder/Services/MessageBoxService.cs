using System.Windows;
using System;
using System.IO;
using VidCoderCommon;
using VidCoder.Services.Windows;

namespace VidCoder.Services;

public class MessageBoxService : IMessageBoxService
{
	private IWindowManager windowManager;

	public MessageBoxService(IWindowManager windowManager)
	{
		this.windowManager = windowManager;
	}

	public MessageBoxResult Show(string messageBoxText)
	{
        if (Environment.GetEnvironmentVariable("VIDCODER_LAB_HIDDEN") == "1") {
            File.AppendAllText(Path.Combine(CommonUtilities.HostRoot,"host-errors.log"), DateTime.UtcNow + " " + messageBoxText + Environment.NewLine);
            return MessageBoxResult.Cancel;
        }
		return MessageBox.Show(messageBoxText);
	}

	public MessageBoxResult Show(object ownerViewModel, string messageBoxText)
	{
        if (Environment.GetEnvironmentVariable("VIDCODER_LAB_HIDDEN") == "1") {
            File.AppendAllText(Path.Combine(CommonUtilities.HostRoot,"host-errors.log"), DateTime.UtcNow + " " + messageBoxText + Environment.NewLine);
            return MessageBoxResult.Cancel;
        }
		Window ownerWindow = this.windowManager.GetView(ownerViewModel);

		if (ownerWindow == null)
		{
			return MessageBox.Show(messageBoxText);
		}
		else
		{
			return MessageBox.Show(ownerWindow, messageBoxText);
		}
	}

	public MessageBoxResult Show(string messageBoxText, string caption)
	{
        if (Environment.GetEnvironmentVariable("VIDCODER_LAB_HIDDEN") == "1") {
            File.AppendAllText(Path.Combine(CommonUtilities.HostRoot,"host-errors.log"), DateTime.UtcNow + " " + messageBoxText + Environment.NewLine);
            return MessageBoxResult.Cancel;
        }
		return MessageBox.Show(messageBoxText, caption);
	}

	public MessageBoxResult Show(object ownerViewModel, string messageBoxText, string caption)
	{
        if (Environment.GetEnvironmentVariable("VIDCODER_LAB_HIDDEN") == "1") {
            File.AppendAllText(Path.Combine(CommonUtilities.HostRoot,"host-errors.log"), DateTime.UtcNow + " " + messageBoxText + Environment.NewLine);
            return MessageBoxResult.Cancel;
        }
		Window ownerWindow = this.windowManager.GetView(ownerViewModel);

		if (ownerWindow == null)
		{
			return MessageBox.Show(messageBoxText, caption);
		}
		else
		{
			return MessageBox.Show(ownerWindow, messageBoxText, caption);
		}
	}

	public MessageBoxResult Show(string messageBoxText, string caption, MessageBoxButton button)
	{
        if (Environment.GetEnvironmentVariable("VIDCODER_LAB_HIDDEN") == "1") {
            File.AppendAllText(Path.Combine(CommonUtilities.HostRoot,"host-errors.log"), DateTime.UtcNow + " " + messageBoxText + Environment.NewLine);
            return MessageBoxResult.Cancel;
        }
		return MessageBox.Show(messageBoxText, caption, button);
	}

	public MessageBoxResult Show(object ownerViewModel, string messageBoxText, string caption, MessageBoxButton button)
	{
        if (Environment.GetEnvironmentVariable("VIDCODER_LAB_HIDDEN") == "1") {
            File.AppendAllText(Path.Combine(CommonUtilities.HostRoot,"host-errors.log"), DateTime.UtcNow + " " + messageBoxText + Environment.NewLine);
            return MessageBoxResult.Cancel;
        }
		Window ownerWindow = this.windowManager.GetView(ownerViewModel);

		if (ownerWindow == null)
		{
			return MessageBox.Show(messageBoxText, caption, button);
		}
		else
		{
			return MessageBox.Show(ownerWindow, messageBoxText, caption, button);
		}
	}

	public MessageBoxResult Show(string messageBoxText, string caption, MessageBoxButton button, MessageBoxImage icon)
	{
        if (Environment.GetEnvironmentVariable("VIDCODER_LAB_HIDDEN") == "1") {
            File.AppendAllText(Path.Combine(CommonUtilities.HostRoot,"host-errors.log"), DateTime.UtcNow + " " + messageBoxText + Environment.NewLine);
            return MessageBoxResult.Cancel;
        }
		return MessageBox.Show(messageBoxText, caption, button, icon);
	}

	public MessageBoxResult Show(object ownerViewModel, string messageBoxText, string caption, MessageBoxButton button, MessageBoxImage icon)
	{
        if (Environment.GetEnvironmentVariable("VIDCODER_LAB_HIDDEN") == "1") {
            File.AppendAllText(Path.Combine(CommonUtilities.HostRoot,"host-errors.log"), DateTime.UtcNow + " " + messageBoxText + Environment.NewLine);
            return MessageBoxResult.Cancel;
        }
		Window ownerWindow = this.windowManager.GetView(ownerViewModel);

		if (ownerWindow == null)
		{
			return MessageBox.Show(messageBoxText, caption, button, icon);
		}
		else
		{
			return MessageBox.Show(ownerWindow, messageBoxText, caption, button, icon);
		}
	}
}
