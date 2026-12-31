# FragClip update helper (Windows PowerShell 5.1+).
#
# Lives in the update folder BESIDE the app folder (never inside it) and is started
# hidden by the running app. It waits for the exact old process to exit, swaps only
# the program entries listed in the job (old ones kept in a backup folder), starts
# the new version, waits for its health endpoint and restores the backup if
# anything fails. It never shows a window and never needs administrator rights.
# The journal is saved after every single step, so an interrupted swap (power
# loss) can be rolled back by the "recover" mode - either started by the next
# FragClip start or by the visible "RESTORE FRAGCLIP.cmd" left in the app folder.
#
# Test hook: the environment variable FRAGCLIP_UPDATE_TEST_HALT=<step> makes the
# helper exit right after that step (used by the tests to simulate a power loss).
param([Parameter(Mandatory = $true)][string]$JobPath)

$ErrorActionPreference = 'Stop'

if (-not ('FragClipNative' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class FragClipNative {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern uint GetSystemDirectoryW(StringBuilder lpBuffer, uint uSize);
}
'@
}

function Get-System32Dir {
    $buffer = New-Object System.Text.StringBuilder 600
    $length = [FragClipNative]::GetSystemDirectoryW($buffer, [uint32]$buffer.Capacity)
    if ($length -le 0) { throw 'GetSystemDirectoryW failed.' }
    return $buffer.ToString()
}

$script:Sys32 = Get-System32Dir

function Write-HelperLog([string]$Message) {
    try {
        $line = "{0} {1}" -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss.fff'), $Message
        Add-Content -LiteralPath $script:LogPath -Value $line -Encoding UTF8
    } catch { }
}

function Test-Halt([string]$Step) {
    if ([string]$env:FRAGCLIP_UPDATE_TEST_HALT -eq $Step) {
        Write-HelperLog ("TEST HALT at " + $Step)
        exit 99
    }
}

$script:Job = Get-Content -LiteralPath $JobPath -Raw -Encoding UTF8 | ConvertFrom-Json
$script:LogPath = [string]$script:Job.log
$script:JournalPath = [string]$script:Job.journal
$script:State = @{}
if (Test-Path -LiteralPath $script:JournalPath) {
    $raw = Get-Content -LiteralPath $script:JournalPath -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($p in $raw.PSObject.Properties) { $script:State[$p.Name] = $p.Value }
}

$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$DenyNames = @('data', 'config', 'logs', 'demos', 'clips', 'work', 'tools')

# One helper per update at a time (the swap helper and a manually started restore helper
# must not work on the same files). A named mutex disappears by itself if the process dies.
$script:HelperMutex = $null
try {
    $mutexName = 'FragClipUpdateHelper_' + ([string]$script:Job.id -replace '[^A-Za-z0-9_]', '_')
    $script:HelperMutex = New-Object System.Threading.Mutex($false, $mutexName)
    $owned = $false
    try { $owned = $script:HelperMutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $owned = $true }
    if (-not $owned) {
        Write-HelperLog 'another update helper is already running; exiting'
        exit 4
    }
} catch {
    Write-HelperLog ("mutex unavailable: " + $_.Exception.Message)
}

function Get-List([string]$Name) {
    $value = $script:State[$Name]
    if ($null -eq $value) { return @() }
    return @($value | Where-Object { $null -ne $_ })
}

function Add-List([string]$Name, [string]$Value) {
    $script:State[$Name] = @(Get-List $Name) + @($Value)
}

function Save-Journal {
    $script:State['updated_at'] = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    $json = $script:State | ConvertTo-Json -Depth 8
    $tmp = $script:JournalPath + '.tmp'
    [System.IO.File]::WriteAllText($tmp, $json, $Utf8NoBom)
    # The app may be reading the journal at this instant; retry the replace briefly.
    $saved = $false
    for ($i = 0; $i -lt 25; $i++) {
        try {
            Move-Item -LiteralPath $tmp -Destination $script:JournalPath -Force -ErrorAction Stop
            $saved = $true
            break
        } catch {
            Start-Sleep -Milliseconds 40
        }
    }
    if (-not $saved) {
        [System.IO.File]::Copy($tmp, $script:JournalPath, $true)
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
    }
}

function Set-State([string]$State, [string]$ErrorText = '') {
    $script:State['state'] = $State
    if ($ErrorText) { $script:State['error'] = $ErrorText }
    Save-Journal
    Write-HelperLog ("state=" + $State + $(if ($ErrorText) { " error=" + $ErrorText } else { '' }))
}

function Test-SafeEntry([string]$Entry) {
    if ([string]::IsNullOrWhiteSpace($Entry)) { return $false }
    if ($Entry -notmatch '^[A-Za-z0-9_][A-Za-z0-9._ -]{0,80}$') { return $false }
    if ($Entry -match '[. ]$') { return $false }
    $lower = $Entry.ToLowerInvariant()
    if ($DenyNames -contains $lower) { return $false }
    if ($lower -match '\.(local\.json|db|sqlite|sqlite3|dem|mp4|log|zip|part)$') { return $false }
    return $true
}

function Get-ProcOrNull([int]$ProcessId) {
    try { return Get-Process -Id $ProcessId -ErrorAction Stop } catch { return $null }
}

function Wait-ExactProcessExit([int]$ProcessId, [long]$CreateTime, [double]$TimeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ($true) {
        $p = Get-ProcOrNull $ProcessId
        if ($null -eq $p) { return $true }
        if ($CreateTime -gt 0) {
            $ct = 0L
            try { $ct = $p.StartTime.ToFileTimeUtc() } catch { $ct = 0 }
            # Same PID but a different creation time: the original process is gone.
            if ($ct -gt 0 -and $ct -ne $CreateTime) { return $true }
        }
        if ((Get-Date) -ge $deadline) { return $false }
        Start-Sleep -Milliseconds 200
    }
}

function Test-Health([string]$Url, [string]$ExpectedVersion) {
    try {
        $req = [System.Net.HttpWebRequest]::Create($Url)
        $req.Method = 'GET'
        $req.Timeout = 2500
        $req.ReadWriteTimeout = 2500
        $req.KeepAlive = $false
        $req.Proxy = $null
        $resp = $req.GetResponse()
        try {
            $reader = New-Object System.IO.StreamReader($resp.GetResponseStream(), [System.Text.Encoding]::UTF8)
            $body = $reader.ReadToEnd()
            $reader.Close()
        } finally { $resp.Close() }
        $doc = $body | ConvertFrom-Json
        if ($doc.ok -eq $true -and ([string]$doc.version) -eq $ExpectedVersion) { return $true }
    } catch { }
    return $false
}

function Wait-Health($Process, [string]$Url, [string]$ExpectedVersion, [double]$TimeoutSeconds) {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if ($null -ne $Process) {
            try { if ($Process.HasExited) { return $false } } catch { }
        }
        if (Test-Health $Url $ExpectedVersion) {
            if ($null -ne $Process) {
                try { if ($Process.HasExited) { return $false } } catch { }
            }
            return $true
        }
        Start-Sleep -Milliseconds 400
    }
    return $false
}

