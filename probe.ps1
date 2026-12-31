$ErrorActionPreference='Continue'; $ProgressPreference='SilentlyContinue'
$t=(New-Item -ItemType Directory -Force "$env:RUNNER_TEMP\it is a test").FullName
Invoke-WebRequest https://www.nuget.org/api/v2/package/SQLitePCLRaw.lib.e_sqlite3/2.1.10 -OutFile "$t\s.zip" -UseBasicParsing
Expand-Archive "$t\s.zip" "$t\s"; Copy-Item "$t\s\runtimes\win-x64\native\e_sqlite3.dll" "$t\x64.dll"; Copy-Item "$t\s\runtimes\win-arm64\native\e_sqlite3.dll" "$t\arm64.dll"
python -c "import broker,sys; open(sys.argv[1]+r'\real.ps1','w').write(broker.BROKER); open(sys.argv[1]+r'\launch.ps1','w').write(broker.LAUNCH)" "$t"
# fake x64 packaged app, registered from loose files
reg add "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock" /t REG_DWORD /f /v AllowDevelopmentWithoutDevLicense /d 1 | Out-Null
$app=(New-Item -ItemType Directory -Force "$t\app").FullName
Copy-Item assets\icon-256.png "$app\i.png"
'class H{static void Main(){}}' | Set-Content "$t\h.cs"
& "$env:SystemRoot\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 "/out:$app\h.exe" "$t\h.cs"
@'
<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10" xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10" xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities" IgnorableNamespaces="uap rescap">
<Identity Name="Probe.App" Publisher="CN=Probe" Version="1.0.0.0" ProcessorArchitecture="x64"/>
<Properties><DisplayName>Probe</DisplayName><PublisherDisplayName>Probe</PublisherDisplayName><Logo>i.png</Logo></Properties>
<Dependencies><TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.17763.0" MaxVersionTested="10.0.26100.0"/></Dependencies>
<Resources><Resource Language="en-us"/></Resources>
<Applications><Application Id="App" Executable="h.exe" EntryPoint="Windows.FullTrustApplication"><uap:VisualElements DisplayName="Probe" Description="Probe" BackgroundColor="transparent" Square150x150Logo="i.png" Square44x44Logo="i.png"/></Application></Applications>
<Capabilities><rescap:Capability Name="runFullTrust"/></Capabilities></Package>
'@ | Set-Content "$app\AppxManifest.xml"
Add-AppxPackage -Register "$app\AppxManifest.xml"
$pkg=Get-AppxPackage Probe.App; "package: $($pkg.PackageFamilyName) $($pkg.Architecture)"
# the real broker, with the Xbox sign-in swapped for loading an Intel-only DLL
$b=[IO.File]::ReadAllText("$t\real.ps1") -replace "`r",""
$i=$b.IndexOf("  `$asTask = "); $j=$b.IndexOf("  `$result.stage = 'signin'"); $k=$b.IndexOf("  `$user    = Await-Native")
$fake=@'
  $result.stage = 'signin'
  $k=Add-Type -PassThru -Name K -Namespace P -MemberDefinition '[DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] public static extern IntPtr LoadLibraryW(string p); [DllImport("kernel32.dll",CharSet=CharSet.Unicode)] public static extern int GetCurrentPackageFullName(ref int n, System.Text.StringBuilder s);'
  $n=300; $sb=New-Object Text.StringBuilder 300; $null=$k::GetCurrentPackageFullName([ref]$n,$sb)
  Add-Content "DIR\trace.txt" "arch=$env:PROCESSOR_ARCHITECTURE again=$Again package=$sb"
  if ($k::LoadLibraryW("DIR\test.dll") -eq 0) { [Runtime.InteropServices.Marshal]::ThrowExceptionForHR([Runtime.InteropServices.Marshal]::GetHRForLastWin32Error()) }
  $result.ok=$true; $result.stage='reached the Xbox sign-in'; Save-Result; return
'@
($b.Substring(0,$i)+$fake+"`n"+$b.Substring($k)) | Set-Content "$t\broker.ps1"
(Get-Content "$t\launch.ps1" -Raw).Replace("'Microsoft.GamingApp_8wekyb3d8bbwe'","'$($pkg.PackageFamilyName)'").Replace('Microsoft.GamingApp','Probe.App').Replace('Microsoft.Xbox.App','App') | Set-Content "$t\launch.ps1"
@{mode='scan';output="$t\out.json";progress="$t\p.txt"} | ConvertTo-Json | Set-Content "$t\q.req"
(Get-Content "$t\broker.ps1" -Raw).Replace('DIR',$t) | Set-Content "$t\broker.ps1"
(Get-Content "$t\broker.ps1" -Raw).Replace('(Invoke-OtherKind)','$false') | Set-Content "$t\nofix.ps1"
@"
import sys, json, pathlib, platform
import broker, xboxcloud as xc
t = pathlib.Path(sys.argv[1])
broker.BROKER = (t / sys.argv[2]).read_text(encoding='utf-8-sig'); broker.LAUNCH = (t / 'launch.ps1').read_text(encoding='utf-8-sig')
xc.SILENCE = 20
try: print(xc.call('scan'))
except xc.CloudError as e: print('ERROR SHOWN:', e, json.dumps(e.details))
"@ | Set-Content run.py -Encoding ascii
python -c "import sysconfig;print('app is', sysconfig.get_platform())"
foreach ($dll in 'x64','arm64') { Copy-Item "$t\$dll.dll" "$t\test.dll" -Force
  foreach ($b in 'nofix.ps1','broker.ps1') { "== Xbox app file is $dll, script $b"; Remove-Item "$t\trace.txt" -ErrorAction SilentlyContinue; python run.py $t $b; Get-Content "$t\trace.txt" -ErrorAction SilentlyContinue } }
"== started as a native ARM program (x64 file)"; Copy-Item "$t\x64.dll" "$t\test.dll" -Force; Remove-Item "$t\trace.txt" -ErrorAction SilentlyContinue
@{mode='scan';output="$t\o9.json";progress="$t\p.txt"} | ConvertTo-Json | Set-Content "$t\q.req"
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$t\broker.ps1" -Request "$t\q.req"; Get-Content "$t\trace.txt","$t\o9.json"
exit 0
