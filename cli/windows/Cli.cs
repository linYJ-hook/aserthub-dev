using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Web.Script.Serialization;
using System.Reflection;
[assembly: AssemblyTitle("AssetHub CLI")]
[assembly: AssemblyVersion("2.2.0.0")]
class Cli {
    static JavaScriptSerializer json = new JavaScriptSerializer {MaxJsonLength=33554432};
    const string Keys="mode min-score sku asset-id category-gid cursor attributes prefer exclude distinct composition image query semantic similar frame type orientation category item color shade fit material neckline sleeve waist length pattern scene shot action style angle season purpose model-number label-brand accent palette shoe-type upper-height fastening toe outsole upper logo-at quantity usage shoot display background prop visibility human watermark lettering quality packaging intent brand packaging-brand product-brand clip-brand live-photo live-pair related same-style product-index scope cut strap depth closure shaping lacing tails waistband detail print-type print-text placement subject occasion wear limit offset";
    static string Hash(string path) {
        using(var hash=SHA256.Create())
        using(var f=File.OpenRead(path)) return BitConverter.ToString(hash.ComputeHash(f)).Replace("-","").ToLowerInvariant();
    }
    static HttpWebResponse Open(string path,byte[] image) {
        for(int n=0;;n++){
            var req=(HttpWebRequest)WebRequest.Create("http://127.0.0.1:8788"+path);
            req.Proxy=null;
            req.AllowAutoRedirect=false;
            req.Timeout=95000;
            try {
                if(image!=null){
                    req.Method="POST";
                    req.ContentType="application/octet-stream";
                    req.ContentLength=image.Length;
                    using(var stream=req.GetRequestStream())stream.Write(image,0,image.Length);
                }
                return (HttpWebResponse)req.GetResponse();
            }
            catch(WebException ex){
                if(ex.Status!=WebExceptionStatus.ConnectFailure || n>=15)throw;
                if(n==0){
                    var wsl=Path.Combine(Environment.SystemDirectory,"wsl.exe");
                    if(!File.Exists(wsl))throw;
                    Process.Start(new ProcessStartInfo(wsl,"-d AssetHub -u assethub --exec sleep 180"){UseShellExecute=false,CreateNoWindow=true}).Dispose();
                }
                Thread.Sleep(500);
            }
        }
    }
    static string CacheDir(){
        string root=Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if(!Path.IsPathRooted(root))throw new IOException("Invalid local app data");
        foreach(string part in new[]{"AssetHub","cache","previews"}){
            root=Path.Combine(root,part);
            if(Directory.Exists(root)&&(File.GetAttributes(root)&FileAttributes.ReparsePoint)!=0)throw new IOException("Linked cache directory");
        }
        return root;
    }
    static void Clean(bool report){
        string folder=CacheDir();
        int removed=0;
        var cutoff=DateTime.UtcNow.AddDays(-7);
        if(Directory.Exists(folder))foreach(var f in new DirectoryInfo(folder).EnumerateFiles()){
            var match=Regex.Match(f.Name,@"^asset-[0-9]+-(?:preview|board)-([a-f0-9]{64})\.jpg\z");
            if(!match.Success)continue;
            try{
                var stamp=f.LastWriteTimeUtc;
                if(stamp>=cutoff||(f.Attributes&FileAttributes.ReparsePoint)!=0)continue;
                if(Hash(f.FullName)!=match.Groups[1].Value)continue;
                f.Refresh();
                if(f.Exists&&stamp==f.LastWriteTimeUtc){f.Delete();removed++;}
            }catch(IOException){}catch(UnauthorizedAccessException){}
        }
        if(report)Console.WriteLine(json.Serialize(new {path=folder,days=7,removed=removed}));
    }
    static string Save(HttpWebResponse response,string folder,int id,string cmd,bool silent=false){
        string pattern="^attachment; filename=\"(asset-"+id+"-"+cmd+@"(?:-[a-f0-9]{12})?\.[a-z0-9]{1,10})""$";
        var m=Regex.Match(response.Headers["Content-Disposition"]??"",pattern);
        if(!m.Success||response.ContentLength<=0)throw new IOException("Unexpected file response");
        bool cached=folder==null;
        folder=cached?CacheDir():Path.GetFullPath(folder);
        Directory.CreateDirectory(folder);
        string dest=Path.Combine(folder,m.Groups[1].Value),tmp=Path.Combine(folder,Path.GetRandomFileName());
        string status="saved";
        using(var output=new FileStream(tmp,FileMode.CreateNew,FileAccess.Write)){
            try{using(var input=response.GetResponseStream())input.CopyTo(output);}
            catch{output.Close();File.Delete(tmp);throw;}
        }
        try{
            if(new FileInfo(tmp).Length!=response.ContentLength)throw new IOException("Incomplete transfer");
            var digest=Hash(tmp);
            if(cached)dest=Path.Combine(folder,"asset-"+id+"-"+cmd+"-"+digest+".jpg");
            if(File.Exists(dest)){
                if(Hash(dest)!=digest)throw new IOException("Different file already exists: "+dest);
                status="unchanged";
            }else File.Move(tmp,dest);
            if(cached)File.SetLastWriteTimeUtc(dest,DateTime.UtcNow);
            if(!silent)Console.WriteLine(json.Serialize(new {id=id,path=dest,bytes=response.ContentLength,sha256=digest,status=status}));
            return dest;
        }finally{if(File.Exists(tmp))File.Delete(tmp);}
    }
    static bool SafePart(string part){
        return part.Length>0 && !part.EndsWith(".") && !part.EndsWith(" ")
            && part.IndexOfAny(Path.GetInvalidFileNameChars())<0
            && !Regex.IsMatch(part.Split('.')[0],@"\A(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])\z",RegexOptions.IgnoreCase);
    }
    static void CheckOriginal(Dictionary<string,object> data){
        var path=(string)data["path"];
        object registered;
        data.TryGetValue("root",out registered);
        string root=Environment.GetEnvironmentVariable("ASSETHUB_SHARE_ROOT");
        if(String.IsNullOrEmpty(root))root=registered as string ?? @"\\fileserver\assets\素材";
        root=root.TrimEnd('\\');
        if(!root.StartsWith(@"\\",StringComparison.Ordinal)||root.Substring(2).Split('\\').Length<2)
            throw new Exception("Invalid share root");
        foreach(string part in root.Substring(2).Split('\\'))
            if(!SafePart(part))throw new Exception("Invalid share root");
        root+=@"\";
        if(!path.StartsWith(root,StringComparison.OrdinalIgnoreCase)||!Regex.IsMatch(path,@"\.(jpg|jpeg|png|gif|webp|bmp|heic|heif|tif|tiff|avif|mp4|mov|m4v|mkv|avi|webm|wmv|flv|mpg|mpeg)\z",RegexOptions.IgnoreCase))
            throw new Exception("Unexpected share or file type");
        foreach(string part in path.Substring(root.Length).Split('\\'))
            if(!SafePart(part))throw new Exception("Invalid path");
        using(var f=File.OpenRead(path)){
            if(f.Length!=Convert.ToInt64(data["bytes"])||f.ReadByte()<0)throw new Exception("Original size changed or empty");
        }
    }
    static void ShowOriginal(string body,string cmd,bool dry){
        var data=json.Deserialize<Dictionary<string,object>>(body);
        CheckOriginal(data);
        var path=(string)data["path"];
        if(!dry){
            if(cmd=="open")Process.Start(new ProcessStartInfo(path){UseShellExecute=true,Verb="open"});
            else Process.Start(new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"explorer.exe"),"/select,\""+path+"\""){UseShellExecute=false});
        }
        data["action"]=cmd;data["launched"]=!dry;
        Console.WriteLine(json.Serialize(data));
    }
