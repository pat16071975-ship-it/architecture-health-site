// IDENT-007-05: SOURCE ONLY. No service entry point, installer, live test or SQL text.
using System.Buffers.Binary;
using System.Runtime.InteropServices;
using System.Security;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using Microsoft.Win32.SafeHandles;

internal static class ProtectedBootstrap
{
    private const string RequestPurpose="00705/request/v1",SeedPurpose="00705/seed/v1",
        TokenPurpose="00705/token/v1",ReceiptPurpose="00705/receipt/v1";
    private const string StageName="ident00705-handoff";
    private enum Area { SharedRead, ServiceReply, AdminOnly }
    private static void Wipe(params byte[][] arrays)
    {foreach(var a in arrays)CryptographicOperations.ZeroMemory(a);}
    private static bool Equal(byte[] a,byte[] b)=>CryptographicOperations.FixedTimeEquals(a,b);
    private static bool Exists(string path)=>File.Exists(path)||Directory.Exists(path);
    private static byte[] Scope(HistoricalSqlExecutor.Identity id)
    {
        id.Validate();
        return SHA256.HashData(Encoding.UTF8.GetBytes(
            "IDENT00705/v1|"+id.Organization+"|"+id.Source+"|"+id.Stream+"|"+id.ZoneName));
    }
    private static byte[] DummyToken()=>Enumerable.Repeat((byte)'0',64).ToArray();
    private static byte[] NewToken()
    {
        byte[] rnd=RandomNumberGenerator.GetBytes(32);
        var token=new byte[64];const string hex="0123456789abcdef";
        try
        {
            for(int i=0;i<rnd.Length;i++){token[2*i]=(byte)hex[rnd[i]>>4];token[2*i+1]=(byte)hex[rnd[i]&15];}
            return token;
        }
        finally{Wipe(rnd);}
    }
    private static SecureString Password(byte[] raw)
    {
        Guard.Require(raw.Length is >=2 and <=256&&raw.Length%2==0,"HANDOFF_PASSWORD_FORMAT");
        var p=new SecureString();
        try
        {
            for(int i=0;i<raw.Length;i+=2)
            {
                char c=(char)(raw[i]|raw[i+1]<<8);
                Guard.Require(!char.IsControl(c),"HANDOFF_PASSWORD_FORMAT");p.AppendChar(c);
            }
            p.MakeReadOnly();return p;
        }
        catch{p.Dispose();throw;}
    }
    // Binary framing, exact number of bounded fields, no plaintext strings for credentials.
    private static byte[] Pack(params byte[][] fields)
    {
        int length=0;
        foreach(var f in fields)length=checked(length+4+f.Length);
        Guard.Require(length>0&&length<=Dpapi.PrivateStoreLimit,"HANDOFF_FRAME_SIZE");
        byte[] raw=new byte[length];int offset=0;
        foreach(var f in fields)
        {
            BinaryPrimitives.WriteInt32LittleEndian(raw.AsSpan(offset,4),f.Length);
            offset+=4;f.CopyTo(raw,offset);offset+=f.Length;
        }
        return raw;
    }
    private static byte[][] Unpack(byte[] raw,params int[] maxima)
    {
        var fields=new List<byte[]>();int offset=0;
        try
        {
            foreach(int max in maxima)
            {
                Guard.Require(raw.Length-offset>=4,"HANDOFF_FRAME_TRUNCATED");
                int n=BinaryPrimitives.ReadInt32LittleEndian(raw.AsSpan(offset,4));offset+=4;
                Guard.Require(n>0&&n<=max&&raw.Length-offset>=n,"HANDOFF_FRAME_SIZE");
                fields.Add(raw.AsSpan(offset,n).ToArray());offset+=n;
            }
            Guard.Require(offset==raw.Length,"HANDOFF_FRAME_TRAILING");return fields.ToArray();
        }
        catch{Wipe(fields.ToArray());throw;}
    }
    private static Settings ValidateTemplate(HistoricalSqlExecutor.Identity id,byte[] template,byte[] pin)
    {
        id.Validate();
        byte[] stub=JsonSerializer.SerializeToUtf8Bytes(new{source_id=id.Source,stream_id=id.Stream});
        byte[] placeholder=DummyToken();
        try
        {
            var cfg=Settings.Read(Provision.MakeConfig(template,stub,placeholder));
            HistoryQueueBridge.RequireIdentity(id,cfg);Provision.VerifyPin(pin,cfg);return cfg;
        }
        finally{Wipe(placeholder,stub);}
    }

