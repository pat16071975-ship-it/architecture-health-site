// Disposable Windows admin fixture. Real DPAPI/NTFS/Journal; no SQL, HTTP or service start.
using System.Runtime.InteropServices;
using System.Security;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Security.Principal;
using System.Text;
using System.Text.Json;

internal static class HandoffTests
{
    private static int total;
    private static string root="";
    private static byte[] pin=Array.Empty<byte>();
    private const string Org="11111111-1111-4111-8111-111111111111";
    private const string Source="22222222-2222-4222-8222-222222222222";
    private const string Stream="33333333-3333-4333-8333-333333333333";
    private static HistoricalSqlExecutor.Identity Id()=>new(Org,Source,Stream,"Asia/Novosibirsk");
    private static HistoricalSqlExecutor.Identity Foreign()=>new(Org,Source,"44444444-4444-4444-8444-444444444444","Asia/Novosibirsk");
    private static void Check(bool value,string code="SYNTHETIC_ASSERT")
    {if(!value)throw new Blocked(code);}
    private static void Test(string name,Action action){action();total++;Console.WriteLine("PASS "+name);}
    private static void Reject(Action action)
    {
        bool rejected=false;
        try{action();}catch(Blocked){rejected=true;}catch(IOException){rejected=true;}catch(UnauthorizedAccessException){rejected=true;}
        Check(rejected,"EXPECTED_REJECTION");
    }
    private static SecureString Password()
    {
        var p=new SecureString();foreach(char c in "SYNTHETIC-NOT-A-REAL-PASSWORD")p.AppendChar(c);p.MakeReadOnly();return p;
    }
    private static byte[] Template()=>JsonSerializer.SerializeToUtf8Bytes(new{
        organization_id=Org,source_timezone="Asia/Novosibirsk",sql_host="synthetic.invalid",
        sql_port=15000,sql_database="PZ",sql_user="synthetic",certificate_sha256=Guard.Hash(pin),
        https_origin="https://synthetic.invalid",interval_minutes=60,lookback_days=7,
        max_history_bytes=16777216,min_free_bytes=16777216
    });
    private static byte[] Seed(HistoricalSqlExecutor.Identity? identity=null)
    {
        var id=identity??Id();
        var now=DateTimeOffset.UtcNow.AddSeconds(-5);
        var first=Guard.LocalDay(now,Guard.Zone(id.ZoneName)).AddDays(-40);
        var before=new HistoricalSqlExecutor.Observation(first,1,now);
        var window=HistoricalSqlExecutor.PlanFirstWindow(id,before,now.AddSeconds(1));
        var rows=new List<SqlReader.Row>{new(Guard.Day(first),1,1,"12.34","0","12.34")};
        var snapshot=new HistoricalSqlExecutor.PaymentSnapshot(18,2,now.AddSeconds(2),now.AddSeconds(3),rows,window);
        return HistoricalSqlExecutor.BuildSeed(id,before,snapshot,new HistoricalSqlExecutor.Observation(first,1,now.AddSeconds(4)),Guid.NewGuid(),DateTimeOffset.UtcNow);
    }
    private static string PathFor()=>Path.Combine(root,Guid.NewGuid().ToString("N"));
    private static ProtectedBootstrap.Fixture Start(string path)
    {
        var f=new ProtectedBootstrap.Fixture(path);
        using var p=Password();
        f.Begin(Id(),Template(),pin,p);return f;
    }
    private static void SetPrivateDirectory(string path)
    {
        var acl=new DirectorySecurity();acl.SetAccessRuleProtection(true,false);acl.SetOwner(PrivateStore.Admin);
        foreach(var sid in new[]{PrivateStore.Admin,PrivateStore.SystemSid,PrivateStore.ServiceSid})
            acl.AddAccessRule(new FileSystemAccessRule(sid,FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
        new DirectoryInfo(path).Create(acl);
    }
    // Persist the ORIGINAL encrypted Journal into a separate disposable directory.
    // The marker/credential comparison simulates the admin target, not original
    // Provision.Write's fixed Program Files layout; that remains a separate gate.
    private sealed class Target:ProtectedBootstrap.ITarget
    {
        private readonly string directory=PathFor();
        private byte[]? config,password,token,certificate;
        internal int Writes;
        internal bool Partial,FailAfterCommit,ForceMissingMarker,CorruptVerification;
        public bool HasMarker=>config!=null&&!ForceMissingMarker;
        public IDisposable Acquire()=>new MemoryStream();
        public void Write(HistoricalSqlExecutor.Identity id,HistoryQueueBridge.BootstrapCandidate candidate,
            byte[] cert,SecureString pw,byte[] bearer)
        {
            Check(!HasMarker&&!Partial,"SYNTHETIC_PARTIAL_OR_ACTIVE");
            Writes++;
            SetPrivateDirectory(directory);
            var cfg=Settings.Read(candidate.Config);
            HistoryQueueBridge.RequireIdentity(id,cfg);
            Provision.VerifyPin(cert,cfg);
            Journal.Seed(cfg,directory,candidate.Seed,DateTimeOffset.UtcNow);
            password=Dpapi.PasswordBytes(pw);token=bearer.ToArray();certificate=cert.ToArray();
            config=candidate.Config.ToArray();
            if(FailAfterCommit){FailAfterCommit=false;throw new Blocked("SYNTHETIC_CRASH_AFTER_CONFIG");}
        }
        public void Verify(HistoryQueueBridge.BootstrapCandidate candidate,byte[] cert,byte[] pw,byte[] bearer)
        {
            Check(!CorruptVerification&&HasMarker&&config!.SequenceEqual(candidate.Config)&&password!.SequenceEqual(pw)&&
                token!.SequenceEqual(bearer)&&certificate!.SequenceEqual(cert),"SYNTHETIC_TARGET_MISMATCH");
            var j=new Journal(Settings.Read(config!),directory,DateTimeOffset.UtcNow);
            byte[] pending=j.PendingBytes(DateTimeOffset.UtcNow);
            try{Check(j.LastSequence==1&&j.Acked==0&&pending.SequenceEqual(candidate.Seed));}
            finally{CryptographicOperations.ZeroMemory(pending);}
        }
    }
    private static string SeedPath(string p)=>Path.Combine(p,"reply","seed.bin");
    private static string ReceiptPath(string p)=>Path.Combine(p,"admin","receipt.bin");
    private static void Tamper(string path)
    {
        byte[] b=File.ReadAllBytes(path);b[b.Length/2]^=0x40;File.WriteAllBytes(path,b);
    }
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true,ExactSpelling=true)]
    [return:MarshalAs(UnmanagedType.Bool)]
    private static extern bool CreateHardLinkW(string newPath,string existing,IntPtr reserved);

