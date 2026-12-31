"""The PowerShell that talks to Xbox cloud storage through the Xbox app. Kept as text so the
built .exe needs no extra files.

Copyright (C) 2026 bear03x. GNU GPL v3; see LICENSE. The Xbox app identity and the upload steps
are derived from Save Garage by LotteWS (github.com/NotHGM/save-garage), GNU GPL v3.
"""

BROKER = r'''# Satisfactory Xbox cloud broker. Copyright (C) 2026 bear03x. GNU GPL v3; see LICENSE.
# The Xbox app identity and the upload steps are derived from Save Garage by LotteWS
# (github.com/NotHGM/save-garage), GNU GPL v3.
#
# Runs INSIDE the Xbox app's package, under Windows PowerShell 5.1. The request file says what to do:
#   scan     : list every save with the start of its file, and fetch the blueprint file (read-only)
#   download : fetch the named containers to files (read-only)
#   upload   : replace ONE container, only if the cloud still holds the copy that was backed up
param([Parameter(Mandatory=$true)][string]$Request, [switch]$Again)

$ErrorActionPreference = 'Stop'
$rq = [IO.File]::ReadAllText($Request, [Text.Encoding]::UTF8) | ConvertFrom-Json
$Mode = [string]$rq.mode; $Output = [string]$rq.output; $Terms = 'satisfactory'
$Container = [string]$rq.container; $SavPath = [string]$rq.new_file; $BackupPath = [string]$rq.backup; $ExpectedSha = [string]$rq.expected_sha
$result = [ordered]@{ ok = $false; mode = $Mode; stage = 'start'; wrote_to_cloud = $false }
function Save-Result {
  $tmp = $Output + '.part'
  [IO.File]::WriteAllText($tmp, ($script:result | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))
  [IO.File]::Move($tmp, $Output)   # the app never sees a half-written file
}
# ARM Windows (such as Parallels on a Mac) runs both ARM and Intel (x64) programs, but an Intel PowerShell can't
# load an ARM Xbox app's files, or the other way round. This runs the same request again as the other kind.
# True if it answered. An Intel or AMD PC has no other kind, so nothing happens there.
function Invoke-OtherKind {
  $pc = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment').PROCESSOR_ARCHITECTURE
  if ($pc -ne 'ARM64') { return $false }
  if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { $kind = 'amd64' } else { $kind = 'arm64' }
  $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
  $a = '/d /s /c "start "" /b /wait /machine ' + $kind + ' "' + $ps + '" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
    $PSCommandPath + '" -Request "' + $Request + '" -Again"'
  try { Start-Process (Join-Path $env:SystemRoot 'System32\cmd.exe') $a -WindowStyle Hidden -Wait } catch {}
  return [IO.File]::Exists($Output)
}
function Say([string]$text) { try { [IO.File]::WriteAllText([string]$rq.progress, $text) } catch {} }
function Enc([string]$n) { return [Uri]::EscapeDataString($n).Replace('%2C',',').Replace('%2c',',').Replace('%2E','.').Replace('%5F','_').Replace('%2D','-') }
function Sha([byte[]]$b) { $h=[Security.Cryptography.SHA256]::Create(); try { return ([BitConverter]::ToString($h.ComputeHash($b))).Replace('-','').ToLowerInvariant() } finally { $h.Dispose() } }


try {
  Say 'Signing in through the Xbox app...'
  Add-Type -AssemblyName System.Runtime.WindowsRuntime
  Add-Type -AssemblyName System.Net.Http

  $asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 } |
    Select-Object -First 1
  function Await-Native($op, $rt) { $t = $asTask.MakeGenericMethod($rt).Invoke($null, @($op)); if (-not $t.Wait(30000)) { throw 'Xbox authentication timed out' }; return $t.Result }

  $initType    = [Type]::GetType('Microsoft.GamePlatform.Services.Identity.XboxAuthInitializationArgs, Microsoft.GamePlatform.Services, ContentType=WindowsRuntime', $true)
  $managerType = [Type]::GetType('Microsoft.GamePlatform.Services.Identity.XboxAuthManager, Microsoft.GamePlatform.Services, ContentType=WindowsRuntime', $true)
  $userType    = [Type]::GetType('Microsoft.GamePlatform.Services.Identity.User, Microsoft.GamePlatform.Services, ContentType=WindowsRuntime', $true)
  $requestType = [Type]::GetType('Microsoft.GamePlatform.Services.Identity.TokenRequest, Microsoft.GamePlatform.Services, ContentType=WindowsRuntime', $true)
  $tokenType   = [Type]::GetType('Microsoft.GamePlatform.Services.Identity.TokenRequestResult, Microsoft.GamePlatform.Services, ContentType=WindowsRuntime', $true)

  $result.stage = 'signin'
  $init    = [Activator]::CreateInstance($initType, [object[]]@('000000004424da1f', [uint32]704208617))
  $manager = [Activator]::CreateInstance($managerType, [object[]]@($init))
  $user    = Await-Native ($manager.TryAddDefaultUserSilentlyAsync()) $userType
  if ($null -eq $user -or -not [string]$user.XuidStr) { throw 'No Xbox app account is signed in' }
  $xuid = [string]$user.XuidStr
  $result.gamertag = [string]$user.Gamertag
  # Save IDs are the same on every account, so never act on an account other than the one on screen.
  if ($rq.account -and [string]$rq.account -ne $result.gamertag) { throw "ACCOUNT_CHANGED" }

  $handler = [System.Net.Http.HttpClientHandler]::new(); $handler.AllowAutoRedirect=$false; $handler.UseCookies=$false; $handler.UseProxy=$false
  $client = [System.Net.Http.HttpClient]::new($handler); $client.Timeout = [TimeSpan]::FromSeconds(120)

  # Signed request to *.xboxlive.com (via the Xbox app). Returns status, bytes, and kept headers.
  function Send-Native([string]$method, [string]$url, $headers, [byte[]]$body) {
    $req = [Activator]::CreateInstance($requestType, [object[]]@($method, $url)); $req.IgnoreTitleIdentity = $true
    if ($body -and $body.Length -gt 0) { $buf=[System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($body); $requestType.GetProperty('Body').SetValue($req,$buf,$null) }
    $cred = Await-Native ($user.GetTokenAndSignatureAsync($req)) $tokenType
    $msg = New-Object System.Net.Http.HttpRequestMessage ([System.Net.Http.HttpMethod]::new($method)), $url
    if ($body -and $body.Length -gt 0) { $msg.Content = [System.Net.Http.ByteArrayContent]::new($body) }
    foreach ($h in $headers.GetEnumerator()) {
      $k = ([string]$h.Key).ToLowerInvariant()
      if ($k -in @('authorization','signature','host','content-length','cookie')) { continue }
      if ($k -eq 'content-type' -and $null -ne $msg.Content) { $msg.Content.Headers.ContentType = [System.Net.Http.Headers.MediaTypeHeaderValue]::Parse([string]$h.Value) }
      else { $null = $msg.Headers.TryAddWithoutValidation([string]$h.Key, [string]$h.Value) }
    }
    $null = $msg.Headers.TryAddWithoutValidation('Authorization', [string]$cred.Token)
    if ($cred.Signature) { $null = $msg.Headers.TryAddWithoutValidation('Signature', [string]$cred.Signature) }
    $resp = $client.SendAsync($msg).GetAwaiter().GetResult()
    $bytes = $resp.Content.ReadAsByteArrayAsync().GetAwaiter().GetResult()
    $etag = $null; if ($resp.Headers.ETag) { $etag = [string]$resp.Headers.ETag.Tag }
    return @{ status=[int]$resp.StatusCode; bytes=$bytes; text=[Text.Encoding]::UTF8.GetString($bytes); etag=$etag }
  }
  # Unsigned PUT to the Azure blob SAS URL (its auth is in the query string).
  function Send-Blob([string]$method, [string]$url, $headers, [byte[]]$body) {
    $msg = New-Object System.Net.Http.HttpRequestMessage ([System.Net.Http.HttpMethod]::new($method)), $url
    if ($body) { $msg.Content = [System.Net.Http.ByteArrayContent]::new($body) }
    foreach ($h in $headers.GetEnumerator()) { $null = $msg.Headers.TryAddWithoutValidation([string]$h.Key, [string]$h.Value) }
    $resp = $client.SendAsync($msg).GetAwaiter().GetResult()
    $txt = $resp.Content.ReadAsStringAsync().GetAwaiter().GetResult()
    return @{ status=[int]$resp.StatusCode; text=$txt }
  }

  # Discover Satisfactory
  $result.stage = 'discover'
  $th = Send-Native 'GET' ("https://titlehub.xboxlive.com/users/xuid($xuid)/titles/titlehistory/decoration/scid,detail") @{ 'x-xbl-contract-version'='2'; 'Accept'='application/json'; 'Accept-Language'='en-US' } $null
  if ($th.status -ne 200) { throw "Title history HTTP $($th.status)" }
  $term = $Terms.ToLowerInvariant()
  $match = ($th.text | ConvertFrom-Json).titles | Where-Object { ("$($_.name) $($_.pfn) $($_.serviceConfigId) $($_.titleId)").ToLowerInvariant().Contains($term) } | Select-Object -First 1
  if ($null -eq $match) { throw 'Satisfactory not found in this account' }
  $scid = [string]$match.serviceConfigId; $pfn = [string]$match.pfn
  $root = "https://titlestorage.xboxlive.com/connectedstorage/users/xuid($xuid)/scids/$scid"
  $sh = @{ 'x-xbl-contract-version'='107'; 'Accept'='application/json'; 'Accept-Language'='en-US'; 'Accept-Encoding'='identity' }
  if ($pfn) { $sh['x-xbl-pfn'] = $pfn }

  function Headers-Lock($lockExt) { $h=@{}; foreach($k in $sh.Keys){$h[$k]=$sh[$k]}; if($lockExt){$h['x-xbl-lock-ext']=$lockExt}; return $h }

  function Get-Atom([string]$fileName) {
    $mf = Send-Native 'GET' ($root + '/' + (Enc $fileName)) $sh $null
    if ($mf.status -ne 200) { throw "Read manifest HTTP $($mf.status)" }
    $a = [string]((($mf.text | ConvertFrom-Json).atoms).Data)
    if (-not $a) { throw 'This item has no Data atom' }
    return $a
  }
  function Get-Data([string]$fileName) {
    $dl = Send-Native 'GET' ($root + '/' + (Enc (Get-Atom $fileName))) $sh $null
    if ($dl.status -ne 200) { throw "Download HTTP $($dl.status)" }
    return ,$dl.bytes
  }

  # List containers, page by page
  $result.stage = 'list'
  Say 'Listing your saves...'
  $blobs = @(); $token = ''; $seen = @{}
  while ($true) {
    $u = $root + '?maxItems=100'; if ($token) { $u += '&continuationToken=' + [Uri]::EscapeDataString($token) }
    $lc = Send-Native 'GET' $u $sh $null
    if ($lc.status -ne 200) { throw "Container list HTTP $($lc.status): $($lc.text.Substring(0,[Math]::Min(300,$lc.text.Length)))" }
    $page = $lc.text | ConvertFrom-Json
    $blobs += @($page.blobs)
    $token = ''; if ($page.pagingInfo) { $token = [string]$page.pagingInfo.continuationToken }
    if (-not $token -or $seen.ContainsKey($token)) { break }
    $seen[$token] = $true
  }

  # ---------- scan ----------
  if ($Mode -eq 'scan') {
    $known = @($rq.known); $useRange = $true; $saves = @(); $n = 0; $result.has_blueprints = $false
    $todo = @($blobs | Where-Object { [string]$_.fileName -notmatch '^(Blueprints_\d+|CurrentSettingsSaveName|TelemetrySettings),' })
    foreach ($x in $todo) {
      $n++; Say "Reading save $n of $($todo.Count)..."
      $f = [string]$x.fileName; $e = [string]$x.etag
      $s = [ordered]@{ fileName = $f; etag = $e; size = $x.size }
      if ($known -notcontains ($f + '|' + $e)) {
        try {
          $atom = Get-Atom $f; $dl = $null
          if ($useRange) {   # only the start of the file is needed for its name
            $h = Headers-Lock $null; $h['Range'] = 'bytes=0-16383'
            $dl = Send-Native 'GET' ($root + '/' + (Enc $atom)) $h $null
            if ($dl.status -notin @(200,206) -or $dl.bytes.Length -lt 64) { $useRange = $false; $dl = $null }
          }
          if ($null -eq $dl) { $dl = Send-Native 'GET' ($root + '/' + (Enc $atom)) $sh $null }
          if ($dl.status -notin @(200,206)) { throw "Download HTTP $($dl.status)" }
          $s.head = [Convert]::ToBase64String($dl.bytes, 0, [Math]::Min(16384, $dl.bytes.Length))
        } catch { $s.error = [string]$_.Exception.Message }
      }
      $saves += $s
    }
    $result.saves = $saves; $result.partial_reads = $useRange
    $bp = @($blobs | Where-Object { [string]$_.fileName -match '^Blueprints_\d+,' })
    $result.blueprint_files = $bp.Count
    if (@($bp | Where-Object { [string]$_.fileName -eq [string]$rq.blueprints }).Count) {
      $result.stage = 'blueprints'; Say 'Reading your blueprints...'
      $b = Get-Data ([string]$rq.blueprints)
      [IO.File]::WriteAllBytes([string]$rq.blueprints_out, $b)
      $result.has_blueprints = $true; $result.blueprints_sha = Sha $b
    }
    $result.ok = $true; $result.stage = 'done'; Save-Result; return
  }

  # ---------- download ----------
  if ($Mode -eq 'download') {
    $result.stage = 'download'; $done = @(); $n = 0; $items = @($rq.items)
    foreach ($it in $items) {
      $n++; Say "Downloading $n of $($items.Count)..."
      $b = Get-Data ([string]$it.container)
      [IO.File]::WriteAllBytes([string]$it.file, $b)
      $done += [ordered]@{ container = [string]$it.container; sha = Sha $b; size = $b.Length }
    }
    $result.items = $done
    $result.ok = $true; $result.stage = 'done'; Save-Result; return
  }
  if ($Mode -ne 'upload') { throw "Unknown mode $Mode" }

  # ---------- upload ----------
  if (-not $Container -or -not $SavPath -or -not $BackupPath -or -not $ExpectedSha) { throw 'The upload request is incomplete' }
  Say 'Checking the current copy...'
  if (-not (Test-Path -LiteralPath $SavPath)) { throw "New save file not found: $SavPath" }
  $target = $blobs | Where-Object { [string]$_.fileName -eq $Container } | Select-Object -First 1
  if ($null -eq $target) { throw "Container not found in the cloud: $Container" }
  $displayName = [string]$target.displayName; if (-not $displayName) { $displayName = $Container }

  # Current manifest + etag
  $result.stage = 'read-manifest'
  $mf = Send-Native 'GET' ($root + '/' + (Enc $Container)) $sh $null
  if ($mf.status -ne 200) { throw "Read manifest HTTP $($mf.status)" }
  $manifest = $mf.text | ConvertFrom-Json
  $etag = if ($mf.etag) { $mf.etag } else { [string]$target.etag }
  $result.etag = $etag
  $atomsObj = $manifest.atoms
  $atomNames = @($atomsObj.PSObject.Properties.Name)
  if ($atomNames -notcontains 'Data') { throw "This save has no 'Data' atom; names: $($atomNames -join ',')" }
  $currentData = [string]$atomsObj.Data   # e.g. GUID,binary

  # Back up the current cloud Data atom before touching anything
  $result.stage = 'backup'
  $dl = Send-Native 'GET' ($root + '/' + (Enc $currentData)) $sh $null
  if ($dl.status -ne 200) { throw "Backup download HTTP $($dl.status)" }
  [IO.File]::WriteAllBytes($BackupPath, $dl.bytes)
  $result.backup_path = $BackupPath
  $result.backup_size = $dl.bytes.Length
  $result.backup_sha = Sha $dl.bytes
  if ($ExpectedSha -ne $result.backup_sha) { throw 'The cloud copy changed since it was backed up. Nothing was uploaded. Close the game, refresh and try again.' }

  $newBytes = [IO.File]::ReadAllBytes($SavPath)
  $result.new_size = $newBytes.Length
  $result.new_sha = Sha $newBytes
  $newAtom = ([guid]::NewGuid().ToString()).ToUpperInvariant()   # bare GUID for the new Data atom

  $lockExt = [Convert]::ToBase64String([guid]::NewGuid().ToByteArray())
  $locked = $false
  try {
    # Acquire the cloud lock
    $result.stage = 'lock'
    $lk = Send-Native 'PUT' ($root + '/lock?' + 'friendlyName=' + [Uri]::EscapeDataString('Satisfactory Save Tool')) ((Headers-Lock $lockExt) + @{ 'x-xbl-lock-ver'='1' }) ([byte[]]@())
    if ($lk.status -notin @(200,201)) { throw "AcquireLock HTTP $($lk.status): $($lk.text.Substring(0,[Math]::Min(200,$lk.text.Length)))" }
    $locked = $true

    # Get an upload URL for the new atom
    $result.stage = 'get-blob-uri'
    $gb = Send-Native 'POST' ($root + '/atoms/' + $newAtom) ((Headers-Lock $lockExt) + @{ 'Content-Type'='application/json' }) ([Text.Encoding]::UTF8.GetBytes((@{ size = $newBytes.Length } | ConvertTo-Json -Compress)))
    if ($gb.status -notin @(200,201)) { throw "GetBlobUri HTTP $($gb.status): $($gb.text.Substring(0,[Math]::Min(200,$gb.text.Length)))" }
    $blobUri = ($gb.text | ConvertFrom-Json)
    $blobUri = if ($blobUri.blobUri) { [string]$blobUri.blobUri } else { [string]$blobUri.BlobUri }
    if (-not $blobUri -or -not ($blobUri.ToLowerInvariant().Contains('.blob.core.windows.net'))) { throw 'GetBlobUri returned no valid upload URL' }

    # Upload in 4 MiB blocks, then commit
    $result.stage = 'upload-blocks'; Say 'Uploading...'
    $block = 4MB; $ids = New-Object System.Collections.Generic.List[string]
    for ($i = 0; $i -lt [Math]::Max(1,[Math]::Ceiling($newBytes.Length / $block)); $i++) {
      $off = $i * $block; $len = [Math]::Min($block, $newBytes.Length - $off)
      $chunk = New-Object byte[] $len; [Array]::Copy($newBytes, $off, $chunk, 0, $len)
      $bid = [Convert]::ToBase64String([BitConverter]::GetBytes([uint32]$i)); $ids.Add($bid)
      $sep = if ($blobUri.Contains('?')) { '&' } else { '?' }
      $u = $blobUri + $sep + 'comp=block&blockid=' + [Uri]::EscapeDataString($bid)
      $pb = Send-Blob 'PUT' $u @{ 'x-ms-blob-type'='BlockBlob'; 'Content-Type'='application/octet-stream' } $chunk
      if ($pb.status -notin @(200,201)) { throw "Upload block $i HTTP $($pb.status): $($pb.text.Substring(0,[Math]::Min(200,$pb.text.Length)))" }
    }
    $result.stage = 'commit-atom'
    $cm = Send-Native 'POST' ($root + '/atoms/' + $newAtom + '?commit=true') ((Headers-Lock $lockExt) + @{ 'Content-Type'='application/json' }) ([Text.Encoding]::UTF8.GetBytes((@{ blockIds = $ids; size = $newBytes.Length } | ConvertTo-Json -Compress)))
    if ($cm.status -notin @(200,201,204)) { throw "CommitAtom HTTP $($cm.status): $($cm.text.Substring(0,[Math]::Min(200,$cm.text.Length)))" }

    # Point the save's manifest at the new atom (full atom list, bare UUIDs)
    $result.stage = 'update-manifest'
    $wireAtoms = @()
    foreach ($p in $atomsObj.PSObject.Properties) {
      $val = if ($p.Name -eq 'Data') { $newAtom } else { ([string]$p.Value).Split(',')[0] }
      $wireAtoms += @{ name = $p.Name; atom = $val }
    }
    $name = $Container.Substring(0, $Container.Length - ',savedGame'.Length)
    $q = 'clientFileTime=' + [Uri]::EscapeDataString((Get-Date).ToUniversalTime().ToString('o')) + '&displayName=' + [Uri]::EscapeDataString($displayName)
    $up = Send-Native 'PUT' ($root + '/savedgames/' + [Uri]::EscapeDataString($name) + '?' + $q) ((Headers-Lock $lockExt) + @{ 'Content-Type'='application/json'; 'If-Match'=$etag }) ([Text.Encoding]::UTF8.GetBytes((@{ atoms = $wireAtoms } | ConvertTo-Json -Compress)))
    if ($up.status -notin @(200,201,204)) { throw "UpdateSavedGame HTTP $($up.status): $($up.text.Substring(0,[Math]::Min(300,$up.text.Length)))" }
    $result.wrote_to_cloud = $true

    # Verify: re-read manifest, download the new atom, compare
    $result.stage = 'verify'; Say 'Checking the upload...'
    $v = Send-Native 'GET' ($root + '/' + (Enc $Container)) $sh $null
    if ($v.status -ne 200) { throw "Verify manifest HTTP $($v.status)" }
    $vData = [string]((($v.text | ConvertFrom-Json).atoms).Data)
    if ($vData.Split(',')[0].ToLowerInvariant() -ne $newAtom.ToLowerInvariant()) { throw "Cloud still points at a different atom: $vData" }
    $vd = Send-Native 'GET' ($root + '/' + (Enc $vData)) $sh $null
    if ($vd.status -ne 200) { throw "Verify download HTTP $($vd.status)" }
    if ($vd.bytes.Length -ne $newBytes.Length -or (Sha $vd.bytes) -ne $result.new_sha) { throw 'Cloud readback does not match the uploaded file' }
    $result.verified = $true
    $result.ok = $true
    $result.stage = 'done'
  }
  finally {
    if ($locked) {
      try {
        $rl = Send-Native 'DELETE' ($root + '/lock?newSavesUploaded=' + ($result.wrote_to_cloud.ToString().ToLowerInvariant())) (Headers-Lock $lockExt) $null
        $result.release_status = $rl.status
      } catch { $result.release_error = [string]$_.Exception.Message }
    }
  }
  Save-Result
}
catch {
  $d = $_.Exception; while ($d.InnerException) { $d = $d.InnerException }
  # 0x800700C1: wrong kind of program. Only while signing in, before anything has been read or changed.
  if (-not $Again -and $result.stage -eq 'signin' -and $d.HResult -eq -2147024703 -and (Invoke-OtherKind)) { return }
  $m = [regex]::Replace([string]$d.Message, 'https?://\S+|eyJ[A-Za-z0-9_.-]+|[A-Za-z0-9_+/=-]{48,}', '[redacted]')
  $result.error = $m.Substring(0, [Math]::Min(300, $m.Length))
  $result.error_type = $d.GetType().FullName
  $result.error_line = $_.InvocationInfo.ScriptLineNumber
  Save-Result
}
'''

LAUNCH = r'''# Starts the broker inside the Xbox app's package. Copyright (C) 2026 bear03x. GNU GPL v3.
param([Parameter(Mandatory=$true)][string]$Broker, [Parameter(Mandatory=$true)][string]$Request, [Parameter(Mandatory=$true)][string]$Output)
$ErrorActionPreference = 'Stop'
try {
  if (-not (Get-AppxPackage -Name 'Microsoft.GamingApp')) { throw 'XBOX_APP_MISSING' }
  $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
  $a = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + $Broker + '" -Request "' + $Request + '"'
  Invoke-CommandInDesktopPackage -PackageFamilyName 'Microsoft.GamingApp_8wekyb3d8bbwe' -AppId 'Microsoft.Xbox.App' -Command $ps -Args $a -PreventBreakaway -ErrorAction Stop | Out-Null
} catch {
  $r = @{ ok = $false; stage = 'launch'; wrote_to_cloud = $false; error = [string]$_.Exception.Message }
  [IO.File]::WriteAllText($Output, ($r | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))
}
'''