    // Only the protected installation root is used by production entry points.
    private sealed class Stage
    {
        internal readonly string Root,Reply,Admin,Pin,Request,Gate,Seed,Token,Receipt;
        private readonly bool fixture;
        internal Stage(string root,bool fixture=false)
        {
            Root=root;this.fixture=fixture;
            Reply=Path.Combine(root,"reply");Admin=Path.Combine(root,"admin");
            Pin=Path.Combine(root,"server.cer");Request=Path.Combine(root,"request.bin");
            Gate=Path.Combine(root,"gate.lock");Seed=Path.Combine(Reply,"seed.bin");
            Token=Path.Combine(Admin,"token.bin");Receipt=Path.Combine(Admin,"receipt.bin");
        }
        private static Dictionary<string,int> Rights(Area area)
        {
            var d=new Dictionary<string,int>(StringComparer.Ordinal)
            {
                [PrivateStore.Admin.Value]=(int)FileSystemRights.FullControl,
                [PrivateStore.SystemSid.Value]=(int)FileSystemRights.FullControl
            };
            if(area!=Area.AdminOnly)
                d.Add(PrivateStore.ServiceSid.Value,(int)((area==Area.ServiceReply?
                    FileSystemRights.Modify:FileSystemRights.ReadAndExecute)|FileSystemRights.Synchronize));
            return d;
        }
        private static void CheckAcl(FileSystemSecurity acl,Area area,bool directory,SecurityIdentifier owner)
        {
            Guard.Require(acl.AreAccessRulesCanonical&&
                acl.GetOwner(typeof(SecurityIdentifier)) is SecurityIdentifier actual&&actual==owner,
                "HANDOFF_ACL_OWNER");
            if(directory)Guard.Require(acl.AreAccessRulesProtected,"HANDOFF_ACL_INHERITANCE");
            var d=new RawSecurityDescriptor(acl.GetSecurityDescriptorBinaryForm(),0);
            var expected=Rights(area);
            Guard.Require(d.DiscretionaryAcl is not null&&
                (d.ControlFlags&ControlFlags.DiscretionaryAclPresent)!=0&&
                d.DiscretionaryAcl.Count==expected.Count,"HANDOFF_ACL_COUNT");
            foreach(GenericAce ace in d.DiscretionaryAcl!)
            {
                Guard.Require(ace is CommonAce,"HANDOFF_ACL_ACE");
                var a=(CommonAce)ace;
                Guard.Require(!a.IsCallback&&a.AceQualifier==AceQualifier.AccessAllowed&&
                    (directory?a.AceFlags==(AceFlags.ContainerInherit|AceFlags.ObjectInherit):
                        (a.AceFlags&~AceFlags.Inherited)==0)&&
                    expected.Remove(a.SecurityIdentifier.Value,out int mask)&&a.AccessMask==mask,
                    "HANDOFF_ACL_ACE");
            }
            Guard.Require(expected.Count==0,"HANDOFF_ACL_MISSING");
        }
        private static void CheckDir(string path,Area area)
        {
            var d=new DirectoryInfo(path);
            Guard.Require(d.Exists&&(d.Attributes&FileAttributes.ReparsePoint)==0,"HANDOFF_DIRECTORY");
            CheckAcl(d.GetAccessControl(AccessControlSections.Access|AccessControlSections.Owner),area,true,PrivateStore.Admin);
        }
        private static void NewDir(string path,Area area)
        {
            Guard.Require(!Exists(path),"HANDOFF_ALREADY_EXISTS");
            var acl=new DirectorySecurity();
            acl.SetAccessRuleProtection(true,false);acl.SetOwner(PrivateStore.Admin);
            foreach(var pair in Rights(area))
                acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(pair.Key),
                    (FileSystemRights)pair.Value,InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,
                    PropagationFlags.None,AccessControlType.Allow));
            new DirectoryInfo(path).Create(acl);
            CheckDir(path,area);
            Guard.Require(!Directory.EnumerateFileSystemEntries(path).Any(),"HANDOFF_DIRECTORY_NOT_EMPTY");
        }
        [StructLayout(LayoutKind.Sequential)]
        private struct NativeFile
        {
            public uint Attributes,CreationLow,CreationHigh,AccessLow,AccessHigh,WriteLow,WriteHigh,
                VolumeSerial,SizeHigh,SizeLow,Links,IndexHigh,IndexLow;
        }
        [DllImport("kernel32.dll",SetLastError=true)]
        [return:MarshalAs(UnmanagedType.Bool)]
        private static extern bool GetFileInformationByHandle(SafeFileHandle file,out NativeFile details);
        private void CheckHandle(FileStream f,Area area)
        {
            Guard.Require(GetFileInformationByHandle(f.SafeFileHandle,out var d)&&d.Links==1&&
                (d.Attributes&(uint)(FileAttributes.ReparsePoint|FileAttributes.Directory))==0,"HANDOFF_FILE_LINK");
            SecurityIdentifier owner=area==Area.ServiceReply&&!fixture?PrivateStore.ServiceSid:PrivateStore.Admin;
            CheckAcl(f.GetAccessControl(),area,false,owner);
        }
        internal byte[] Read(string path,Area area,int limit)
        {
            Guard.Require(File.Exists(path)&&(File.GetAttributes(path)&FileAttributes.ReparsePoint)==0,"HANDOFF_FILE_REQUIRED");
            using var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read);
            CheckHandle(f,area);
            Guard.Require(f.Length>0&&f.Length<=limit,"HANDOFF_FILE_SIZE");
            var b=new byte[(int)f.Length];f.ReadExactly(b);return b;
        }
        internal void Publish(string path,Area area,byte[] raw)
        {
            Guard.Require(!Exists(path),"HANDOFF_NO_OVERWRITE");
            PrivateStore.Publish(path,raw,adminOwner:area!=Area.ServiceReply||fixture);
            var check=Read(path,area,raw.Length);
            try{Guard.Require(Equal(raw,check),"HANDOFF_PUBLISH_READBACK");}
            finally{Wipe(check);}
        }
        internal FileStream Lock()
        {
            CheckDir(Root,Area.SharedRead);
            Guard.Require(File.Exists(Gate)&&(File.GetAttributes(Gate)&FileAttributes.ReparsePoint)==0,"HANDOFF_GATE_REQUIRED");
            // Admin-owned, service read-only, exclusive sharing across both identities.
            var f=new FileStream(Gate,FileMode.Open,FileAccess.Read,FileShare.None);
            try
            {
                CheckHandle(f,Area.SharedRead);
                Guard.Require(f.Length==1&&f.ReadByte()==1,"HANDOFF_GATE_INVALID");return f;
            }
            catch{f.Dispose();throw;}
        }
        internal FileStream CreateAndLock()
        {
            NewDir(Root,Area.SharedRead);Publish(Gate,Area.SharedRead,new byte[]{1});
            var f=Lock();
            try{NewDir(Reply,Area.ServiceReply);NewDir(Admin,Area.AdminOnly);return f;}
            catch{f.Dispose();throw;}
        }
        private static void Inventory(string path,string[] required,string[] optional)
        {
            var names=Directory.EnumerateFileSystemEntries(path).Select(x=>Path.GetFileName(x)!).ToArray();
            Guard.Require(required.All(x=>names.Contains(x,StringComparer.Ordinal))&&
                names.All(x=>required.Contains(x,StringComparer.Ordinal)||optional.Contains(x,StringComparer.Ordinal)),
                "HANDOFF_PARTIAL_OR_UNKNOWN");
        }
        internal void Check(bool admin)
        {
            CheckDir(Root,Area.SharedRead);CheckDir(Reply,Area.ServiceReply);
            Inventory(Root,new[]{"reply","admin","gate.lock","server.cer","request.bin"},Array.Empty<string>());
            Inventory(Reply,Array.Empty<string>(),new[]{"seed.bin"});
            if(admin)
            {
                CheckDir(Admin,Area.AdminOnly);
                Inventory(Admin,new[]{"token.bin"},new[]{"receipt.bin"});
            }
        }
        internal byte[] OpenSeed(RequestData request)
        {
            var encrypted=Read(Seed,Area.ServiceReply,Dpapi.PrivateStoreLimit);
            try{return Dpapi.Transform(encrypted,request.Binding,SeedPurpose,false);}
            finally{Wipe(encrypted);}
        }
        internal byte[] OpenAdmin(string path,RequestData request,string purpose)
        {
            var encrypted=Read(path,Area.AdminOnly,Dpapi.PrivateStoreLimit);
            try{return Dpapi.Transform(encrypted,request.Binding,purpose,false);}
            finally{Wipe(encrypted);}
        }
        internal void Seal(string path,Area area,byte[] raw,byte[] binding,string purpose)
        {
            var encrypted=Dpapi.Transform(raw,binding,purpose,true);
            try{Publish(path,area,encrypted);}
            finally{Wipe(encrypted);}
        }
    }

    private sealed class RequestData(byte[] template,byte[] password,byte[] binding,byte[] hash):IDisposable
    {
        internal readonly byte[] Template=template,PasswordBytes=password,Binding=binding,Hash=hash;
        public void Dispose()=>Wipe(Template,PasswordBytes,Binding,Hash);
    }
    private static RequestData ReadRequest(Stage stage,HistoricalSqlExecutor.Identity id)
    {
        byte[] cipher=stage.Read(stage.Request,Area.SharedRead,Dpapi.PrivateStoreLimit),raw=Array.Empty<byte>();
        byte[][] fields=Array.Empty<byte[]>();
        byte[] hash=Array.Empty<byte>(),binding=Array.Empty<byte>();bool ok=false;
        try
        {
            raw=Dpapi.Transform(cipher,Scope(id),RequestPurpose,false);
            fields=Unpack(raw,8192,256,32);
            Guard.Require(fields[2].Length==32,"HANDOFF_NONCE");
            using var p=Password(fields[1]);
            hash=SHA256.HashData(cipher);binding=HMACSHA256.HashData(fields[2],hash);
            var request=new RequestData(fields[0],fields[1],binding,hash);ok=true;return request;
        }
        finally
        {
            Wipe(cipher,raw);
            if(ok)Wipe(fields[2]);else{Wipe(fields);Wipe(hash,binding);}
        }
    }
    private static void Prepare(Stage stage,HistoricalSqlExecutor.Identity id,byte[] template,
        byte[] pin,SecureString password)
    {
        template=template.ToArray();pin=pin.ToArray();
        _=ValidateTemplate(id,template,pin);
        Guard.Require(password.IsReadOnly()&&password.Length is >=1 and <=128,"HANDOFF_PASSWORD_READONLY");
        var pw=Dpapi.PasswordBytes(password);var nonce=RandomNumberGenerator.GetBytes(32);var token=NewToken();
        byte[] raw=Array.Empty<byte>(),cipher=Array.Empty<byte>(),binding=Array.Empty<byte>();
        try
        {
            using var verified=Password(pw);
            raw=Pack(template,pw,nonce);cipher=Dpapi.Transform(raw,Scope(id),RequestPurpose,true);
            binding=HMACSHA256.HashData(nonce,SHA256.HashData(cipher));
            using var gate=stage.CreateAndLock();
            stage.Publish(stage.Pin,Area.SharedRead,pin);
            stage.Seal(stage.Token,Area.AdminOnly,token,binding,TokenPurpose);
            // The final request is the marker; before it there is no collectable state.
            stage.Publish(stage.Request,Area.SharedRead,cipher);stage.Check(true);
        }
        finally{Wipe(pw,nonce,token,raw,cipher,binding);}
    }
    private static void ValidateSeed(HistoricalSqlExecutor.Identity id,RequestData request,byte[] seed)
    {
        byte[] dummy=DummyToken();
        try{_=HistoryQueueBridge.ValidateFreshBootstrap(id,request.Template,seed,dummy,DateTimeOffset.UtcNow);}
        finally{Wipe(dummy);}
    }
    private static string CollectCore(Stage stage,HistoricalSqlExecutor.Identity id,
        Func<HistoricalSqlExecutor.Identity,SqlReader.Config,SecureString,CancellationToken,byte[]> collector,
        Action requireFresh,CancellationToken ct)
    {
        using var gate=stage.Lock();stage.Check(false);requireFresh();ct.ThrowIfCancellationRequested();
        using var request=ReadRequest(stage,id);
        byte[] pin=stage.Read(stage.Pin,Area.SharedRead,65536);
        var cfg=ValidateTemplate(id,request.Template,pin);
        if(Exists(stage.Seed))
        {
            byte[] existing=stage.OpenSeed(request);
            try{ValidateSeed(id,request,existing);return "SEED_ALREADY_DURABLE";}
            finally{Wipe(existing);}
        }
        using var pw=Password(request.PasswordBytes);
        var source=new SqlReader.Config(cfg.Host,cfg.Port,cfg.Database,cfg.User,stage.Pin,cfg.PinHash,"","",Guard.Query);
        byte[] seed=collector(id,source,pw,ct);
        try
        {
            ct.ThrowIfCancellationRequested();ValidateSeed(id,request,seed);stage.Check(false);requireFresh();
            stage.Seal(stage.Seed,Area.ServiceReply,seed,request.Binding,SeedPurpose);
            byte[] check=stage.OpenSeed(request);
            try{Guard.Require(Equal(seed,check),"HANDOFF_SEED_READBACK");}
            finally{Wipe(check);}
            return "SEED_DURABLE";
        }
        finally{Wipe(seed);}
    }

    // Production target is fixed; only the private core receives an abstraction.
    // The test executable alone can substitute a fixture target.
    internal interface ITarget
    {
        bool HasMarker{get;}
        IDisposable Acquire();
        void Write(HistoricalSqlExecutor.Identity identity,HistoryQueueBridge.BootstrapCandidate candidate,
            byte[] pin,SecureString password,byte[] token);
        void Verify(HistoryQueueBridge.BootstrapCandidate candidate,byte[] pin,byte[] password,byte[] token);
    }
    private sealed class OriginalTarget:ITarget
    {
        public bool HasMarker=>Exists(PrivateStore.ConfigPath);
        public IDisposable Acquire()
        {
            // Coordinate with the unchanged delivery producer until the final receipt is durable.
            string path=Path.Combine(PrivateStore.State,"service.lock");
            if(!Exists(path))PrivateStore.Publish(path,new byte[]{1},adminOwner:true);
            PrivateStore.AssertAcl(new FileInfo(path),true);return PrivateStore.OpenLock(path);
        }
        public void Write(HistoricalSqlExecutor.Identity id,HistoryQueueBridge.BootstrapCandidate candidate,
            byte[] pin,SecureString password,byte[] token)
        {
            _=HistoryQueueBridge.ProvisionOnlyOnFreshProtectedLayout(id,candidate,pin,password,token,DateTimeOffset.UtcNow);
        }
        public void Verify(HistoryQueueBridge.BootstrapCandidate candidate,byte[] pin,byte[] password,byte[] token)
        {
            var cfg=Provision.CheckLocal();
            byte[] actualCfg=PrivateStore.Read(PrivateStore.ConfigPath,8192,false),actualPin=PrivateStore.Read(PrivateStore.Pin,65536,false);
            Guard.Require(Equal(actualCfg,candidate.Config)&&Equal(actualPin,pin),"HANDOFF_EXISTING_CONFIG_MISMATCH");
            using var actualPw=Dpapi.ReadPassword(cfg);
            byte[] p=Dpapi.PasswordBytes(actualPw),t=Array.Empty<byte>();
            try{t=Dpapi.ReadToken(cfg);Guard.Require(Equal(p,password)&&Equal(t,token),"HANDOFF_EXISTING_CREDENTIAL_MISMATCH");}
            finally{Wipe(p,t);}
            var j=new Journal(cfg,PrivateStore.JournalDir,DateTimeOffset.UtcNow);
            Guard.Require(j.LastSequence==1&&j.Acked==0&&
                Directory.EnumerateFileSystemEntries(PrivateStore.JournalDir).Select(x=>Path.GetFileName(x)).SequenceEqual(
                    new[]{"packet-0000000000000001.bin"}),"HANDOFF_EXISTING_JOURNAL_MISMATCH");
            byte[] first=j.PendingBytes(DateTimeOffset.UtcNow);
            try{Guard.Require(Equal(first,candidate.Seed),"HANDOFF_EXISTING_SEED_MISMATCH");}
            finally{Wipe(first);}
        }
    }
    private static string FinishCore(Stage stage,HistoricalSqlExecutor.Identity id,ITarget target)
    {
        using var gate=stage.Lock();stage.Check(true);
        using var request=ReadRequest(stage,id);
        byte[] pin=stage.Read(stage.Pin,Area.SharedRead,65536);
        _=ValidateTemplate(id,request.Template,pin);
        byte[] token=Array.Empty<byte>(),seed=Array.Empty<byte>(),receipt=Array.Empty<byte>();
        try
        {
            token=stage.OpenAdmin(stage.Token,request,TokenPurpose);seed=stage.OpenSeed(request);
            var candidate=HistoryQueueBridge.ValidateFreshBootstrap(id,request.Template,seed,token,DateTimeOffset.UtcNow);
            receipt=Pack(request.Hash,SHA256.HashData(seed),SHA256.HashData(candidate.Config));
            if(Exists(stage.Receipt))
            {
                byte[] saved=stage.OpenAdmin(stage.Receipt,request,ReceiptPurpose);
                try{Guard.Require(Equal(saved,receipt),"HANDOFF_RECEIPT_MISMATCH");}
                finally{Wipe(saved);}
                using var existingLock=target.Acquire();
                Guard.Require(target.HasMarker,"HANDOFF_RECEIPT_WITHOUT_MARKER");
                target.Verify(candidate,pin,request.PasswordBytes,token);return "BOOTSTRAP_ALREADY_COMMITTED";
            }
            using var deliveryLock=target.Acquire();
            bool recovering=target.HasMarker;
            if(!recovering)
            {
                using var password=Password(request.PasswordBytes);
                // Original Provision.Write owns the publication order and refuses partial layouts.
                target.Write(id,candidate,pin,password,token);
            }
            Guard.Require(target.HasMarker,"HANDOFF_CONFIG_NOT_PUBLISHED");
            target.Verify(candidate,pin,request.PasswordBytes,token);stage.Check(true);
            stage.Seal(stage.Receipt,Area.AdminOnly,receipt,request.Binding,ReceiptPurpose);
            byte[] proof=stage.OpenAdmin(stage.Receipt,request,ReceiptPurpose);
            try{Guard.Require(Equal(proof,receipt),"HANDOFF_RECEIPT_READBACK");}
            finally{Wipe(proof);}
            return recovering?"BOOTSTRAP_RECOVERED":"BOOTSTRAP_COMMITTED";
        }
        finally{Wipe(token,seed,receipt);}
    }
    private static Stage ProductionStage()=>new(Path.Combine(PrivateStore.Root,StageName));
    private static void Fresh()
    {
        PrivateStore.VerifyDirectoryLayout();PrivateStore.AssertNoOrdinaryShares();
        foreach(var p in new[]{PrivateStore.ConfigPath,PrivateStore.Pin,PrivateStore.SqlSecret,PrivateStore.TokenSecret})
            Guard.Require(!Exists(p),"HANDOFF_ALREADY_PROVISIONED_OR_PARTIAL");
        Guard.Require(!Directory.EnumerateFileSystemEntries(PrivateStore.JournalDir).Any(),"HANDOFF_JOURNAL_NOT_EMPTY");
    }
    internal static void Begin(HistoricalSqlExecutor.Identity identity,byte[] auditedTemplate,byte[] derPin,SecureString readOnlyPassword)
    {
        PrivateStore.AssertAdmin();Provision.LayoutBefore();
        Prepare(ProductionStage(),identity,auditedTemplate,derPin,readOnlyPassword);
    }
    // Re-enter a clean prepared handoff without asking for the SQL password again.
    // The existing request, PIN, token and optional durable seed are verified;
    // a partial/foreign stage is never adopted or overwritten.
    internal static bool ResumePrepared(HistoricalSqlExecutor.Identity identity,byte[]? template=null,byte[]? pin=null)
    {
        PrivateStore.AssertAdmin();Provision.LayoutBefore();
        var stage=ProductionStage();
        if(!Exists(stage.Root))return false;
        using var gate=stage.Lock();stage.Check(true);
        using var request=ReadRequest(stage,identity);
        byte[] storedPin=stage.Read(stage.Pin,Area.SharedRead,65536),token=Array.Empty<byte>();
        try
        {
            Guard.Require((template is null)==(pin is null),"HANDOFF_INPUT_PAIR");
            if(template is not null&&pin is not null)
                Guard.Require(Equal(template,request.Template)&&Equal(pin,storedPin),"HANDOFF_INPUT_CHANGED");
            _=ValidateTemplate(identity,request.Template,storedPin);
            token=stage.OpenAdmin(stage.Token,request,TokenPurpose);
            Guard.Require(token.Length==64&&token.All(c=>c is >=(byte)'0' and <=(byte)'9' or >=(byte)'a' and <=(byte)'f'),"HANDOFF_TOKEN_FORMAT");
            Guard.Require(!Exists(stage.Receipt),"HANDOFF_RECEIPT_WITHOUT_MARKER");
            if(Exists(stage.Seed))
            {
                byte[] seed=stage.OpenSeed(request);
                try{ValidateSeed(identity,request,seed);}
                finally{Wipe(seed);}
            }
            return true;
        }
        finally{Wipe(storedPin,token);}
    }