function Start-App([string]$AppDir, [string]$ExeName, [string[]]$LaunchArgs, [string]$Token) {
    $exePath = Join-Path $AppDir $ExeName
    $argLine = (@($LaunchArgs) | Where-Object { $null -ne $_ -and ([string]$_).Length -gt 0 } | ForEach-Object {
        $a = [string]$_
        if ($a -match '[\s"]') { '"' + ($a -replace '"', '\"') + '"' } else { $a }
    }) -join ' '
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.UseShellExecute = $false
    $psi.WorkingDirectory = $AppDir
    $psi.CreateNoWindow = $true
    $psi.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
    if ($exePath -match '\.(cmd|bat)$') {
        # Test stand-ins and the visible restore helper only: real releases always ship FragClip.exe.
        $psi.FileName = (Join-Path $script:Sys32 'cmd.exe')
        $psi.Arguments = '/d /s /c ""' + $exePath + '" ' + $argLine + '"'
    } else {
        $psi.FileName = $exePath
        $psi.Arguments = $argLine
    }
    if ($Token) { $psi.EnvironmentVariables['FRAGCLIP_UPDATE_TOKEN'] = $Token }
    else { $psi.EnvironmentVariables.Remove('FRAGCLIP_UPDATE_TOKEN') }
    return [System.Diagnostics.Process]::Start($psi)
}

