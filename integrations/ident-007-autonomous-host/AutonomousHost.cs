// IDENT-007 autonomous executable. Uses the existing fixed-layout sender and
// protected first-seed handoff. No SQL or HTTP is performed by admin modes.
using System.Security;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Data.SqlClient;

internal static class AutonomousHost
{
    private static string IdentityPath=>Path.Combine(PrivateStore.Root,"ident007.identity.json");
    private static string ActivationPath=>Path.Combine(PrivateStore.Root,"ident007.delivery");
    private static string BootstrapStatusPath=>Path.Combine(PrivateStore.State,"bootstrap-status.txt");
    private static bool Exists(string p)=>File.Exists(p)||Directory.Exists(p);
    private static HistoricalSqlExecutor.Identity ReadIdentity()
    {
        byte[] raw=PrivateStore.Read(IdentityPath,1024,false);
        using var doc=Guard.Parse(raw,1024);
        var d=Guard.Object(doc.RootElement,"organization_id","source_id","stream_id","source_timezone");
        var id=new HistoricalSqlExecutor.Identity(Guard.Text(d,"organization_id"),Guard.Text(d,"source_id"),
            Guard.Text(d,"stream_id"),Guard.Text(d,"source_timezone"));
        id.Validate();return id;
    }
    private static byte[] IdentityBytes(HistoricalSqlExecutor.Identity id)=>JsonSerializer.SerializeToUtf8Bytes(new{
        organization_id=id.Organization,source_id=id.Source,stream_id=id.Stream,source_timezone=id.ZoneName});
    private static HistoricalSqlExecutor.Identity ProposedIdentity(byte[] template)
    {
        using var doc=Guard.Parse(template,8192);
        return new HistoricalSqlExecutor.Identity(
            Guard.Uuid(doc.RootElement.GetProperty("organization_id").GetString()??""),
            Guid.NewGuid().ToString("D"),Guid.NewGuid().ToString("D"),
            doc.RootElement.GetProperty("source_timezone").GetString()??"");
    }
    private static Settings ValidateInputs(HistoricalSqlExecutor.Identity id,byte[] template,byte[] pin)
    {
        id.Validate();
        var stub=JsonSerializer.SerializeToUtf8Bytes(new{source_id=id.Source,stream_id=id.Stream});
        var cfg=Settings.Read(Provision.MakeConfig(template,stub,Enumerable.Repeat((byte)'0',64).ToArray()));
        HistoryQueueBridge.RequireIdentity(id,cfg);
        Provision.VerifyPin(pin,cfg);
#if IDENT007_AUTONOMOUS_LAB
        AutonomousLab.RequireSynthetic(cfg);
#endif
        return cfg;
    }
    private static void Status(string code,bool admin=false)
    {
        PrivateStore.AssertAcl(new DirectoryInfo(PrivateStore.State),true);
        Guard.Require(Regex.IsMatch(code,@"\A[A-Z0-9_]{1,80}\z"),"BOOTSTRAP_STATUS_FORMAT");
        if(Exists(BootstrapStatusPath))_=PrivateStore.Read(BootstrapStatusPath,128,true);
        PrivateStore.Publish(BootstrapStatusPath,Encoding.ASCII.GetBytes(code),replace:true,adminOwner:admin);
    }
    private static string StatusCode()
    {
        if(!Exists(BootstrapStatusPath))return "NOT_STARTED";
        string code=Encoding.ASCII.GetString(PrivateStore.Read(BootstrapStatusPath,128,true));
        Guard.Require(Regex.IsMatch(code,@"\A[A-Z0-9_]{1,80}\z"),"BOOTSTRAP_STATUS_FORMAT");
        return code;
    }
    // The old field/file name is kept only for the existing immutable DPAPI format.
    // A fresh user supplies no certificate and no certificate fingerprint.
    private static (byte[] Template,byte[] Metadata) FreshInputs(string path)
    {
        byte[] raw=PrivateStore.ReadInput(path,8192);
        using var doc=Guard.Parse(raw,8192);
        var keys=new[]{"organization_id","source_timezone","sql_host","sql_port","sql_database","sql_user",
            "https_origin","interval_minutes","lookback_days","max_history_bytes","min_free_bytes"};
        var d=Guard.Object(doc.RootElement,doc.RootElement.TryGetProperty("certificate_sha256",out _)?
            keys.Append("certificate_sha256").ToArray():keys);
        byte[] marker=Encoding.ASCII.GetBytes("IDENT-007 SQL ENCRYPTED WITHOUT CERTIFICATE PIN v1");
        d["certificate_sha256"]=JsonSerializer.SerializeToElement(Guard.Hash(marker));
        return (JsonSerializer.SerializeToUtf8Bytes(d),marker);
    }
    private static void Resume()
    {
        PrivateStore.AssertAdmin();Provision.LayoutBefore();
        Guard.Require(!Exists(ActivationPath),"DELIVERY_ALREADY_AUTHORIZED");
        Guard.Require(ProtectedBootstrap.ResumePrepared(ReadIdentity()),"BOOTSTRAP_REQUEST_MISSING");
        Status("READY_TO_COLLECT",true);Console.WriteLine("BOOTSTRAP=REQUEST_REUSED");
    }
    private static void Begin(string templatePath)
    {
        var input=FreshInputs(templatePath);
        BeginCore(input.Template,input.Metadata);
    }
    private static void BeginCore(byte[] template,byte[] pin)
    {
        PrivateStore.AssertAdmin();Provision.LayoutBefore();
        Guard.Require(!Exists(ActivationPath),"DELIVERY_ALREADY_AUTHORIZED");
        bool hasIdentity=Exists(IdentityPath);
        Guard.Require(hasIdentity||!Exists(Path.Combine(PrivateStore.Root,"ident00705-handoff")),"BOOTSTRAP_IDENTITY_MISSING");
        var id=hasIdentity?ReadIdentity():ProposedIdentity(template);
        _=ValidateInputs(id,template,pin);
        if(ProtectedBootstrap.ResumePrepared(id,template,pin))
        {
            Status("READY_TO_COLLECT",true);Console.WriteLine("BOOTSTRAP=REQUEST_REUSED");return;
        }
#if IDENT007_AUTONOMOUS_LAB
        using var pw=AutonomousLab.Password();
#else
        Console.Error.WriteLine("SQL password (local, hidden input):");
        using var pw=Dpapi.ConsoleSecret();
#endif
        if(!hasIdentity)PrivateStore.Publish(IdentityPath,IdentityBytes(id),adminOwner:true);
        ProtectedBootstrap.Begin(id,template,pin,pw);
        Status("READY_TO_COLLECT",true);Console.WriteLine("BOOTSTRAP=REQUEST_PREPARED");
    }
    private static Settings VerifyActivation(HistoricalSqlExecutor.Identity id)
    {
        PrivateStore.VerifyLayout();
        var raw=PrivateStore.Read(PrivateStore.ConfigPath,8192,false);
        var cfg=Settings.Read(raw);HistoryQueueBridge.RequireIdentity(id,cfg);
        byte[] marker=PrivateStore.Read(ActivationPath,32,false);
        Guard.Require(marker.Length==32&&CryptographicOperations.FixedTimeEquals(marker,SHA256.HashData(raw)),
            "DELIVERY_CONFIG_MISMATCH");
#if IDENT007_AUTONOMOUS_LAB
        AutonomousLab.RequireSynthetic(cfg);
#endif
        return cfg;
    }
    private static void Complete()
    {
        PrivateStore.AssertAdmin();PrivateStore.VerifyDirectoryLayout();
        Guard.Require(!Exists(ActivationPath),"DELIVERY_ALREADY_AUTHORIZED");
        var id=ReadIdentity();
        string result=ProtectedBootstrap.Complete(id);
        var cfg=Provision.CheckLocal();
        HistoryQueueBridge.RequireIdentity(id,cfg);
        Console.WriteLine("BOOTSTRAP="+result);
        Provision.Registration(cfg);
    }
    private static void AuthorizeDelivery()
    {
        PrivateStore.AssertAdmin();PrivateStore.VerifyDirectoryLayout();
        var id=ReadIdentity();
        if(Exists(ActivationPath))
        {
            _=VerifyActivation(id);_=Provision.CheckLocal();
            Console.WriteLine("DELIVERY=ALREADY_AUTHORIZED");return;
        }
        // Verify the exact original first packet/receipt, including recovery if
        // config was committed before the receipt. No new SQL or HTTP here.
        _=ProtectedBootstrap.Complete(id);
        var cfg=Provision.CheckLocal();HistoryQueueBridge.RequireIdentity(id,cfg);
        byte[] raw=PrivateStore.Read(PrivateStore.ConfigPath,8192,false);
        Guard.Require(CryptographicOperations.FixedTimeEquals(cfg.Binding,SHA256.HashData(raw)),"CONFIG_CHANGED");
        PrivateStore.Publish(ActivationPath,SHA256.HashData(raw),adminOwner:true);
        _=VerifyActivation(id);
        Console.WriteLine("DELIVERY=AUTHORIZED");
    }
    private static async Task<int> WaitForStop(CancellationToken ct)
    {
        try{await Task.Delay(Timeout.Infinite,ct).ConfigureAwait(false);}
        catch(OperationCanceledException) when(ct.IsCancellationRequested){}
        return 0;
    }
    private static async Task<int> Workload(CancellationToken ct)
    {
        bool statusAllowed=false;
        try
        {
            PrivateStore.AssertService();PrivateStore.VerifyDirectoryLayout();statusAllowed=true;
            var id=ReadIdentity();
            if(Exists(ActivationPath))
            {
                var cfg=VerifyActivation(id);
#if IDENT007_AUTONOMOUS_LAB
                return await AutonomousLab.Deliver(cfg,id,ct).ConfigureAwait(false);
#else
                // The original Runner is the actual long-running IDENT-006C
                // sender: identical Journal/Cycle/SQL/Receiver, status,
                // bounded retries, one-pending rule and durable ACK.
                return await ContextHost.Run(cfg,ct).ConfigureAwait(false);
#endif
            }
            if(Exists(PrivateStore.ConfigPath))
            {
                Status("AWAITING_ENABLE");return await WaitForStop(ct).ConfigureAwait(false);
            }
            Status("COLLECTING");
#if IDENT007_AUTONOMOUS_LAB
            string result=ProtectedBootstrap.CollectSynthetic(id,ct);
#else
            string result=ProtectedBootstrap.Collect(id,ct);
#endif
            Status(result);
            // The admin wrapper disables and stops only this new service
            // before running Complete. No automatic delivery in bootstrap.
            return await WaitForStop(ct).ConfigureAwait(false);
        }
        catch(OperationCanceledException) when(ct.IsCancellationRequested){return 0;}
        catch(Exception e)
        {
            if(!statusAllowed)return 1;
            string code=e switch {
                SqlException sql=>"SQL_NUMBER_"+(sql.Number<0?"N":"P")+Math.Abs((long)sql.Number).ToString(System.Globalization.CultureInfo.InvariantCulture),
                Blocked b when Regex.IsMatch(b.Message,@"\A[A-Z_]{1,70}\z")=>b.Message,
                _=>"LOCAL_RUNTIME_FAILURE"};
            try{Status("BLOCKED_"+code);return await WaitForStop(ct).ConfigureAwait(false);}
            catch{return 1;}
        }
    }
    private static int Main(string[] args)
    {
        try
        {
            Guard.Require(OperatingSystem.IsWindows()&&Environment.Is64BitProcess,"WINDOWS_X64_REQUIRED");
            if(args.Length==1&&args[0]=="--cadence")
            {
                Console.WriteLine("FINANCE_INTERVAL_MINUTES="+Journal.FinanceIntervalMinutes+"; HISTORY_CATCHUP=IMMEDIATE");
                return 0;
            }
#if IDENT007_AUTONOMOUS_LAB
            if(args.Length==1&&args[0]=="--lab-finance-cadence")
            {AutonomousLab.FinanceCadence();return 0;}
            if(args.Length==1&&args[0]=="--lab-crm")
            {CrmLab.Run().GetAwaiter().GetResult();return 0;}
            if(args.Length==2&&args[0]=="--lab-context")
            {ContextLab.Run(args[1]).GetAwaiter().GetResult();return 0;}
            if(args.Length==1&&args[0]=="--lab-az-reports")
            {AzReportLab.Run().GetAwaiter().GetResult();return 0;}
#endif
            if(args.Length==1&&args[0]=="--version")
            {
#if IDENT007_AUTONOMOUS_LAB
                Console.WriteLine("IDENT007_BUILD=LAB_ONLY");
#else
                Console.WriteLine("IDENT007_BUILD=PRODUCTION");
#endif
                return 0;
            }
            if(args.Length==1&&args[0]=="--service")
            {PrivateStore.AssertService();return Scm.Dispatch(Workload);}
            PrivateStore.AssertAdmin();PrivateStore.VerifyDirectoryLayout();
#if !IDENT007_AUTONOMOUS_LAB
            if((args.Length==1&&(args[0]=="--crm-context-prepare"||args[0]=="--crm-context-probe"))||
               (args.Length==3&&args[0]=="--crm-context-authorize-delivery"))
            {
                var id=ReadIdentity();PrivateStore.VerifyLayout();
                var cfg=Settings.Read(PrivateStore.Read(PrivateStore.ConfigPath,8192,false));
                HistoryQueueBridge.RequireIdentity(id,cfg);
                if(args[0]=="--crm-context-prepare")ContextCredentials.Prepare(cfg);
                else if(args[0]=="--crm-context-probe")return ContextEvidence.Run(cfg);
                else ContextHost.Authorize(cfg,args[1],args[2]);
                return 0;
            }
#endif
            if((args.Length==1&&(args[0]=="--az-v2-prepare"||args[0]=="--az-v2-prepare-q08"))||(args.Length==2&&args[0]=="--az-v2-authorize-delivery"))
            {
                var id=ReadIdentity();
                // Registration-only preparation can run from a verified staged
                // executable while the financial service owns its live journal.
                // Bind to the original config; do not read/recover that journal,
                // read the v1 secrets or change its service/activation state.
                PrivateStore.VerifyLayout();
                var cfg=args[0] is "--az-v2-prepare" or "--az-v2-prepare-q08"
                    ? Settings.Read(PrivateStore.Read(PrivateStore.ConfigPath,8192,false))
                    : Provision.CheckLocal();
                HistoryQueueBridge.RequireIdentity(id,cfg);
#if IDENT007_AUTONOMOUS_LAB
                AutonomousLab.RequireSynthetic(cfg);
#endif
                if(args[0]=="--az-v2-prepare")AzReportCredentials.Prepare(cfg);
                else if(args[0]=="--az-v2-prepare-q08")AzReportCredentials.PrepareQ08(cfg);
                else AzReportCredentials.Authorize(cfg,args[1]);
                return 0;
            }
            if((args.Length==2&&args[0]=="--crm-prepare")||(args.Length==1&&args[0]=="--crm-authorize-delivery"))
            {
                var id=ReadIdentity();var cfg=Provision.CheckLocal();HistoryQueueBridge.RequireIdentity(id,cfg);
#if IDENT007_AUTONOMOUS_LAB
                AutonomousLab.RequireSynthetic(cfg);
#endif
                if(args[0]=="--crm-prepare")CrmCredentials.Prepare(cfg,args[1]);
                else CrmCredentials.Authorize(cfg);
                return 0;
            }
            if(args.Length==2&&args[0]=="--begin"){Begin(args[1]);return 0;}
            if(args.Length==1&&args[0]=="--resume"){Resume();return 0;}
#if IDENT007_AUTONOMOUS_LAB
            // Exercise the historical request format in the disposable lab.
            if(args.Length==3&&args[0]=="--lab-begin-legacy")
            {BeginCore(PrivateStore.ReadInput(args[1],8192),PrivateStore.ReadInput(args[2],65536));return 0;}
#endif
            if(args.Length==1&&args[0]=="--complete"){Complete();return 0;}
            if(args.Length==1&&args[0]=="--authorize-delivery"){AuthorizeDelivery();return 0;}
            if(args.Length==1&&args[0]=="--phase")
            {
                if(Exists(ActivationPath)){_=VerifyActivation(ReadIdentity());Console.WriteLine("PHASE=DELIVERY_AUTHORIZED");}
                else Console.WriteLine(Exists(PrivateStore.ConfigPath)?"PHASE=CONFIG_PRESENT":"PHASE=BOOTSTRAP_REQUIRED");
                return 0;
            }
            if(args.Length==1&&args[0]=="--bootstrap-status"){Console.WriteLine("BOOTSTRAP_STATUS="+StatusCode());return 0;}
            if(args.Length==1&&args[0]=="--check-local")
            {
                var id=ReadIdentity();_=VerifyActivation(id);
                var cfg=Provision.CheckLocal();HistoryQueueBridge.RequireIdentity(id,cfg);
                Console.WriteLine("LOCAL_CHECK=PASS; SQL=NONE; HTTP=NONE");return 0;
            }
            if(args.Length==1&&args[0]=="--progress")
            {
                var id=ReadIdentity();
                var cfg=Provision.CheckLocal();HistoryQueueBridge.RequireIdentity(id,cfg);
                var j=new Journal(cfg,PrivateStore.JournalDir,DateTimeOffset.UtcNow);
                Console.WriteLine("LOCAL_SEQUENCE="+j.LastSequence+"; ACKED_SEQUENCE="+j.Acked);
                return 0;
            }
            throw new Blocked("EXPLICIT_MODE_REQUIRED");
        }
        catch(Blocked e){Console.Error.WriteLine("STOP="+e.Message);}
        catch(Exception){Console.Error.WriteLine("STOP=LOCAL_VALIDATION_OR_RUNTIME");}
        return 1;
    }
}
