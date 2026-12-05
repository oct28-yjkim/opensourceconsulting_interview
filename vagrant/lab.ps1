# 역할: Windows 실행 창구
# 실행: Windows PowerShell의 lab 함수
# 입출력·영향: lab.json·소스 → VM 생성/설치/게시/조회/종료; 명령에 따라 영향이 다름
[CmdletBinding()]
param(
    [ValidateSet('help','up','cluster','bootstrap','publish','sync','check','status','ssh','halt')]
    [string]$Action = 'help',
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
    if (-not $vagrantExe) { throw 'Install Windows Vagrant 2.4.9+ first. See README.md.' }
    Push-Location -LiteralPath $runtimeRoot
    try {
        & $vagrantExe @Arguments
        if ($LASTEXITCODE -ne 0) { throw "Vagrant failed with exit code $LASTEXITCODE" }
    } finally { Pop-Location }
}

function Assert-Runtime {
    if (-not (Test-Path -LiteralPath $marker)) { throw 'Runtime is not initialized. Run lab.ps1 up first.' }
    if ((Get-Content -LiteralPath $marker -Raw).Trim() -ne 'opensourceconsulting_interview-vagrant-v1') {
        throw 'Runtime marker mismatch; refusing to use this directory.'
    }
}

# WSL 소스와 Windows VM 실행 폴더를 분리한다. .generated에는 이 PC 사용자만 접근한다.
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
    # 현재 설치 코드 목록으로 오래된 복사본만 정리한다. 데이터·키·inventory는 대상이 아니다.
    $payloadSource = Join-Path $PSScriptRoot 'payload'
    $payloadRoot = [IO.Path]::GetFullPath((Join-Path $runtimeRoot 'payload'))
    $codeFiles = @(Get-ChildItem -LiteralPath $payloadSource -Recurse -File | Where-Object { $_.Extension -in @('.sh','.py','.yaml','.yml','.cfg') } | ForEach-Object {
        $_.FullName.Substring($payloadSource.Length).TrimStart('\','/').Replace('\','/')
    })
    foreach ($required in @('cluster.sh','platform/install.py','resume/publish.py')) {
        if ($codeFiles -notcontains $required) { throw 'Incomplete payload source; cleanup stopped.' }
    }
    [IO.File]::WriteAllText((Join-Path $payloadRoot '.source-files'), ($codeFiles -join "`n")+"`n", (New-Object Text.UTF8Encoding($false)))
    foreach ($file in Get-ChildItem -LiteralPath $payloadRoot -Recurse -File) {
        $relative = $file.FullName.Substring($payloadRoot.Length).TrimStart('\','/').Replace('\','/')
        $ownedCode = $relative -match '^(platform/|resume/(?!content/))|^[^/]+\.(sh|py)$'
        if ($ownedCode -and $codeFiles -notcontains $relative) {
            $target = [IO.Path]::GetFullPath($file.FullName)
            if (-not $target.StartsWith($payloadRoot+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Cleanup target is outside payload.' }
            if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Refusing to clean a linked file.' }
            Remove-Item -LiteralPath $target
        }
    }
    $groups = Join-Path $runtimeRoot 'payload\inventory\group_vars'
    New-Item -ItemType Directory -Force -Path $groups | Out-Null
    Copy-Item -LiteralPath (Join-Path $sourceRoot 'kubespray\group_vars\k8s_cluster.yml') -Destination $groups -Force
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'lab.json') -Destination (Join-Path $runtimeRoot 'payload\lab.json') -Force
    $privateContent = Join-Path $sourceRoot '.local\resume-content'
    $contentSource = if (Test-Path -LiteralPath (Join-Path $privateContent 'index.html')) { '.local\resume-content' } else { 'gitops\vagrant\resume' }
    $from = Join-Path $sourceRoot $contentSource
    $to = Join-Path $payloadRoot 'resume\content'
    New-Item -ItemType Directory -Force -Path $to | Out-Null
    foreach ($name in @('index.html','resume.pdf')) {
        $file = Join-Path $from $name
        if (Test-Path -LiteralPath $file) { Copy-Item -LiteralPath $file -Destination $to -Force }
    }
    $hasPdf = Test-Path -LiteralPath (Join-Path $from 'resume.pdf')
    [IO.File]::WriteAllText((Join-Path $to 'selection.json'), (@{pdf=$hasPdf} | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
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

# 비밀번호를 화면에 출력하지 않고 접근이 제한된 파일에 저장한다.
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

# 1. Windows에서 VM을 만들고, 2. Bastion에서 해당 설치 파일을 실행한다.
switch ($Action) {
    'help' {
        Write-Host 'Install: up -> cluster (Kubespray -> Argo CD -> platform -> resume)'
        Write-Host 'Existing cluster: bootstrap (adopt existing resources; preserve data)'
        Write-Host 'Operate: status | check | ssh [-Machine bastion|cp1|worker1|worker2] | halt'
        Write-Host 'Update: sync (copy code only) | publish (replace resume, keep a private backup)'
        return
    }
    'status' { Assert-Runtime; Invoke-Vagrant @('status'); return }
    'ssh' { Assert-Runtime; Invoke-Vagrant @('ssh', $Machine); return }
    'halt' { Assert-Runtime; Invoke-Vagrant @('halt'); return }
}

# 설치나 점검 전에 현재 소스를 복사한다. VM 디스크와 비밀번호는 덮어쓰지 않는다.
if ($Action -ne 'up') { Assert-Runtime }
Stage-Lab
if ($Action -eq 'up') {
    if (-not $vboxExe) { throw 'Install Windows VirtualBox first.' }
    Invoke-Vagrant @('validate')
    Invoke-Vagrant @('up', '--provider=virtualbox', '--no-parallel')
    return
}
Invoke-Vagrant @('provision', 'bastion', '--provision-with', 'payload,refresh-payload')

# 이 표가 각 명령에서 실제로 실행하는 파일이다.
$commands = @{
    cluster = 'bash /opt/interview/cluster.sh'
    bootstrap = '/opt/interview/.venv/bin/python /opt/interview/platform/install.py'
    publish = '/opt/interview/.venv/bin/python /opt/interview/resume/publish.py --replace'
    check = 'bash /opt/interview/check.sh'
}
if ($commands.ContainsKey($Action)) {
    Invoke-Vagrant @('ssh', 'bastion', '-c', $commands[$Action])
}
if ($Action -in @('cluster', 'bootstrap')) { Export-WebAccess }
