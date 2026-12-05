[CmdletBinding()]
param(
    [ValidateSet('check','stage','validate','up','cluster','smoke','deploy','storage','platform','pg-ceph','resume','resume-publish','monitoring','status','ssh','halt','destroy')]
    [string]$Action = 'check',
    [string]$Machine = 'bastion',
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
    foreach ($retired in @('payload\haproxy.cfg', 'scripts\load-balancer.sh')) {
        $retiredPath = Join-Path $runtimeRoot $retired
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
    Invoke-Vagrant @('provision','bastion')
    Invoke-Vagrant @('ssh','bastion','-c','bash /opt/interview/platform.sh')
    Export-WebAccess
}

function Install-Resume {
    Invoke-Vagrant @('provision','bastion')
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
    'check' {
        $memory = ($machineNames | ForEach-Object { $sourceConfig.nodes.$_.memory_mb } | Measure-Object -Sum).Sum
        Write-Host "Source: $sourceRoot"
        Write-Host "Runtime: $runtimeRoot"
        Write-Host "VMs: $($machineNames -join ', '); total RAM: $($memory / 1024) GiB"
        Write-Host "Vagrant: $(if ($vagrantExe) { $vagrantExe } else { 'NOT INSTALLED' })"
        Write-Host "VirtualBox: $(if ($vboxExe) { $vboxExe } else { 'NOT INSTALLED' })"
        if ($vagrantExe) { & $vagrantExe --version }
        if ($vboxExe) { & $vboxExe --version }
        Write-Host 'Keep at least 80 GiB free for boxes, VM disks and images. WSL2/Hyper-V coexistence can affect VM performance.'
    }
    'stage' { Stage-Lab }
    'validate' { Stage-Lab; Invoke-Vagrant @('validate') }
    'up' { Assert-Provider; Stage-Lab; Invoke-Vagrant @('validate'); Invoke-Vagrant @('up','--provider=virtualbox','--no-parallel') }
    'cluster' { Assert-Provider; Stage-Lab; Install-Cluster }
    'smoke' { Assert-Runtime; Test-Gateway }
    'platform' { Assert-Provider; Stage-Lab; Install-Platform }
    'storage' {
        Assert-Provider; Stage-Lab
        Invoke-Vagrant @('provision','bastion')
        Invoke-Vagrant @('ssh','bastion','-c','/opt/interview/.venv/bin/python /opt/interview/resume/install.py --storage-only')
    }
    'pg-ceph' {
        Assert-Provider; Stage-Lab
        Invoke-Vagrant @('provision','bastion')
        Invoke-Vagrant @('ssh','bastion','-c','/opt/interview/.venv/bin/python /opt/interview/platform/migrate-postgres-ceph.py')
    }
    'resume' { Assert-Provider; Stage-Lab; Install-Resume }
    'monitoring' {
        Assert-Provider; Stage-Lab
        Invoke-Vagrant @('provision','bastion')
        Invoke-Vagrant @('ssh','bastion','-c','/opt/interview/.venv/bin/python /opt/interview/resume/monitoring.py')
    }
    'resume-publish' {
        Assert-Provider; Stage-Lab
        Invoke-Vagrant @('provision','bastion')
        Invoke-Vagrant @('ssh','bastion','-c','/opt/interview/.venv/bin/python /opt/interview/resume/publish.py --replace')
    }
    'deploy' {
        Assert-Provider; Stage-Lab; Invoke-Vagrant @('validate')
        Invoke-Vagrant @('up','--provider=virtualbox','--no-parallel')
        Install-Cluster; Test-Gateway
    }
    'status' { Assert-Runtime; Invoke-Vagrant @('status') }
    'ssh' { Assert-Runtime; Invoke-Vagrant @('ssh',$Machine) }
    'halt' { Assert-Runtime; Invoke-Vagrant @('halt') }
    'destroy' {
        Assert-Runtime
        Write-Host 'This deletes the lab VMs and their Vagrant-managed data disks. Vagrant will ask for confirmation.'
        Invoke-Vagrant @('destroy')
    }
}