function Stop-OwnProcess([int]$ProcessId, [long]$CreateTime = 0) {
    # Stops only the process this helper started itself (recorded as new_pid / new_create_time
    # in the journal), so the previous version can bind its port again during a rollback.
    # The creation time guards against a reused PID that belongs to an unrelated process.
    if ($ProcessId -le 0) { return }
    $p = Get-ProcOrNull $ProcessId
    if ($null -eq $p) { return }
    if ($CreateTime -gt 0) {
        $ct = 0L
        try { $ct = $p.StartTime.ToFileTimeUtc() } catch { $ct = 0 }
        if ($ct -gt 0 -and $ct -ne $CreateTime) { return }
    }
    try {
        $taskkill = Join-Path $script:Sys32 'taskkill.exe'
        & $taskkill /PID $ProcessId /T /F 2>$null | Out-Null
    } catch { }
    $null = Wait-ExactProcessExit $ProcessId 0 6
}

function Remove-WithRetry([string]$Path, [int]$Attempts = 8) {
    for ($i = 0; $i -lt $Attempts; $i++) {
        if (-not (Test-Path -LiteralPath $Path)) { return $true }
        try {
            Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction Stop
            return $true
        } catch {
            Start-Sleep -Milliseconds 300
        }
    }
    return (-not (Test-Path -LiteralPath $Path))
}

function Move-WithRetry([string]$Source, [string]$Destination, [int]$Attempts = 5) {
    for ($i = 0; $i -lt $Attempts; $i++) {
        try {
            Move-Item -LiteralPath $Source -Destination $Destination -Force -ErrorAction Stop
            return
        } catch {
            if ($i -eq ($Attempts - 1)) { throw }
            Start-Sleep -Milliseconds 400
        }
    }
}

function Get-OtherInstances([string]$AppDir, [string]$ExeName) {
    try {
        $full = [System.IO.Path]::GetFullPath((Join-Path $AppDir $ExeName))
        $leaf = [System.IO.Path]::GetFileName($full)
        $filter = "Name='" + $leaf.Replace("'", "''") + "'"
        $procs = @(Get-CimInstance Win32_Process -Filter $filter -ErrorAction Stop)
        $count = 0
        foreach ($p in $procs) {
            if ($p.ExecutablePath) {
                try {
                    if ([System.IO.Path]::GetFullPath([string]$p.ExecutablePath) -ieq $full) { $count++ }
                } catch { }
            }
        }
        return $count
    } catch {
        Write-HelperLog ("instance check skipped: " + $_.Exception.Message)
        return 0
    }
}

function Remove-RestoreCmd {
    $path = [string]$script:Job.restore_cmd
    if ($path) {
        try { Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue } catch { }
    }
}

