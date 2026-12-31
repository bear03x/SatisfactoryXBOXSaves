$ErrorActionPreference='Continue'
$ps="$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
$t=(New-Item -ItemType Directory -Force "$env:RUNNER_TEMP\p").FullName
@'
param($Out)
$k=Add-Type -PassThru -Name K -Namespace P -MemberDefinition '[DllImport("kernel32.dll",SetLastError=true)] public static extern bool GetProcessInformation(IntPtr h,int c,byte[] b,int n); [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode)] public static extern IntPtr LoadLibraryW(string p); [DllImport("kernel32.dll")] public static extern IntPtr GetCurrentProcess();'
$b=New-Object byte[] 8; $null=$k::GetProcessInformation($k::GetCurrentProcess(),9,$b,8)
$m='{0:x4}' -f [BitConverter]::ToUInt16($b,0)
$dll=(Get-ChildItem 'C:\Program Files' -Recurse -Filter vcruntime140*.dll -ErrorAction SilentlyContinue | Select-Object -First 0)
$h=$k::LoadLibraryW("$PSScriptRoot\x64.dll"); $e=[Runtime.InteropServices.Marshal]::GetLastWin32Error()
"machine=$m arch=$env:PROCESSOR_ARCHITECTURE x64dll=$($h -ne 0) err=$e clr=$([Environment]::Version) dir=$([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory())" | Set-Content $Out
'@ | Set-Content "$t\who.ps1"
# a real x64-only native DLL
nuget install Microsoft.Data.Sqlite -Version 1 2>$null | Out-Null
Invoke-WebRequest https://www.nuget.org/api/v2/package/SQLitePCLRaw.lib.e_sqlite3/2.1.10 -OutFile "$t\s.zip" -UseBasicParsing
Expand-Archive "$t\s.zip" "$t\s"; Copy-Item "$t\s\runtimes\win-x64\native\e_sqlite3.dll" "$t\x64.dll"
[Environment]::OSVersion.VersionString
& $ps -NoProfile -ExecutionPolicy Bypass -File "$t\who.ps1" "$t\1.txt"; "native:"; Get-Content "$t\1.txt"
cmd /c "start /wait /b /machine amd64 $ps -NoProfile -ExecutionPolicy Bypass -File $t\who.ps1 $t\2.txt"; "start /machine amd64: exit $LASTEXITCODE"; Get-Content "$t\2.txt"
"from an x64 process:"; cmd /c "start /wait /b /machine amd64 cmd /c $ps -NoProfile -ExecutionPolicy Bypass -File $t\who.ps1 $t\3.txt"; Get-Content "$t\3.txt"
# host compiled on the spot
@'
using System; using System.Management.Automation; using System.Management.Automation.Runspaces;
class H { static int Main(string[] a){ using(var p=PowerShell.Create()){ var s=InitialSessionState.CreateDefault(); s.ExecutionPolicy=Microsoft.PowerShell.ExecutionPolicy.Bypass; p.Runspace=RunspaceFactory.CreateRunspace(s); p.Runspace.Open(); p.AddCommand(a[0]).AddArgument(a[1]); p.Invoke(); return 0; } } }
'@ | Set-Content "$t\h.cs"
$sma=[PSObject].Assembly.Location
& "$env:SystemRoot\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /platform:x64 /out:$t\h.exe /r:$sma "$t\h.cs"
& "$t\h.exe" "$t\who.ps1" "$t\4.txt"; "x64 host: exit $LASTEXITCODE"; Get-Content "$t\4.txt"
"appx:"; Get-AppxPackage Microsoft.GamingApp | Select-Object Version,Architecture,InstallLocation | Format-List
Get-Command Invoke-CommandInDesktopPackage | Format-List Name,Source
exit 0
