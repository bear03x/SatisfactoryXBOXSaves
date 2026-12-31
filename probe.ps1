$ErrorActionPreference='Continue'; $ProgressPreference='SilentlyContinue'
$t=(New-Item -ItemType Directory -Force "$env:RUNNER_TEMP\it is a test").FullName
Invoke-WebRequest https://www.nuget.org/api/v2/package/SQLitePCLRaw.lib.e_sqlite3/2.1.10 -OutFile "$t\s.zip" -UseBasicParsing
Expand-Archive "$t\s.zip" "$t\s"; Copy-Item "$t\s\runtimes\win-x64\native\e_sqlite3.dll" "$t\x64.dll"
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
  Add-Content "$PSScriptRoot\trace.txt" "arch=$env:PROCESSOR_ARCHITECTURE emulated=$Emulated package=$sb"
  if ($k::LoadLibraryW("$PSScriptRoot\x64.dll") -eq 0) { [Runtime.InteropServices.Marshal]::ThrowExceptionForHR([Runtime.InteropServices.Marshal]::GetHRForLastWin32Error()) }
  $result.ok=$true; $result.stage='reached the Xbox sign-in'; Save-Result; return
'@
($b.Substring(0,$i)+$fake+"`n"+$b.Substring($k)) | Set-Content "$t\broker.ps1"
(Get-Content "$t\launch.ps1" -Raw).Replace("'Microsoft.GamingApp_8wekyb3d8bbwe'","'$($pkg.PackageFamilyName)'").Replace('Microsoft.GamingApp','Probe.App').Replace('Microsoft.Xbox.App','App') | Set-Content "$t\launch.ps1"
@{mode='scan';output="$t\out.json";progress="$t\p.txt"} | ConvertTo-Json | Set-Content "$t\q.req"
function Try-It($label,$machine){ "== $label"; Remove-Item "$t\out.json","$t\trace.txt" -ErrorAction SilentlyContinue
 $ps="$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
 $p=Start-Process cmd.exe "/d /s /c `"start `"`" /b /wait $machine `"$ps`" -NoProfile -ExecutionPolicy Bypass -File `"$t\launch.ps1`" -Broker `"$t\broker.ps1`" -Request `"$t\q.req`" -Output `"$t\out.json`"`"" -PassThru -WindowStyle Hidden
 for($x=0;$x -lt 60 -and -not (Test-Path "$t\out.json");$x++){Start-Sleep -Milliseconds 500}
 Get-Content "$t\trace.txt" -ErrorAction SilentlyContinue; if(Test-Path "$t\out.json"){Get-Content "$t\out.json"}else{'NO ANSWER'} }
Try-It 'with the fix, started from an x64 program like the app' '/machine amd64'
(Get-Content "$t\broker.ps1" -Raw).Replace('(Invoke-Emulated)','$false') | Set-Content "$t\broker.ps1"
Try-It 'without the fix' '/machine amd64'
exit 0