function Write-RestorePoints {
    # Leaves a visible, double-clickable restore command in the app folder and its job
    # files in the update folder BESIDE the app, so an interrupted swap can always be
    # rolled back even when FragClip.exe or _internal is the entry that is missing.
    $root = [string]$script:Job.root
    $rootName = Split-Path -Leaf $root
    $ps = Join-Path $script:Sys32 'WindowsPowerShell\v1.0\powershell.exe'
    $restoreJob = [ordered]@{
        mode = 'recover'; id = [string]$script:Job.id; root = $root; journal = [string]$script:Job.journal
        log = [string]$script:Job.log; app_dir = [string]$script:Job.app_dir; stage_dir = [string]$script:Job.stage_dir
        backup_dir = [string]$script:Job.backup_dir; entries = @($script:Job.entries); exe_name = [string]$script:Job.exe_name
        wait_pid = 0; wait_create_time = 0; wait_timeout_s = 0; abort_flag = ''
        launch_args = @($script:Job.launch_args); health_url = [string]$script:Job.health_url
        expected_version = [string]$script:Job.rollback_version; rollback_version = [string]$script:Job.rollback_version
        health_timeout_s = [double]$script:Job.health_timeout_s; restore_cmd = [string]$script:Job.restore_cmd
    }
    [System.IO.File]::WriteAllText([string]$script:Job.restore_job, ($restoreJob | ConvertTo-Json -Depth 6), $Utf8NoBom)
    # "start /b" lets this little batch file finish at once: the helper then removes it after the
    # rollback, which is safe because cmd.exe is no longer reading the batch file at that time.
    $lines = @(
        '@echo off',
        'rem FragClip restore helper: run this if FragClip does not start after an interrupted update.',
        'rem It puts the previous program files back from the backup and starts FragClip again.',
        ('start "" /b "' + $ps + '" -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "%~dp0..\' + $rootName + '\helper.ps1" "%~dp0..\' + $rootName + '\restore-job.json"'),
        'exit /b 0'
    )
    [System.IO.File]::WriteAllLines([string]$script:Job.restore_cmd, $lines, [System.Text.Encoding]::ASCII)
}

function Invoke-Rollback {
    # Idempotent: can be repeated after an interruption at any point.
    #  - an entry that has a copy in the backup folder is restored from it;
    #  - an entry listed in `absent` (the old version never had it) is deleted from the app folder;
    #  - every other entry is an untouched old file and is left alone.
    $appDir = [string]$script:Job.app_dir
    $backupDir = [string]$script:Job.backup_dir
    $entries = @($script:Job.entries | ForEach-Object { [string]$_ })
    $absent = @(Get-List 'absent')
    foreach ($entry in $entries) {
        $target = Join-Path $appDir $entry
        $saved = Join-Path $backupDir $entry
        if (Test-Path -LiteralPath $saved) {
            if (Test-Path -LiteralPath $target) {
                if (-not (Remove-WithRetry $target)) { throw ("Could not remove the new file: " + $entry) }
                Test-Halt ("rollback:remove:" + $entry)
            }
        } elseif ($absent -contains $entry) {
            if (Test-Path -LiteralPath $target) {
                if (-not (Remove-WithRetry $target)) { throw ("Could not remove the new file: " + $entry) }
                Test-Halt ("rollback:remove-new:" + $entry)
            }
        }
    }
    if (Test-Path -LiteralPath $backupDir) {
        foreach ($item in @(Get-ChildItem -LiteralPath $backupDir -Force)) {
            $target = Join-Path $appDir $item.Name
            if (Test-Path -LiteralPath $target) {
                if (-not (Remove-WithRetry $target)) { throw ("Could not remove the partial file: " + $item.Name) }
            }
            Move-WithRetry $item.FullName $target
            Test-Halt ("rollback:restore:" + $item.Name)
        }
        $left = @(Get-ChildItem -LiteralPath $backupDir -Force)
        if ($left.Count -gt 0) { throw 'The backup folder could not be restored completely.' }
    }
    Test-Halt 'rollback:restored'
    if (-not (Test-Path -LiteralPath (Join-Path $appDir ([string]$script:Job.exe_name)) -PathType Leaf)) {
        throw 'The previous FragClip.exe is missing after restoring the backup.'
    }
}

$Job = $script:Job
$Mode = [string]$Job.mode
$AppDir = [string]$Job.app_dir
$StageDir = [string]$Job.stage_dir
$BackupDir = [string]$Job.backup_dir
$ExeName = [string]$Job.exe_name
$Entries = @($Job.entries | ForEach-Object { [string]$_ })

Write-HelperLog ("helper start mode=" + $Mode + " pid=" + $PID)

try {
    $me = Get-Process -Id $PID
    $script:State['helper_pid'] = $PID
    $script:State['helper_create_time'] = $me.StartTime.ToFileTimeUtc()
    Save-Journal
} catch { Write-HelperLog ("could not record helper pid: " + $_.Exception.Message) }

# 1. Wait for the exact process that has to exit before any file is touched.
#    The app can also ask us to abort (it noticed new work just before leaving): abort.flag.
$waitResult = 'timeout'
$deadline = (Get-Date).AddSeconds([double]$Job.wait_timeout_s)
if ($Mode -ne 'swap' -and [int]$Job.wait_pid -le 0) {
    $waitResult = 'exited'  # manual restore: nothing to wait for
} else {
    while ($true) {
        if ($Mode -eq 'swap' -and $Job.abort_flag -and (Test-Path -LiteralPath ([string]$Job.abort_flag))) {
            $waitResult = 'aborted'
            break
        }
        $p = Get-ProcOrNull ([int]$Job.wait_pid)
        if ($null -eq $p) { $waitResult = 'exited'; break }
        if ([long]$Job.wait_create_time -gt 0) {
            $ct = 0L
            try { $ct = $p.StartTime.ToFileTimeUtc() } catch { $ct = 0 }
            if ($ct -gt 0 -and $ct -ne [long]$Job.wait_create_time) { $waitResult = 'exited'; break }
        }
        if ((Get-Date) -ge $deadline) { break }
        Start-Sleep -Milliseconds 200
    }
}

if ($waitResult -eq 'aborted') {
    try { Set-State 'aborted' 'The update was cancelled before FragClip closed. Nothing was changed.' } catch { }
    Write-HelperLog 'abort requested by the app; nothing was changed'
    exit 3
}
if ($waitResult -ne 'exited') {
    if ($Mode -eq 'swap') {
        try { Set-State 'aborted' 'FragClip did not close in time, so the update was not installed. Nothing was changed.' } catch { }
    }
    Write-HelperLog 'waited process did not exit; giving up'
    exit 3
}

if ($Mode -eq 'recover') {
    $reason = [string]$script:State['error']
    if (-not $reason) { $reason = 'The previous update was interrupted.' }
    $script:State['error'] = $reason
    try {
        Set-State 'rolling_back'
        Test-Halt 'recover:rolling_back'
        # If the interrupted update had already started the new version, stop that process
        # (our own child, identified by PID + creation time) so the old version can bind its port.
        $newPid = 0; $newCt = 0L
        try { $newPid = [int]$script:State['new_pid'] } catch { $newPid = 0 }
        try { $newCt = [long]$script:State['new_create_time'] } catch { $newCt = 0 }
        Stop-OwnProcess $newPid $newCt
        Invoke-Rollback
        Remove-WithRetry $BackupDir | Out-Null
        Remove-WithRetry $StageDir | Out-Null
        Set-State 'rolled_back'
        Remove-RestoreCmd
        $oldProc = Start-App $AppDir $ExeName @($Job.launch_args) ''
        Write-HelperLog ("started previous version pid=" + $oldProc.Id)
        $null = Wait-Health $oldProc ([string]$Job.health_url) ([string]$Job.expected_version) ([double]$Job.health_timeout_s)
        Write-HelperLog 'recover finished'
        exit 0
    } catch {
        $msg = $reason + ' Rollback problem: ' + $_.Exception.Message
        try { Set-State 'rollback_failed' $msg } catch { }
        Write-HelperLog ("recover failed: " + $msg)
        exit 2
    }
}

function Complete-Rollback([string]$Reason) {
    $script:State['error'] = $Reason
    try { Set-State 'rolling_back' } catch { }
    try {
        Test-Halt 'swap:rolling_back'
        $newPid = 0; $newCt = 0L
        try { $newPid = [int]$script:State['new_pid'] } catch { $newPid = 0 }
        try { $newCt = [long]$script:State['new_create_time'] } catch { $newCt = 0 }
        Stop-OwnProcess $newPid $newCt
        Invoke-Rollback
        Remove-WithRetry $BackupDir | Out-Null
        Remove-WithRetry $StageDir | Out-Null
        Set-State 'rolled_back'
        Remove-RestoreCmd
        # Start the previous version again; the token is not passed, so it starts normally.
        $oldProc = Start-App $AppDir $ExeName @($Job.launch_args) ''
        Write-HelperLog ("rolled back; started previous version pid=" + $oldProc.Id)
        $null = Wait-Health $oldProc ([string]$Job.health_url) ([string]$Job.rollback_version) ([double]$Job.health_timeout_s)
        return 0
    } catch {
        $msg = $Reason + ' Rollback problem: ' + $_.Exception.Message
        try { Set-State 'rollback_failed' $msg } catch { }
        Write-HelperLog ("rollback failed: " + $msg)
        return 2
    }
}

function Abort-And-Restart([string]$Reason) {
    # Nothing was moved, but the old app already exited: record why and start the old version again,
    # so the user is not left without FragClip. The restarted app shows the reason and cleans up.
    try { Set-State 'aborted' $Reason } catch { }
    try {
        $proc = Start-App $AppDir $ExeName @($Job.launch_args) ''
        Write-HelperLog ("aborted; previous version started again pid=" + $proc.Id)
        $null = Wait-Health $proc ([string]$Job.health_url) ([string]$Job.rollback_version) ([double]$Job.health_timeout_s)
    } catch {
        Write-HelperLog ("could not restart the previous version: " + $_.Exception.Message)
    }
    exit 3
}

foreach ($entry in $Entries) {
    if (-not (Test-SafeEntry $entry)) {
        Abort-And-Restart ("Refusing an unsafe program entry: " + $entry)
    }
}
if (-not (Test-Path -LiteralPath (Join-Path $AppDir $ExeName) -PathType Leaf)) {
    Abort-And-Restart 'The FragClip folder does not contain FragClip.exe.'
}
$others = Get-OtherInstances $AppDir $ExeName
if ($others -gt 0) {
    Abort-And-Restart 'Another FragClip instance is still using this folder. Close it and try again.'
}

try {
    # Before the first move: leave the visible restore command and its job beside the app.
    Write-RestorePoints
    Test-Halt 'swap:restore-written'
    Set-State 'swapping'
    Test-Halt 'swap:swapping'
    if (-not (Test-Path -LiteralPath $BackupDir)) { New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null }
    # Phase 1: move the old program entries to the backup folder (journal after each one).
    # Entries the old version did not have are recorded in `absent` BEFORE anything is placed.
    foreach ($entry in $Entries) {
        $src = Join-Path $AppDir $entry
        if (Test-Path -LiteralPath $src) {
            Move-WithRetry $src (Join-Path $BackupDir $entry)
        } else {
            Add-List 'absent' $entry
        }
        Add-List 'moved' $entry
        Save-Journal
        Test-Halt ("swap:backup:" + $entry)
    }
    Write-HelperLog ("backup complete: " + (Get-List 'moved').Count + " entries, absent: " + @(Get-List 'absent').Count)

    # Phase 2: move the new program entries into the app folder - FragClip.exe LAST.
    Set-State 'placing'
    Test-Halt 'swap:placing'
    $ordered = @($Entries | Where-Object { $_ -ne $ExeName }) + @($ExeName)
    foreach ($entry in $ordered) {
        $src = Join-Path $StageDir $entry
        if (-not (Test-Path -LiteralPath $src)) { throw ("The extracted update is missing: " + $entry) }
        Move-WithRetry $src (Join-Path $AppDir $entry)
        Add-List 'placed' $entry
        Save-Journal
        Test-Halt ("swap:place:" + $entry)
    }
    if (-not (Test-Path -LiteralPath (Join-Path $AppDir $ExeName) -PathType Leaf)) {
        throw ("The new version does not contain " + $ExeName + ".")
    }

    # Phase 3: start the new version and wait until it answers /api/health with its version.
    Set-State 'verifying'
    $newProc = Start-App $AppDir $ExeName @($Job.launch_args) ([string]$Job.id)
    $script:State['new_pid'] = $newProc.Id
    $newCt = 0L
    try { $newCt = $newProc.StartTime.ToFileTimeUtc() } catch { $newCt = 0 }
    $script:State['new_create_time'] = $newCt
    Save-Journal
    Test-Halt 'swap:verifying'
    Write-HelperLog ("started new version pid=" + $newProc.Id)
    $healthy = Wait-Health $newProc ([string]$Job.health_url) ([string]$Job.expected_version) ([double]$Job.health_timeout_s)
    if (-not $healthy) { throw 'The new version did not start correctly.' }

    # Healthy: only now the backup, the restore command and the journal can be removed.
    Set-State 'done'
    $null = Remove-WithRetry $BackupDir
    $null = Remove-WithRetry $StageDir
    Remove-RestoreCmd
    try { Remove-Item -LiteralPath $script:JournalPath -Force -ErrorAction SilentlyContinue } catch { }
    Write-HelperLog 'update installed and verified'
    Start-Sleep -Milliseconds 150
    Remove-WithRetry ([string]$Job.root) | Out-Null
    exit 0
} catch {
    $failure = $_.Exception.Message
    Write-HelperLog ("swap failed: " + $failure)
    $code = Complete-Rollback $failure
    exit $code
}