    internal static int Main(string[] args)
    {
        try
        {
            Check(args.Length==1&&OperatingSystem.IsWindows()&&Environment.Is64BitProcess);
            root=Path.GetFullPath(args[0]);
            using var rsa=RSA.Create(2048);
            var req=new CertificateRequest("CN=synthetic.invalid",rsa,HashAlgorithmName.SHA256,RSASignaturePadding.Pkcs1);
            using var cert=req.CreateSelfSigned(DateTimeOffset.UtcNow.AddDays(-1),DateTimeOffset.UtcNow.AddDays(1));
            pin=cert.Export(X509ContentType.Cert);
            Test("ADMIN_IS_NOT_SQL_SERVICE_IDENTITY",()=>Reject(()=>ProtectedBootstrap.Collect(Id(),default)));
            Test("PIN_MISMATCH_BEFORE_STAGE_CREATION",()=>{
                string path=PathFor();var f=new ProtectedBootstrap.Fixture(path);using var pw=Password();
                byte[] bad=pin.ToArray();bad[0]^=1;Reject(()=>f.Begin(Id(),Template(),bad,pw));Check(!Directory.Exists(path));
            });
            Test("PROTECTED_DURABLE_HANDOFF_AND_ORIGINAL_JOURNAL",()=>{
                string path=PathFor();var f=Start(path);var target=new Target();
                byte[] expected=Seed();int calls=0;
                Check(f.Collect(Id(),()=>{calls++;return expected.ToArray();})=="SEED_DURABLE");
                Check(!File.ReadAllBytes(SeedPath(path)).SequenceEqual(expected));
                byte[] password=Encoding.Unicode.GetBytes("SYNTHETIC-NOT-A-REAL-PASSWORD");
                Check(File.ReadAllBytes(Path.Combine(path,"request.bin")).AsSpan().IndexOf(password.AsSpan())<0);
                var reopened=new ProtectedBootstrap.Fixture(path);
                Check(reopened.Collect(Id(),()=>{calls++;throw new Blocked("MUST_NOT_COLLECT");})=="SEED_ALREADY_DURABLE"&&calls==1);
                Check(reopened.Complete(Id(),target)=="BOOTSTRAP_COMMITTED"&&target.Writes==1);
                Check(new ProtectedBootstrap.Fixture(path).Complete(Id(),target)=="BOOTSTRAP_ALREADY_COMMITTED"&&target.Writes==1);
                Check(File.Exists(ReceiptPath(path)));
            });
            Test("ADMIN_TOKEN_ACL_EXCLUDES_SERVICE",()=>{
                string p=PathFor();Start(p);
                var file=new FileInfo(Path.Combine(p,"admin","token.bin"));
                var acl=file.GetAccessControl(AccessControlSections.Access|AccessControlSections.Owner);
                var rules=acl.GetAccessRules(true,true,typeof(SecurityIdentifier)).Cast<FileSystemAccessRule>().ToArray();
                Check(rules.Length==2&&rules.All(x=>x.IdentityReference.Value==PrivateStore.Admin.Value||x.IdentityReference.Value==PrivateStore.SystemSid.Value));
            });
            Test("REPEAT_BEGIN_NEVER_OVERWRITES",()=>{
                string p=PathFor();var f=Start(p);byte[] before=File.ReadAllBytes(Path.Combine(p,"request.bin"));using var pw=Password();
                Reject(()=>f.Begin(Id(),Template(),pin,pw));Check(before.SequenceEqual(File.ReadAllBytes(Path.Combine(p,"request.bin"))));
            });
            Test("WRONG_SCOPE_BLOCKS_BEFORE_COLLECT",()=>{
                string p=PathFor();var f=Start(p);int n=0;Reject(()=>f.Collect(Foreign(),()=>{n++;return Seed();}));Check(n==0);
            });
            Test("BAD_SOURCE_SEED_NEVER_PUBLISHED",()=>{
                string p=PathFor();var f=Start(p);Reject(()=>f.Collect(Id(),()=>Seed(Foreign())));Check(!File.Exists(SeedPath(p)));
            });
            Test("CANCEL_BEFORE_PUBLISH",()=>{
                string p=PathFor();var f=Start(p);using var cts=new CancellationTokenSource();
                bool cancelled=false;try{f.Collect(Id(),()=>{cts.Cancel();return Seed();},cts.Token);}catch(OperationCanceledException){cancelled=true;}
                Check(cancelled&&!File.Exists(SeedPath(p)));
            });
            Test("LOCK_REJECTS_SECOND_PROCESS_PATH",()=>{
                string p=PathFor();var f=Start(p);using var gate=f.Lock();int n=0;
                Reject(()=>new ProtectedBootstrap.Fixture(p).Collect(Id(),()=>{n++;return Seed();}));Check(n==0);
            });
            Test("REQUEST_TAMPER_REJECTS_BEFORE_SQL",()=>{
                string p=PathFor();var f=Start(p);Tamper(Path.Combine(p,"request.bin"));int n=0;
                Reject(()=>f.Collect(Id(),()=>{n++;return Seed();}));Check(n==0);
            });
            Test("REPLY_TAMPER_REJECTS_BEFORE_PROVISION",()=>{
                string p=PathFor();var f=Start(p);f.Collect(Id(),()=>Seed());Tamper(SeedPath(p));var t=new Target();
                Reject(()=>f.Complete(Id(),t));Check(t.Writes==0);
            });
            Test("CROSS_REQUEST_REPLAY_REJECTED",()=>{
                string a=PathFor(),b=PathFor();var f=Start(a);var g=Start(b);f.Collect(Id(),()=>Seed());
                g.Collect(Id(),()=>Seed());File.WriteAllBytes(SeedPath(b),File.ReadAllBytes(SeedPath(a)));var t=new Target();
                Reject(()=>g.Complete(Id(),t));Check(t.Writes==0);
            });
            Test("ADMIN_TOKEN_TAMPER_REJECTED",()=>{
                string p=PathFor();var f=Start(p);f.Collect(Id(),()=>Seed());Tamper(Path.Combine(p,"admin","token.bin"));var t=new Target();
                Reject(()=>f.Complete(Id(),t));Check(t.Writes==0);
            });
            Test("UNEXPECTED_PARTIAL_STAGING_RETAINED",()=>{
                string p=PathFor();var f=Start(p);string orphan=Path.Combine(p,"reply",".tmp-orphan");
                File.WriteAllBytes(orphan,new byte[]{1});int n=0;
                Reject(()=>f.Collect(Id(),()=>{n++;return Seed();}));Check(n==0&&File.Exists(orphan));
            });
            Test("EXTRA_PRINCIPAL_REJECTED",()=>{
                string p=PathFor();var f=Start(p);var d=new DirectoryInfo(Path.Combine(p,"reply"));var acl=d.GetAccessControl();
                acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(WellKnownSidType.BuiltinUsersSid,null),
                    FileSystemRights.ReadAndExecute,InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
                d.SetAccessControl(acl);int n=0;Reject(()=>f.Collect(Id(),()=>{n++;return Seed();}));Check(n==0);
            });
            Test("MULTIPLE_HARDLINKS_REJECTED_BEFORE_SQL",()=>{
                string p=PathFor();var f=Start(p);string link=Path.Combine(root,Guid.NewGuid().ToString("N"));
                Check(CreateHardLinkW(link,Path.Combine(p,"request.bin"),IntPtr.Zero),"SYNTHETIC_LINK_CREATION");
                int n=0;try{Reject(()=>f.Collect(Id(),()=>{n++;return Seed();}));Check(n==0);}
                finally{File.Delete(link);}
            });
            Test("PARTIAL_TARGET_NO_RECEIPT_OR_RESEED",()=>{
                string p=PathFor();var f=Start(p);f.Collect(Id(),()=>Seed());var t=new Target{Partial=true};
                Reject(()=>f.Complete(Id(),t));Check(t.Writes==0&&!File.Exists(ReceiptPath(p))&&File.Exists(SeedPath(p)));
            });
            Test("RECOVER_COMMITTED_CONFIG_WITHOUT_REWRITE",()=>{
                string p=PathFor();var f=Start(p);f.Collect(Id(),()=>Seed());var t=new Target{FailAfterCommit=true};
                Reject(()=>f.Complete(Id(),t));Check(t.Writes==1&&t.HasMarker&&!File.Exists(ReceiptPath(p)));
                Check(new ProtectedBootstrap.Fixture(p).Complete(Id(),t)=="BOOTSTRAP_RECOVERED"&&t.Writes==1);
            });
            Test("RECOVERY_REFUSES_UNVERIFIED_EXISTING_TARGET",()=>{
                string p=PathFor();var f=Start(p);f.Collect(Id(),()=>Seed());var t=new Target{FailAfterCommit=true};
                Reject(()=>f.Complete(Id(),t));t.CorruptVerification=true;
                Reject(()=>f.Complete(Id(),t));Check(t.Writes==1&&!File.Exists(ReceiptPath(p)));
            });
            Test("CORRUPT_RECEIPT_FAIL_CLOSED",()=>{
                string p=PathFor();var f=Start(p);f.Collect(Id(),()=>Seed());var t=new Target();
                f.Complete(Id(),t);Tamper(ReceiptPath(p));Reject(()=>f.Complete(Id(),t));Check(t.Writes==1);
            });
            Test("RECEIPT_WITHOUT_MARKER_NEVER_REPROVISIONS",()=>{
                string p=PathFor();var f=Start(p);f.Collect(Id(),()=>Seed());var t=new Target();
                f.Complete(Id(),t);t.ForceMissingMarker=true;Reject(()=>f.Complete(Id(),t));Check(t.Writes==1);
            });
            Check(total==21,"TEST_COUNT");
            Console.WriteLine("IDENT00705_SYNTHETIC_WINDOWS=21/21 PASS; REAL_DPAPI=YES; ORIGINAL_JOURNAL=YES; ORIGINAL_PROVISION_WRITE=NOT_RUN; SERVICE_IDENTITY_LIVE=NO; LIVE_SQL=NONE; HTTP=NONE");
            return 0;
        }
        catch(Blocked e){Console.Error.WriteLine("STOP="+e.Message);}
        catch(Exception e){Console.Error.WriteLine("STOP=WINDOWS_FIXTURE_"+e.GetType().Name);}
        return 1;
    }
}
