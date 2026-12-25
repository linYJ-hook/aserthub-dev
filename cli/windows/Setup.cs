using System;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Drawing;
using System.Windows.Forms;
using System.Reflection;
using System.Runtime.InteropServices;
using Microsoft.Win32;
[assembly: AssemblyTitle("AssetHub Setup")]
[assembly: AssemblyVersion("1.2.0.0")]

class Setup {
#if SKILL
    static bool skillOnly=true;
#else
    static bool skillOnly=false;
#endif
    static readonly string[] Modules={"search","outfit","similar","same-style","delivery","video","diagnostics"};
    static string rules=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),".assethub","skills","assethub");
    static string bin=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","AssetHub","bin");
#if WORKBUDDY
    const string host="WorkBuddy";
    static string skill=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),".workbuddy","skills","assethub");
#else
    const string host="Codex";
    static string skill=Path.Combine(Environment.GetEnvironmentVariable("CODEX_HOME")??Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),".codex"),"skills","assethub");
#endif
    static byte[] Resource(string key){
        using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream(key))
        using(var buf=new MemoryStream()){
            stream.CopyTo(buf);return buf.ToArray();
        }
    }
    static void Write(string folder,string file,byte[] data){
        Directory.CreateDirectory(folder);
        string dest=Path.Combine(folder,file);
        if(File.Exists(dest)){
            if(Convert.ToBase64String(File.ReadAllBytes(dest))==Convert.ToBase64String(data))return;
            File.Copy(dest,dest+"."+DateTime.Now.ToString("yyyyMMddHHmmssfff")+".bak");
        }
        File.WriteAllBytes(dest,data);
    }
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]
    static extern IntPtr SendMessageTimeout(IntPtr window,uint message,IntPtr w,string text,uint flags,uint timeout,out IntPtr result);
    static void AddPath(){
        using(var key=Registry.CurrentUser.CreateSubKey("Environment")){
            var path=(string)key.GetValue("Path","",RegistryValueOptions.DoNotExpandEnvironmentNames);
            foreach(var segment in path.Split(';'))if(String.Equals(Environment.ExpandEnvironmentVariables(segment.Trim().Trim('"')).TrimEnd('\\'),bin,StringComparison.OrdinalIgnoreCase))return;
            var kind=key.GetValue("Path")==null?RegistryValueKind.ExpandString:key.GetValueKind("Path");
            key.SetValue("Path",bin+";"+path,kind);
        }
        IntPtr result;
        SendMessageTimeout(new IntPtr(65535),26,IntPtr.Zero,"Environment",2,2000,out result);
    }
    static void Install(bool withSkill,int limit,string output,bool updatePath){
        if(!skillOnly){
            Write(bin,"assethub.exe",Resource("cli"));
            Write(bin,"assethub.settings.json",Encoding.UTF8.GetBytes("{\"limit\":"+limit+",\"output\":\""+output+"\"}"));
            if(updatePath)AddPath();
        }
        if(withSkill){
            foreach(var name in Modules){
                var folder=Path.Combine(rules,"references");
                if(!File.Exists(Path.Combine(folder,name+".md")))Write(folder,name+".md",Resource("ref."+name));
            }
            var core=Path.Combine(rules,"COMMON.md");
            bool seed=!File.Exists(core);
            if(!seed)using(var sha=System.Security.Cryptography.SHA256.Create()){
                var hash=BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(core))).Replace("-","").ToLowerInvariant();
                seed=hash=="8c1b00c030821fb92fa5c8810df63f98f4da675477ecc2cb10be3ca8892cc756";
            }
            if(seed)Write(rules,"COMMON.md",Resource("rules"));
            Write(skill,"SKILL.md",Resource("skill"));
        }
    }
    static Label Text(string text,int x,int y,int w,int h){
        return new Label{Text=text,Left=x,Top=y,Width=w,Height=h,AutoEllipsis=true};
    }
    [STAThread]
    static int Main(string[] args){
        var m=Regex.Match(Application.ExecutablePath,@"-([1-9]\d?|100)-(current|assets|downloads)(?: \(\d+\))?\.exe$",RegexOptions.IgnoreCase);
        int limit=m.Success?int.Parse(m.Groups[1].Value):10;
        string dir=m.Success?m.Groups[2].Value.ToLowerInvariant():"current";
        if(args.Length>=1&&args[0]=="--check-package"){
            // Exercise the same install routine with a synthetic Windows profile.
            if(args.Length>2)return 2;
            string temp=args.Length==2?Path.GetFullPath(args[1]):Path.Combine(Path.GetTempPath(),"AssetHub-"+Guid.NewGuid().ToString("N"));
            rules=Path.Combine(temp,".assethub","skills","assethub");
            bin=Path.Combine(temp,"AppData","Local","Programs","AssetHub","bin");
#if WORKBUDDY
            skill=Path.Combine(temp,".workbuddy","skills","assethub");
#else
            skill=Path.Combine(temp,".codex","skills","assethub");
#endif
            Install(true,limit,dir=="current"?".":dir,false);
            foreach(var name in Modules)if(!File.Exists(Path.Combine(rules,"references",name+".md")))return 1;
            return File.Exists(Path.Combine(rules,"COMMON.md"))&&File.Exists(Path.Combine(skill,"SKILL.md"))&&(skillOnly||File.Exists(Path.Combine(bin,"assethub.exe")))?0:1;
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        var form=new Form{Text="AssetHub",Font=new Font("Microsoft YaHei UI",10),ClientSize=new Size(530,skillOnly?260:350),
            BackColor=Color.White,FormBorderStyle=FormBorderStyle.FixedDialog,MaximizeBox=false,StartPosition=FormStartPosition.CenterScreen,
            AutoScaleMode=AutoScaleMode.Dpi,AutoScaleDimensions=new SizeF(96,96)};
        var title=Text(skillOnly?"安装 AssetHub · "+host+" Skill":"安装 AssetHub CLI",24,22,480,42);
        title.Font=new Font(form.Font.FontFamily,16,FontStyle.Bold);
        var number=new NumericUpDown{Left=26,Top=167,Width=130,Minimum=1,Maximum=100,Value=limit};
        var folders=new ComboBox{Left=210,Top=167,Width=220,DropDownStyle=ComboBoxStyle.DropDownList};
        folders.Items.AddRange(new object[]{"当前目录","./assets","./downloads"});
        folders.SelectedIndex=dir=="assets"?1:dir=="downloads"?2:0;
        var check=new CheckBox{Left=24,Top=211,Width=470,Height=30,Text="同时安装 Codex Skill（当前用户）",Checked=skillOnly};
        form.Controls.AddRange(new Control[]{title,Text(skillOnly?"安装到当前用户的 "+host+" 技能目录，需要已安装 CLI。":"仅为当前用户安装并添加到用户 PATH，无需 Python。",24,70,480,24),
            Text(skillOnly?skill:bin,24,98,485,37)});
        if(!skillOnly)form.Controls.AddRange(new Control[]{number,folders,check,Text("每次返回条数",24,140,150,24),Text("默认保存位置",208,140,250,24)});
        form.Controls.Add(Text("若目标文件不同，安装前会在原目录备份旧文件。",24,skillOnly?145:247,490,30));
        var ok=new Button{Text="安装",Left=390,Top=form.ClientSize.Height-58,Width=112,Height=36,BackColor=Color.FromArgb(79,70,229),ForeColor=Color.White,FlatStyle=FlatStyle.Flat};
        var cancel=new Button{Text="取消",Left=275,Top=ok.Top,Width=100,Height=36,DialogResult=DialogResult.Cancel};
        form.Controls.AddRange(new Control[]{ok,cancel});
        form.CancelButton=cancel;
        ok.Click+=delegate{
            try{
                Install(check.Checked,(int)number.Value,new[]{".","assets","downloads"}[folders.SelectedIndex],true);
                MessageBox.Show(form,(skillOnly?"":"请打开新终端，运行 assethub health 验证连接。\n")+(check.Checked?"请重启 "+host+" 后在新会话中使用技能。":""),"安装完成");
                form.DialogResult=DialogResult.OK;
            }catch(Exception e){MessageBox.Show(form,e.Message,"安装未完成",MessageBoxButtons.OK,MessageBoxIcon.Error);}
        };
        return form.ShowDialog()==DialogResult.OK?0:1;
    }
}
