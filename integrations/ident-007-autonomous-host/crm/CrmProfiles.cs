using System.Text;
internal static class CrmProfiles
{
    internal static readonly string[] Hashes={"dd16fb145db1517c45fa2dd1d7bafdae87a2fde7058543f33eecf0a5be326949","028d44b49ae20f85cb44a783bfc7051173bfc112ea681601f3122f48ce9ff583","f7286e133dc112b00c3622c88d883e49f6157fed3ab83c6ffab04d7eed4fbaad","3eb069fc8941bad8c4ed98142aafffbd2e3f7deb8536c46f5d44f35b6f18e1b9","a2ae4b45632aab8abefcb3e47d0f6e21b3141cacd06e3f927a39d270448ac57a","631240c8853224a1af64c272b39602a4c8073350e7cf5ba6ff23419047c9f74f"};
    internal static string Hash(string entity)=>Hashes[Crm.EntityIndex(entity)];
    // Preserve the registered Q6 base hash as the durable local queue binding.
    // The enriched extraction has a distinct exact hash on every new packet.
    internal const string VisitEvidenceR2Hash="2b3573c9bf4699cde82b0c1ce5579f541581cb69e40f7690aae8eb0134d2adae";
    internal static bool Accepts(CrmBinding b,string hash)=>hash==b.QueryHash||
        (b.Entity=="appointment"&&b.QueryHash==Hash("appointment")&&hash==VisitEvidenceR2Hash);
    internal static string ReadExtraction(string entity)
    {
        if(entity!="appointment")return Read(entity);
        using var stream=typeof(CrmProfiles).Assembly.GetManifestResourceStream("ident.crm.q6.visit-evidence-r2.sql")
            ??throw new Blocked("CRM_SQL_RESOURCE");
        using var memory=new MemoryStream();stream.CopyTo(memory);
        byte[] raw=memory.ToArray();
        Guard.Require(Guard.Hash(raw)==VisitEvidenceR2Hash,"CRM_SQL_HASH");
        return new UTF8Encoding(false,true).GetString(raw);
    }
    internal static string Read(string entity)
    {
        int i=Crm.EntityIndex(entity);
        using var stream=typeof(CrmProfiles).Assembly.GetManifestResourceStream("ident.crm.q"+(i+1)+".sql")
            ??throw new Blocked("CRM_SQL_RESOURCE");
        using var memory=new MemoryStream();stream.CopyTo(memory);
        byte[] raw=memory.ToArray();
        Guard.Require(Guard.Hash(raw)==Hashes[i],"CRM_SQL_HASH");
        return new UTF8Encoding(false,true).GetString(raw);
    }
}