static void Collect(List<string> args){
        bool check=args.Remove("--check"), markdown=false;
        var ids=new List<string>();
        for(int i=1;i<args.Count;i++){
            if(args[i]=="--format" && i+1<args.Count){
                string format=args[++i];
                if(format!="json" && format!="markdown")throw new ArgumentException("Invalid format");
                markdown=format=="markdown";
                continue;
            }
            int id;
            if(!int.TryParse(args[i],out id)||id<=0)throw new ArgumentException("Invalid ID");
            ids.Add(id.ToString());
        }
        if(ids.Count<1||ids.Count>100)throw new ArgumentException("Expected 1 to 100 IDs");
        Dictionary<string,object> data;
        using(var res=Open("/api/v1/collect?ids="+String.Join(",",ids),null))
        using(var reader=new StreamReader(res.GetResponseStream(),Encoding.UTF8))
            data=json.Deserialize<Dictionary<string,object>>(reader.ReadToEnd());
        var items=(System.Collections.IEnumerable)data["items"];
        var rows=new List<Dictionary<string,object>>();
        foreach(Dictionary<string,object> row in items)rows.Add(row);
        System.Threading.Tasks.Parallel.ForEach(rows,new System.Threading.Tasks.ParallelOptions{MaxDegreeOfParallelism=4},row=>{
            int id=Convert.ToInt32(row["id"]);
            string status=(string)row["status"];
            row["access"]=status=="ok"?"not_checked":status;
            if(status=="unavailable")return;
            if(check&&status=="ok"){
                try{CheckOriginal(row);row["access"]="readable";}
                catch(Exception){row["access"]="unreadable";}
            }
            try{
                using(var res=Open("/api/v1/assets/"+id+"/preview",null))
                    row["preview"]=Save(res,null,id,"preview",true);
            }catch(Exception ex){row["preview_error"]=ex.Message;}
        });
        if(!markdown){Console.WriteLine(json.Serialize(data));return;}
        foreach(var row in rows){
            Console.WriteLine("### #"+row["id"]+"\n");
            if(row.ContainsKey("preview")){
                string path=((string)row["preview"]).Replace('\\','/').Replace("%","%25").Replace("#","%23").Replace(" ","%20");
                Console.WriteLine("![#"+row["id"]+"](<"+path+">)\n");
            }else Console.WriteLine("预览不可用\n");
            if(row.ContainsKey("type")&&(string)row["type"]=="video"){
                var points=new List<string>();
                foreach(Dictionary<string,object> frame in (System.Collections.IEnumerable)row["frames"])
                    if(frame["seconds"]!=null)points.Add(Convert.ToString(frame["seconds"],System.Globalization.CultureInfo.InvariantCulture)+"s");
                Console.WriteLine((points.Count==0?"缺少采样时间":"采样点 "+String.Join(" / ",points))+"\n");
            }
            Console.WriteLine(row.ContainsKey("link")?row["link"]:row["status"]);
            if((string)row["access"]=="unreadable")Console.WriteLine("\n当前账号无法读取原件");
            Console.WriteLine();
        }
    }

    static int Main(string[] args){
        Console.OutputEncoding=new UTF8Encoding(false);
        try{
            var a=new List<string>(args);
            a.RemoveAll(s=>s=="--json");
            if(a.Contains("--version")){Console.WriteLine("AssetHub CLI 1.8.0");return 0;}
            if(a.Count==0||a.Contains("--help")||a.Contains("-h")){
                Console.WriteLine("assethub health | cache clean | tags list|summary | categories | attributes | observed | collect ID [ID ...] [--format markdown|json] [--check] | search [filters] [--strict] [--allow-external] [--descendants] [--exclude ID,ID] [--distinct file|product|style] [--board|--full] | path ID [ID ...] | open ID | reveal ID [--dry-run] | group ID | get ID | sources ID | logs ID | vector ID | preview ID [--at seconds|--frame N|--cover] | download ID [--source N]\n--output DIR (-o) for files. Previews default to a 7-day cache. JSON output by default.\nAuto uses cached embeddings unless --allow-external is supplied.\nFilters: --"+Keys.Replace(" "," --")+"\nExample: assethub search --item 牛仔裤 --color 蓝色 --json");return 0;
            }
            if(a.Count==2&&a[0]=="cache"&&a[1]=="clean"){Clean(true);return 0;}
            try{Clean(false);}catch(IOException){}catch(UnauthorizedAccessException){}
            if(a[0]=="collect"){Collect(a);return 0;}
            var config=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"assethub.settings.json");
            string folder=".";int limit=10;
            if(File.Exists(config)){
                var cfg=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(config));
                limit=Convert.ToInt32(cfg["limit"]);folder=(string)cfg["output"];
                if(limit<1||limit>100||!(folder=="assets"||folder=="downloads"||folder=="."))throw new Exception("Invalid CLI settings");
            }
            if(a[0]=="preview"||a[0]=="search")folder=null;
            bool dry=false,board=false;byte[] image=null; string cmd=a[0],url="/api/v1/assets";int id=0;
            if(cmd=="health"&&a.Count==1)url="/health";
            else if(cmd=="tags"&&a.Count==2&&a[1]=="list")url="/api/v1/tags";
            else if(cmd=="tags"&&a.Count==2&&a[1]=="summary")url="/api/v1/tags/summary";
            else if(cmd=="categories"||cmd=="attributes"||cmd=="observed"){
                var query=new List<string>();
                for(int i=1;i<a.Count;i+=2){
                    if(i+1>=a.Count||!a[i].StartsWith("--"))throw new Exception("Missing dictionary option");
                    query.Add(Uri.EscapeDataString(a[i].Substring(2).Replace("-","_"))+"="+Uri.EscapeDataString(a[i+1]));
                }
                url=(cmd=="observed"?"/api/v1/tags/":"/api/v1/taxonomy/")+cmd+"?"+String.Join("&",query);
            }
            else if(cmd=="path"||cmd=="open"||cmd=="reveal"){
                if(cmd!="path")dry=a.Remove("--dry-run");
                long source=0;
                var ids=new List<string>();
                for(int i=1;i<a.Count;i++){
                    if(a[i]=="--source"&&source==0&&i+1<a.Count){
                        if(!long.TryParse(a[++i],out source)||source<=0)throw new Exception("Invalid source");
                    }else{
                        if(!Int32.TryParse(a[i],out id)||id<=0)throw new Exception("Invalid ID");
                        ids.Add(id.ToString());
                    }
                }
                if(ids.Count<1||ids.Count>100||(ids.Count>1&&(cmd!="path"||source!=0)))throw new Exception("Expected one ID or up to 100 for path");
                url+=ids.Count==1?"/"+ids[0]+"/path"+(source==0?"":"?source="+source):"/paths?ids="+String.Join(",",ids);
            }
            else if(cmd=="search"){
                var query=new List<string>();
                foreach(var flag in new[]{"strict","allow-external","descendants"})
                    if(a.Remove("--"+flag))query.Add(flag.Replace("-","_")+"=true");
                board=a.Remove("--board");
                if(board)query.Add("board=true");
                if(a.Remove("--full"))query.Add("full=true");
                var keys=new HashSet<string>(Keys.Split(' '));
                for(int i=1;i<a.Count;i+=2){
                    if(board&&(a[i]=="-o"||a[i]=="--output")&&i+1<a.Count){folder=a[i+1];continue;}
                    if(i+1>=a.Count||!a[i].StartsWith("--")||!keys.Contains(a[i].Substring(2)))throw new Exception("Invalid search option: "+a[i]);
                    var k=a[i].Substring(2);
                    if(k!="wear"&&k!="attributes"&&k!="prefer")keys.Remove(k);
                    if(k=="image"){
                        using(var file=File.OpenRead(a[i+1])){
                            if(file.Length<1||file.Length>16777216)throw new Exception("Expected a local image up to 16 MiB");
                            using(var reader=new BinaryReader(file))image=reader.ReadBytes((int)file.Length);
                        }
                        url="/api/v1/search/image";
                        continue;
                    }
                    query.Add(k.Replace("-","_")+"="+Uri.EscapeDataString(a[i+1]));
                }
                if(keys.Contains("mode"))query.Add("mode=auto");
                if(keys.Contains("limit"))query.Add("limit="+limit);
                url+="?"+String.Join("&",query);
            }else if((cmd=="group"||cmd=="get"||cmd=="sources"||cmd=="logs"||cmd=="vector"||cmd=="preview"||cmd=="download")&&a.Count>=2&&Int32.TryParse(a[1],out id)&&id>0){
                url+="/"+id;
                if(cmd!="get")url+="/"+cmd;
                if(cmd=="preview"&&a.Remove("--cover"))url+="?cover=true";
                bool source=false,output=false;
                for(int i=2;i<a.Count;i+=2){
                    long sid;
                    if(i+1>=a.Count)throw new Exception("Missing option value");
                    if(cmd=="preview"&&(a[i]=="--at"||a[i]=="--frame")&&!url.Contains("?")){
                        url+="?"+a[i].Substring(2)+"="+Uri.EscapeDataString(a[i+1]);
                    }else if(!source&&cmd=="download"&&a[i]=="--source"&&long.TryParse(a[i+1],out sid)&&sid>=0){
                        source=true;url+="?source="+sid;
                    }else if(!output&&(cmd=="preview"||cmd=="download")&&(a[i]=="-o"||a[i]=="--output")){
                        output=true;folder=a[i+1];
                    }else throw new Exception("Invalid file option");
                }
            }else throw new Exception("Invalid arguments. Run assethub --help");
            using(var res=Open(url,image)){
                if(res.StatusCode!=HttpStatusCode.OK)throw new Exception("HTTP "+(int)res.StatusCode);
                if(board&&res.ContentType.StartsWith("image/jpeg"))Save(res,folder,0,"board");
                else if(cmd=="preview"||cmd=="download")Save(res,folder,id,cmd);
                else using(var reader=new StreamReader(res.GetResponseStream(),Encoding.UTF8)){
                    string body=reader.ReadToEnd();
                    if(cmd=="open"||cmd=="reveal")ShowOriginal(body,cmd,dry);
                    else Console.WriteLine(body);
                }
            }
            return 0;
        }catch(Exception e){Console.Error.WriteLine(json.Serialize(new {error=e.Message}));return 1;}
    }
}
