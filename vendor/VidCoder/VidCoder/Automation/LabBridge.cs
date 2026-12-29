using System;
using HandBrake.Interop.Interop;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Microsoft.AnyContainer;
using VidCoder.Services;
using VidCoder.ViewModel;
using VidCoder.Model;
using VidCoderCommon;
using VidCoderCommon.Model;

namespace VidCoder.Automation;
// Durable external identities and event projections. ProcessingService is the only executor.
public static class LabBridge
{
    public sealed class Request {
        public string Op { get; set; }
        public string Id { get; set; }
        public string Source { get; set; }
        public string Destination { get; set; }
        public string Preset { get; set; } = "Fast 1080p30";
        public double? Start { get; set; }
        public double? End { get; set; }
        public VCProfile Profile { get; set; }
        public Picker Picker { get; set; }
    }
    public sealed class Ticket {
        public Request Request { get; set; }
        public DateTime CreatedUtc { get; set; } = DateTime.UtcNow;
        public string Terminal { get; set; }
        public string Error { get; set; }
        public bool CancelRequested { get; set; }
        public EncodeResult Result { get; set; }
        [System.Text.Json.Serialization.JsonIgnore] public EncodeJobViewModel Job { get; set; }
    }
    private static Dictionary<string, Ticket> Tickets = new();
    private static ProcessingService Service;
    private static string Store => Path.Combine(CommonUtilities.HostRoot,"requests.json");
    private static void Save() {
        var temp=Store+".new";
        File.WriteAllText(temp,JsonSerializer.Serialize(Tickets)); File.Move(temp,Store,true);
    }
    public static void Initialize() {
        if(Service != null)return;
        Directory.CreateDirectory(CommonUtilities.HostRoot);
        Service=StaticResolver.Resolve<ProcessingService>();
        if(File.Exists(Store)) Tickets=JsonSerializer.Deserialize<Dictionary<string,Ticket>>(File.ReadAllText(Store));
        foreach(var t in Tickets.Values.Where(t=>t.Terminal==null)) {
            t.Job=Service.EncodeQueue.Items.FirstOrDefault(j=>j.Job.FinalOutputPath==t.Request.Destination);
            // Restart does not silently replay an incomplete request or a possibly published output.
            t.Terminal="Interrupted"; t.Error="Host restarted; explicit new task required after checking private output.";
            if(t.Job!=null && !t.Job.Encoding) Service.RemoveQueueJob(t.Job);
        }
        Save();
        Service.JobQueued += (_,e)=> {
            var t=Tickets.Values.FirstOrDefault(t=>t.Job==null && t.Terminal==null && t.Request.Destination==e.Value.Job.FinalOutputPath);
            if(t==null)return;
            t.Job=e.Value;Save();
            if(t.CancelRequested) DispatchUtilities.BeginInvoke(()=>Cancel(t));
        };
        Service.JobCompleted += (_,e)=> DispatchUtilities.BeginInvoke(()=> {
            var t=Tickets.Values.FirstOrDefault(t=>t.Job==e.JobViewModel);if(t==null)return;
            t.Result=Service.CompletedJobsBindable.FirstOrDefault(x=>x.Job==t.Job)?.EncodeResult;
            t.Terminal=t.CancelRequested || e.ResultStatus==null ? "Canceled" : e.ResultStatus.ToString();
            if(t.Terminal=="Failed")t.Error="Native encode failed; see log: "+t.Result?.LogPath;
            if(t.Terminal=="Canceled" && Service.EncodeQueue.Items.Contains(t.Job) && !t.Job.Encoding)Service.RemoveQueueJob(t.Job);
            Save();
        });
        Service.JobRemovedFromQueue += (_,e)=> {
            foreach(var t in Tickets.Values.Where(t=>t.Job==e.Value && t.Terminal==null))t.Terminal="Canceled";
            Save();
        };
        StaticResolver.Resolve<QueueAdderService>().ScanFailed += (_,e)=> DispatchUtilities.BeginInvoke(()=> {
            foreach(var t in Tickets.Values.Where(t=>t.Job==null && t.Terminal==null && t.Request.Source==e.Value)) {
                t.Terminal=t.CancelRequested?"Canceled":"Failed";t.Error="Native scan failed: "+e.Value;
            }Save();
        });
        Service.JobQueueSkipped += (_,e)=> {
            foreach(var t in Tickets.Values.Where(t=>t.Job==null && t.Terminal==null && t.Request.Source==e.Value)) {
                t.Terminal=t.CancelRequested?"Canceled":"Failed";t.Error="Native picker skipped source";
            }Save();
        };
    }
    private static void Cancel(Ticket t) {
        if(t.Terminal!=null)return;
        t.CancelRequested=true;Save();
        // During scanning retain cancel intent; original queue admission then immediately cancels the native job.
        if(t.Job==null)return;
        if(t.Job.Encoding)Service.StopJobs(new[]{t.Job},false);
        else Service.RemoveQueueJob(t.Job);
    }
    private static string SafeResponse(string path) {
        var root=Path.GetFullPath(Path.Combine(CommonUtilities.HostRoot,"ipc"))+Path.DirectorySeparatorChar;
        path=Path.GetFullPath(path);if(!path.StartsWith(root,StringComparison.OrdinalIgnoreCase))throw new ArgumentException("Response outside private IPC directory");return path;
    }
    public static void Execute(string json,string responsePath) {
        responsePath=SafeResponse(responsePath);object result;
        try {
            Initialize();var q=JsonSerializer.Deserialize<Request>(json);
            if(q.Op=="catalog") {
                var presets=StaticResolver.Resolve<PresetsService>().AllPresets;
                result=new { presets=presets.Select(p=>new {name=p.DisplayName,profile=p.Preset.EncodingProfile}).ToArray(), nativeConcurrency=Config.MaxSimultaneousEncodes, encoders=HandBrakeEncoderHelpers.VideoEncoders.Where(e=>e.ShortName=="x264" || e.ShortName=="x265" || e.ShortName=="vce_h264" || e.ShortName=="vce_h265").Select(e=>new {name=e.ShortName,display=e.DisplayName,presets=e.Presets,quality=HandBrakeEncoderHelpers.GetVideoQualityLimits(e),qualityName=HandBrakeEncoderHelpers.GetVideoQualityRateControlName(e.ShortName),multipass=HandBrakeEncoderHelpers.VideoEncoderSupportsMultiPass(e.Id,false)}).ToArray(), version="VidCoder 1ea56a2 + Workbench taskflow-v2" };
            } else if(q.Op=="shutdown") {
                if(Service.EncodingJobs.Any(j=>j.Encoding) || Service.EncodeQueue.Items.Any() || StaticResolver.Resolve<QueueAdderService>().IsScanning)throw new InvalidOperationException("Native tasks still active");
                Save();result=new{shutdown=true};DispatchUtilities.BeginInvoke(()=>System.Windows.Application.Current.Shutdown());
            } else {
                if(q.Op=="submit") {
                    if(string.IsNullOrWhiteSpace(q.Id))throw new ArgumentException("ID required");
                    if(Tickets.TryGetValue(q.Id,out var old)) {
                        if(JsonSerializer.Serialize(old.Request)!=JsonSerializer.Serialize(q))throw new ArgumentException("ID already bound to another request");
                    } else {
                        q.Source=Path.GetFullPath(q.Source);q.Destination=Path.GetFullPath(q.Destination);
                        if(!File.Exists(q.Source)||File.Exists(q.Destination)||q.Source==q.Destination)throw new ArgumentException("Unsafe or missing source/output");
                        if(!Path.GetFileName(Path.GetDirectoryName(q.Destination)).StartsWith(".workbench-"))throw new ArgumentException("Private staging directory required");
                        if(Tickets.Values.Any(t=>t.Request.Destination==q.Destination))throw new ArgumentException("Output already reserved");
                        q.Picker ??= new Picker();q.Picker.SourceFileRemoval=SourceFileRemoval.Disabled;
                        q.Picker.AutoEncodeOnScan=false;
                        var t=new Ticket{Request=q};Tickets.Add(q.Id,t);Save();
                        try {if(q.Profile!=null && !HandBrakeEncoderHelpers.VideoEncoders.Any(e=>e.ShortName==q.Profile.VideoEncoder))throw new InvalidOperationException("Requested encoder not available; no CPU fallback");Service.QueueAndStartFromNames(q.Source,q.Destination,q.Preset,null,q.Start,q.End,null,q.Profile,q.Picker);}
                        catch(Exception ex){t.Terminal="Failed";t.Error=ex.ToString();Save();}
                    }
                }
                if(!Tickets.TryGetValue(q.Id,out var ticket))throw new ArgumentException("Unknown durable task ID; not resubmitted");
                if(q.Op=="cancel")Cancel(ticket);
                var job=ticket.Job;
                if(q.Op=="query" && ticket.Terminal==null && !ticket.CancelRequested && job!=null && !job.Encoding && !Service.Paused && !Service.EncodingJobs.Any(j=>j.Encoding))Service.ContinueExternalQueue();
                if(q.Op=="query" && ticket.Terminal==null && job==null && !Service.EncodingJobs.Any(j=>j.Encoding) && !StaticResolver.Resolve<QueueAdderService>().IsScanning && !Service.EncodeQueue.Items.Any() && DateTime.UtcNow-ticket.CreatedUtc>TimeSpan.FromSeconds(30)) {
                    ticket.Terminal="Uncertain";ticket.Error="Native queue idle but external task identity has no matching job. Preserve outputs and inspect logs; not marked canceled.";Save();
                }
                result=new {id=q.Id,state=ticket.Terminal ?? (ticket.CancelRequested?"CancelPending":job==null?"Scanning":job.Encoding?(Service.Paused?"Paused":"Encoding"):"Queued"),
                    progress=job==null?(double?)null:Math.Clamp(job.PercentComplete,0,100), elapsedSeconds=job?.EncodeTime.TotalSeconds,
                    output=job?.Job.FinalOutputPath ?? ticket.Request.Destination, error=ticket.Error,nativeResult=ticket.Result,
                    nativeEncoding=Service.Encoding,nativePaused=Service.Paused,activeJobs=Service.EncodingJobs.Count(),rangeStart=job?.Job.SecondsStart,rangeEnd=job?.Job.SecondsEnd,hostPid=Environment.ProcessId};
            }
        }catch(Exception ex){result=new{error=ex.ToString()};}
        File.WriteAllText(responsePath,JsonSerializer.Serialize(result));
    }
}