#if IDENT007_AUTONOMOUS_LAB
    // Compiled only into the separate disposable test executable. The actual
    // service SID, fixed production-path ACL and original DPAPI handoff still run.
    internal static string CollectSynthetic(HistoricalSqlExecutor.Identity identity,CancellationToken ct)
    {
        PrivateStore.AssertService();Fresh();
        return CollectCore(ProductionStage(),identity,AutonomousLab.Seed,Fresh,ct);
    }
#endif
    internal static string Collect(HistoricalSqlExecutor.Identity identity,CancellationToken ct)
    {
        PrivateStore.AssertService();Fresh();
        return CollectCore(ProductionStage(),identity,HistoryQueueBridge.CollectHistoricalSeed,Fresh,ct);
    }
    internal static string Complete(HistoricalSqlExecutor.Identity identity)
    {
        PrivateStore.AssertAdmin();PrivateStore.VerifyDirectoryLayout();PrivateStore.AssertNoOrdinaryShares();
        return FinishCore(ProductionStage(),identity,new OriginalTarget());
    }

#if IDENT00705_TEST
    internal sealed class Fixture
    {
        private readonly Stage stage;
        internal Fixture(string path)
        {
            Guard.Require(Environment.GetEnvironmentVariable("GITHUB_ACTIONS")=="true"&&
                Environment.GetEnvironmentVariable("RUNNER_OS")=="Windows"&&
                Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT")=="github-hosted"&&
                Environment.GetEnvironmentVariable("GITHUB_REF")=="refs/heads/feat/ident-007-05-protected-bootstrap-20261202",
                "HANDOFF_DISPOSABLE_ONLY");
            string root=Path.GetFullPath(Environment.GetEnvironmentVariable("RUNNER_TEMP")!)+Path.DirectorySeparatorChar;
            Guard.Require(Path.GetFullPath(path)==path&&path.StartsWith(root,StringComparison.OrdinalIgnoreCase),"HANDOFF_FIXTURE_PATH");
            stage=new Stage(path,true);
        }
        internal void Begin(HistoricalSqlExecutor.Identity id,byte[] template,byte[] pin,SecureString pw)=>Prepare(stage,id,template,pin,pw);
        internal string Collect(HistoricalSqlExecutor.Identity id,Func<byte[]> seed,CancellationToken ct=default)=>
            CollectCore(stage,id,(_,_,_,_)=>seed(),()=>{},ct);
        internal string Complete(HistoricalSqlExecutor.Identity id,ITarget target)=>FinishCore(stage,id,target);
        internal FileStream Lock()=>stage.Lock();
    }
#endif
}
