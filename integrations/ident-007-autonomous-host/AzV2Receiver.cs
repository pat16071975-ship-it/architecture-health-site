// Separate AZ v2 client; never reuse financial credentials for another stream.
using System.Net;
using System.Net.Http.Headers;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Text;

internal interface IAzV2Receiver
{
    Task<long> Status(CancellationToken ct);
    Task<byte[]> Send(byte[] raw,CancellationToken ct);
}
internal sealed class AzV2Receiver:IAzV2Receiver,IDisposable
{
    private readonly AzV2Binding b;
    private readonly Func<byte[]> readToken;
    private readonly HttpClient client;
    internal AzV2Receiver(AzV2Binding binding,Func<byte[]> readIndependentToken):this(binding,readIndependentToken,Handler()){}
    private static SocketsHttpHandler Handler()
    {
        var handler=new SocketsHttpHandler{UseProxy=false,AllowAutoRedirect=false,UseCookies=false,
            AutomaticDecompression=DecompressionMethods.None,ConnectTimeout=TimeSpan.FromSeconds(10),
            MaxResponseHeadersLength=16,MaxConnectionsPerServer=1,PooledConnectionLifetime=TimeSpan.FromMinutes(5)};
        handler.SslOptions.EnabledSslProtocols=SslProtocols.Tls12|SslProtocols.Tls13;
        return handler;
    }
    private AzV2Receiver(AzV2Binding binding,Func<byte[]> token,HttpMessageHandler handler)
    {b=binding;b.Validate();readToken=token;client=new HttpClient(handler){Timeout=Timeout.InfiniteTimeSpan};}
#if IDENT007_AUTONOMOUS_LAB
    internal static AzV2Receiver Synthetic(AzV2Binding b,Func<byte[]> token,HttpMessageHandler handler)
    {Guard.Require(b.Origin.Host.EndsWith(".invalid",StringComparison.Ordinal),"V2_LAB_ORIGIN");return new(b,token,handler);}
#endif
    private async Task<byte[]> Request(HttpMethod method,string route,byte[]? payload,CancellationToken ct,bool optionalRefresh=false)
    {
        using var timeout=CancellationTokenSource.CreateLinkedTokenSource(ct);
        timeout.CancelAfter(TimeSpan.FromSeconds(optionalRefresh?8:60));
        byte[] token=readToken();
        try
        {
            Guard.Require(token.Length==64&&Guard.Hex(Encoding.ASCII.GetString(token))&&
                CryptographicOperations.FixedTimeEquals(SHA256.HashData(token),Convert.FromHexString(b.TokenHash)),
                "V2_TOKEN_BINDING");
            using var req=new HttpRequestMessage(method,new Uri(b.Origin,"/api/ident-bridge/v2/"+route)){
                Version=HttpVersion.Version11,VersionPolicy=HttpVersionPolicy.RequestVersionExact};
            req.Headers.Authorization=new AuthenticationHeaderValue("Bearer",Encoding.ASCII.GetString(token));
            req.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
            if(payload is not null)
            {
                Guard.Require(payload.Length is >0 and <=Guard.MaxPayload,"V2_PAYLOAD_SIZE");
                req.Content=new ByteArrayContent(payload);
                req.Content.Headers.ContentType=new MediaTypeHeaderValue("application/json");
                req.Content.Headers.ContentLength=payload.Length;
            }
            using var response=await client.SendAsync(req,HttpCompletionOption.ResponseHeadersRead,timeout.Token).ConfigureAwait(false);
            int status=(int)response.StatusCode;
            if(optionalRefresh&&status==404)return Array.Empty<byte>();
            if(status==429||status>=500)throw new Retry("V2_RECEIVER_TEMPORARY");
            if(status!=200)throw new Blocked("V2_RECEIVER_REJECTED");
            Guard.Require(response.Content.Headers.ContentType?.MediaType=="application/json"&&
                response.Content.Headers.ContentEncoding.Count==0&&response.Content.Headers.ContentLength is null or <=8192,
                "V2_RESPONSE_FRAMING");
            using var stream=await response.Content.ReadAsStreamAsync(timeout.Token).ConfigureAwait(false);
            byte[] buffer=new byte[8193];int length=0;
            try
            {
                while(length<buffer.Length)
                {
                    int n=await stream.ReadAsync(buffer.AsMemory(length),timeout.Token).ConfigureAwait(false);
                    if(n==0)break;length+=n;
                }
                Guard.Require(length is >0 and <=8192,"V2_RESPONSE_SIZE");
                return buffer.AsSpan(0,length).ToArray();
            }
            finally{CryptographicOperations.ZeroMemory(buffer);}
        }
        catch(OperationCanceledException) when(!ct.IsCancellationRequested){throw new Retry("V2_RECEIVER_TIMEOUT");}
        catch(HttpRequestException){throw new Retry("V2_RECEIVER_NETWORK_OR_TLS");}
        catch(IOException){throw new Retry("V2_RECEIVER_NETWORK_OR_TLS");}
        finally{CryptographicOperations.ZeroMemory(token);}
    }
    public async Task<long> Status(CancellationToken ct)
    {
        byte[] raw=await Request(HttpMethod.Get,"status?stream_id="+b.Stream,null,ct).ConfigureAwait(false);
        try{return AzV2Packet.ParseStatus(raw,b,DateTimeOffset.UtcNow);}
        finally{CryptographicOperations.ZeroMemory(raw);}
    }
    internal async Task<AzManualRefresh?> Refresh(CancellationToken ct)
    {
        byte[] raw=await Request(HttpMethod.Get,"status?refresh=1&stream_id="+b.Stream,null,ct,true).ConfigureAwait(false);
        try{return raw.Length==0?null:AzManualRefresh.Parse(raw,b,DateTimeOffset.UtcNow);}
        finally{CryptographicOperations.ZeroMemory(raw);}
    }
    public Task<byte[]> Send(byte[] raw,CancellationToken ct)=>Request(HttpMethod.Post,"batches",raw,ct);
    public void Dispose()=>client.Dispose();
}
