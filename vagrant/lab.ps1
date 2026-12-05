[CmdletBinding()]
param(
    [ValidateSet('help','check','stage','sync','validate','up','cluster','smoke','deploy','storage','platform','pg-ceph','resume','resume-publish','monitoring','verify','status','ssh','halt','destroy')]
    [string]$Action = 'help',
    [string]$Machine = 'bastion',
    [ValidateSet('cluster','storage','platform','resume','monitoring','all')]
    [string]$Stage = 'all',
    [switch]$Deep,
    [ValidateRange(0,1800)][int]$WaitSeconds = 0,
    [string]$RuntimePath = (Join-Path $env:LOCALAPPDATA 'InterviewLab\vagrant')
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$sourceRoot = Split-Path $PSScriptRoot -Parent
$runtimeRoot = [IO.Path]::GetFullPath($RuntimePath)
if ($runtimeRoot.StartsWith('\\')) { throw 'RuntimePath must be a Windows local drive, not a WSL/UNC path.' }
if ($runtimeRoot.TrimEnd('\') -eq [IO.Path]::GetPathRoot($runtimeRoot).TrimEnd('\')) { throw 'A drive root cannot be used as RuntimePath.' }
$marker = Join-Path $runtimeRoot '.interview-lab-root'
$sourceConfig = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'lab.json') -Raw | ConvertFrom-Json
$machineNames = @($sourceConfig.nodes.PSObject.Properties.Name)
if ($machineNames -notcontains $Machine) { throw "Unknown or disabled machine: $Machine" }
if ($Action -ne 'verify' -and ($PSBoundParameters.ContainsKey('Stage') -or
    $PSBoundParameters.ContainsKey('Deep') -or $PSBoundParameters.ContainsKey('WaitSeconds'))) {
    throw '-Stage, -Deep and -WaitSeconds are valid only with verify.'
}

function Find-Tool([string]$Name, [string[]]$Candidates) {
    $found = Get-Command $Name -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    foreach ($candidate in $Candidates) { if (Test-Path -LiteralPath $candidate) { return $candidate } }
    return $null
}
$vagrantExe = Find-Tool 'vagrant' @('C:\Program Files\Vagrant\bin\vagrant.exe','C:\HashiCorp\Vagrant\bin\vagrant.exe')
$vboxExe = Find-Tool 'VBoxManage' @('C:\Program Files\Oracle\VirtualBox\VBoxManage.exe')

function Invoke-Vagrant([string[]]$Arguments) {
    if (-not $vagrantExe) { throw 'Install Windows Vagrant 2.4.9+ first. See docs/vagrant.md.' }
    Push-Location -LiteralPath $runtimeRoot
    try {
        & $vagrantExe @Arguments
        if ($LASTEXITCODE -ne 0) { throw "Vagrant failed with exit code $LASTEXITCODE" }
    } finally { Pop-Location }
}

function Assert-Runtime {
    if (-not (Test-Path -LiteralPath $marker)) { throw 'Runtime is not initialized. Run lab.ps1 stage first.' }
    if ((Get-Content -LiteralPath $marker -Raw).Trim() -ne 'opensourceconsulting_interview-vagrant-v1') {
        throw 'Runtime marker mismatch; refusing to use this directory.'
    }
}

function Stage-Lab {
    if ((Test-Path -LiteralPath $runtimeRoot) -and -not (Test-Path -LiteralPath $marker)) {
        if (@(Get-ChildItem -LiteralPath $runtimeRoot -Force).Count -gt 0) { throw 'RuntimePath is nonempty and not owned by this lab.' }
    }
    New-Item -ItemType Directory -Force -Path $runtimeRoot | Out-Null
    if (Test-Path -LiteralPath $marker) { Assert-Runtime }
    [IO.File]::WriteAllText($marker, 'opensourceconsulting_interview-vagrant-v1')
    foreach ($relative in @('Vagrantfile','lab.json')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $relative) -Destination (Join-Path $runtimeRoot $relative) -Force
    }
    foreach ($folder in @('scripts','payload')) {
        $sourceFolder = Join-Path $PSScriptRoot $folder
        foreach ($file in Get-ChildItem -LiteralPath $sourceFolder -Recurse -File | Where-Object { $_.Extension -in @('.sh','.py','.yaml','.yml','.cfg') }) {
            $relative = $file.FullName.Substring($PSScriptRoot.Length).TrimStart('\','/')
            $destination = Join-Path $runtimeRoot $relative
            New-Item -ItemType Directory -Force -Path (Split-Path $destination -Parent) | Out-Null
            Copy-Item -LiteralPath $file.FullName -Destination $destination -Force
        }
    }
    $groups = Join-Path $runtimeRoot 'payload\inventory\group_vars'
    New-Item -ItemType Directory -Force -Path $groups | Out-Null
    Copy-Item -LiteralPath (Join-Path $sourceRoot 'kubespray\group_vars\k8s_cluster.yml') -Destination $groups -Force
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'lab.json') -Destination (Join-Path $runtimeRoot 'payload\lab.json') -Force
    $privateContent = Join-Path $sourceRoot '.local\resume-content'
    $contentSource = if (Test-Path -LiteralPath (Join-Path $privateContent 'index.html')) { '.local\resume-content' } else { 'apps\resume' }
    foreach ($pair in @(@($contentSource,'payload\resume\content'), @('gitops\vagrant\resume','payload\resume\gitops'))) {
        $from = Join-Path $sourceRoot $pair[0]
        $to = Join-Path $runtimeRoot $pair[1]
        if (Test-Path -LiteralPath $from) {
            New-Item -ItemType Directory -Force -Path $to | Out-Null
            Get-ChildItem -LiteralPath $from -File | Where-Object { $_.Extension -in @('.html','.css','.js','.yaml','.yml','.pdf') } | ForEach-Object {
                Copy-Item -LiteralPath $_.FullName -Destination $to -Force
            }
            if ($pair[1] -eq 'payload\resume\content') {
                # The manifest distinguishes selected content from stale files in the runtime.
                $hasPdf = Test-Path -LiteralPath (Join-Path $from 'resume.pdf')
                [IO.File]::WriteAllText((Join-Path $to 'selection.json'), (@{pdf=$hasPdf} | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
            }
        }
    }
    # Remove only retired proxy payloads from this owned runtime.
    foreach ($retired in @('payload\haproxy.cfg', 'scripts\load-balancer.sh', 'payload\platform\prepare-storage.py')) {
        $retiredPath = [IO.Path]::GetFullPath((Join-Path $runtimeRoot $retired))
        if (-not $retiredPath.StartsWith($runtimeRoot.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Retired path escaped the owned runtime.'
        }
        if (Test-Path -LiteralPath $retiredPath) { Remove-Item -LiteralPath $retiredPath }
    }
    $keyDirectory = Join-Path $runtimeRoot '.generated'
    New-Item -ItemType Directory -Force -Path $keyDirectory | Out-Null
    $labSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    & icacls.exe $keyDirectory /inheritance:r /grant:r "*${labSid}:(OI)(CI)F" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict the local private-key directory ACL.' }
    $keyFile = Join-Path $keyDirectory 'id_ed25519'
    if ((Test-Path -LiteralPath $keyFile) -xor (Test-Path -LiteralPath "$keyFile.pub")) { throw 'Incomplete SSH key pair; inspect .generated before continuing.' }
    if (-not (Test-Path -LiteralPath $keyFile)) {
        $sshKeygen = Find-Tool 'ssh-keygen' @('C:\Windows\System32\OpenSSH\ssh-keygen.exe')
        if (-not $sshKeygen) { throw 'Windows OpenSSH client is required for key generation.' }
        $start = New-Object Diagnostics.ProcessStartInfo
        $start.FileName = $sshKeygen
        $start.Arguments = '-q -t ed25519 -N "" -C interview-vagrant -f "' + $keyFile + '"'
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $process = [Diagnostics.Process]::Start($start)
        $process.WaitForExit()
        if ($process.ExitCode -ne 0) { throw 'SSH key generation failed.' }
    }
    Write-Host "Runtime prepared: $runtimeRoot"
}

function Assert-Provider {
    if (-not $vagrantExe -or -not $vboxExe) { throw 'Install Windows Vagrant and VirtualBox first. Run lab.ps1 check for details.' }
}

function Test-Preflight {
    Assert-Provider
    foreach ($relative in @('vagrant\Vagrantfile','vagrant\payload\verify-lab.py',
        'kubespray\group_vars\k8s_cluster.yml','gitops\vagrant\resume\resources.yaml','apps\resume\index.html')) {
        if (-not (Test-Path -LiteralPath (Join-Path $sourceRoot $relative))) { throw "Missing source: $relative" }
    }
    if ((@($machineNames | Sort-Object) -join ',') -ne 'bastion,cp1,worker1,worker2') { throw 'Expected four lab VMs.' }
    $addresses = @($machineNames | ForEach-Object { $sourceConfig.nodes.$_.ip })
    if (@($addresses | Select-Object -Unique).Count -ne 4) { throw 'Duplicate VM IP address.' }
    foreach ($name in $machineNames) {
        $node = $sourceConfig.nodes.$name
        $address = $null
        if (-not [Net.IPAddress]::TryParse($node.ip, [ref]$address) -or $node.ip -notmatch '^192\.168\.56\.') {
            throw "Invalid host-only address for $name"
        }
        if ($node.memory_mb -lt 1024 -or $node.cpus -lt 1) { throw "Invalid VM sizing: $name" }
    }
    $memory = ($machineNames | ForEach-Object { $sourceConfig.nodes.$_.memory_mb } | Measure-Object -Sum).Sum
    $physical = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
    if ($memory / 1024 -gt $physical - 2) { throw 'VM allocation leaves less than 2 GiB for Windows.' }
    $freeMemory = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
    if ($freeMemory -lt 2) { Write-Warning "Windows has $freeMemory GiB available; existing VMs are included in usage." }
    $driveName = [IO.Path]::GetPathRoot($runtimeRoot).Substring(0,1)
    $freeDisk = [math]::Round((Get-PSDrive -Name $driveName).Free / 1GB, 1)
    $initialized = Test-Path -LiteralPath $marker
    if ($initialized) { Assert-Runtime }
    if ($freeDisk -lt 2) { throw 'Less than 2 GiB free on the runtime drive.' }
    if ($freeDisk -lt 80) { Write-Warning "Runtime drive has $freeDisk GiB free; allow at least 80 GiB for a new lab." }
    $ports = @([int]$sourceConfig.host_http_port, [int]$sourceConfig.host_https_port)
    if ($ports[0] -eq $ports[1] -or @($ports | Where-Object { $_ -lt 1024 -or $_ -gt 65535 }).Count) {
        throw 'Invalid or conflicting HTTP/HTTPS host ports.'
    }
    $vmIdPath = Join-Path $runtimeRoot '.vagrant\machines\worker1\virtualbox\id'
    $workerId = if (Test-Path -LiteralPath $vmIdPath) { (Get-Content -LiteralPath $vmIdPath -Raw).Trim() } else { '' }
    $workerProcessId = 0
    if ($workerId) {
        $vmInfo = @(& $vboxExe showvminfo $workerId --machinereadable)
        if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect the registered worker1 VM.' }
        if ($vmInfo -contains 'VMState="running"') {
            # Windows can hide an elevated VBoxHeadless command line. Its current
            # VM log still identifies the process without broadening permissions.
            $vmLog = @(& $vboxExe showvminfo $workerId --log 0)
            if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect the current worker1 VM log.' }
            foreach ($line in ($vmLog | Select-Object -First 40)) {
                if ($line -match 'Process ID: (\d+)') { $workerProcessId = [int]$Matches[1]; break }
            }
        }
    }
    $listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    foreach ($port in $ports) {
        if (@($listeners | Where-Object { $_.Port -eq $port }).Count) {
            $connections = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction Stop)
            foreach ($connection in $connections) {
                $owner = Get-CimInstance Win32_Process -Filter "ProcessId = $($connection.OwningProcess)"
                $isLab = $workerId -and $owner -and $owner.Name -match '^(VirtualBoxVM|VBoxHeadless)\.exe$' -and
                    (($owner.CommandLine -and $owner.CommandLine.Contains($workerId)) -or
                     ($workerProcessId -gt 0 -and $workerProcessId -eq $connection.OwningProcess))
                if (-not $isLab) { throw "Host port $port is occupied by another process (PID $($connection.OwningProcess))." }
            }
            Write-Host "PASS: port $port is owned by this lab's worker1."
        }
    }
    & $vagrantExe --version
    if ($LASTEXITCODE -ne 0) { throw 'Vagrant version check failed.' }
    & $vboxExe --version
    if ($LASTEXITCODE -ne 0) { throw 'VirtualBox version check failed.' }
    Write-Host "PASS: source=$sourceRoot; VMs=$($machineNames.Count); allocation=$($memory / 1024) GiB; physical=$physical GiB; disk free=$freeDisk GiB"
}

function Sync-Payload {
    Invoke-Vagrant @('provision','bastion','--provision-with','payload,refresh-payload')
}

function Install-Cluster {
    # Re-upload the current payload before every Kubespray run.
    Invoke-Vagrant @('provision','bastion')
    Invoke-Vagrant @('ssh','bastion','-c','bash /opt/interview/cluster.sh')
}

function Test-Gateway {
    Invoke-Vagrant @('ssh','bastion','-c','bash /opt/interview/smoke.sh')
    $uri = 'http://127.0.0.1:' + $sourceConfig.host_http_port
    $page = Invoke-WebRequest -Uri $uri -UseBasicParsing -TimeoutSec 20
    if ($page.Content -notmatch 'interview-lab gateway works') { throw 'Unexpected HTTP response from forwarded port.' }
    Write-Host "PASS: Windows -> $uri -> Cilium Gateway -> worker2 Pod"
}

function Install-Platform {
    Sync-Payload
    Invoke-Vagrant @('ssh','bastion','-c','bash /opt/interview/platform.sh')
    Export-WebAccess
}

function Install-Resume {
    Sync-Payload
    Invoke-Vagrant @('ssh','bastion','-c','bash /opt/interview/resume.sh')
    Export-WebAccess
}

function Export-WebAccess {
    Push-Location -LiteralPath $runtimeRoot
    try {
        $accessJson = & $vagrantExe ssh bastion -c 'cat /home/vagrant/.local/share/interview-lab/web/web-access.json'
        if ($LASTEXITCODE -ne 0) { throw 'Could not retrieve web access details.' }
        $access = ($accessJson -join "`n") | ConvertFrom-Json
        $ca = & $vagrantExe ssh bastion -c 'cat /home/vagrant/.local/share/interview-lab/web/ca.crt'
        if ($LASTEXITCODE -ne 0) { throw 'Could not retrieve the public lab CA certificate.' }
        $generated = Join-Path $runtimeRoot '.generated'
        [IO.File]::WriteAllText((Join-Path $generated 'web-access.json'), ($access | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding($false)))
        [IO.File]::WriteAllText((Join-Path $generated 'web-ca.crt'), ($ca -join "`n") + "`n", (New-Object Text.UTF8Encoding($false)))
        Write-Host "Argo CD: $($access.argocd_url)"
        Write-Host "Keycloak: $($access.keycloak_admin_url)"
        if ($access.PSObject.Properties.Name -contains 'resume_url') { Write-Host "Resume: $($access.resume_url)" }
        if ($access.PSObject.Properties.Name -contains 'ceph_dashboard_url') { Write-Host "Ceph Dashboard: $($access.ceph_dashboard_url)" }
        Write-Host "Credentials: $generated\web-access.json (stored under the protected local profile directory)"
        Write-Host "Public lab CA: $generated\web-ca.crt (not automatically trusted by Windows)"
    } finally { Pop-Location }
}

switch ($Action) {
    'help' {
        Write-Host 'Install: check -> validate -> up -> cluster -> smoke -> storage -> platform -> resume -> monitoring'
        Write-Host 'Inspect: status | verify [-Stage cluster|storage|platform|resume|monitoring|all] [-WaitSeconds 300]'
        Write-Host 'Functional checks: verify -Stage all -Deep (logins, permission probes and a temporary Job)'
        Write-Host 'Refresh code after git pull: sync (no package or Kubernetes installation)'
        Write-Host 'Operate: ssh [-Machine NAME] | halt | resume-publish | monitoring'
        Write-Host 'Advanced: stage | deploy (Kubernetes + HTTP smoke only) | pg-ceph (legacy migration)'
        Write-Host 'Destructive: destroy (deletes VMs and Vagrant-managed disks; asks for confirmation)'
        Write-Host 'See docs/vagrant.md for commands, expected results and troubleshooting.'
    }
    'check' {
        Test-Preflight
    }
    'stage' { Stage-Lab }
    'sync' { Assert-Provider; Assert-Runtime; Stage-Lab; Sync-Payload }
    'validate' { Stage-Lab; Invoke-Vagrant @('validate') }
    'up' { Assert-Provider; Stage-Lab; Invoke-Vagrant @('validate'); Invoke-Vagrant @('up','--provider=virtualbox','--no-parallel') }
    'cluster' { Assert-Provider; Stage-Lab; Install-Cluster }
    'smoke' { Assert-Runtime; Test-Gateway }
    'platform' { Assert-Provider; Stage-Lab; Install-Platform }
    'storage' {
        Assert-Provider; Stage-Lab
        Sync-Payload
        Invoke-Vagrant @('ssh','bastion','-c','/opt/interview/.venv/bin/python /opt/interview/resume/storage.py')
    }
    'pg-ceph' {
        Assert-Provider; Stage-Lab
        Sync-Payload
        Invoke-Vagrant @('ssh','bastion','-c','/opt/interview/.venv/bin/python /opt/interview/platform/migrate-postgres-ceph.py')
    }
    'resume' { Assert-Provider; Stage-Lab; Install-Resume }
    'monitoring' {
        Assert-Provider; Stage-Lab
        Sync-Payload
        Invoke-Vagrant @('ssh','bastion','-c','/opt/interview/.venv/bin/python /opt/interview/resume/monitoring.py')
    }
    'resume-publish' {
        Assert-Provider; Stage-Lab
        Sync-Payload
        Invoke-Vagrant @('ssh','bastion','-c','/opt/interview/.venv/bin/python /opt/interview/resume/publish.py --replace')
    }
    'deploy' {
        Assert-Provider; Stage-Lab; Invoke-Vagrant @('validate')
        Invoke-Vagrant @('up','--provider=virtualbox','--no-parallel')
        Install-Cluster; Test-Gateway
    }
    'status' { Assert-Runtime; Invoke-Vagrant @('status') }
    'verify' {
        Assert-Runtime
        $verifyCommand = "/opt/interview/.venv/bin/python /opt/interview/verify-lab.py --stage $Stage --wait $WaitSeconds"
        if ($Deep) { $verifyCommand += ' --deep' }
        Invoke-Vagrant @('ssh','bastion','-c',$verifyCommand)
    }
    'ssh' { Assert-Runtime; Invoke-Vagrant @('ssh',$Machine) }
    'halt' { Assert-Runtime; Invoke-Vagrant @('halt') }
    'destroy' {
        Assert-Runtime
        Write-Host 'This deletes the lab VMs and their Vagrant-managed data disks. Vagrant will ask for confirmation.'
        Invoke-Vagrant @('destroy')
    }
}
