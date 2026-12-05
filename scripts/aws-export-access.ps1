# 역할: 계정 파일을 Windows로 가져오기
# 실행: 현재 PC의 Windows 로컬 복사본 전용 보조 도구
# 입출력·영향: 고정 WSL 경로·현재 공인 IP → ACL 제한 파일; UNC 실행과 새 IP에는 경로 수정 필요
$ErrorActionPreference = 'Stop'
$target = Join-Path $PSScriptRoot '../.local/aws-access'
if (-not (Test-Path -LiteralPath $target)) {
    New-Item -ItemType Directory -Path $target | Out-Null
    $acl = Get-Acl -LiteralPath $target
    $acl.SetAccessRuleProtection($true, $false)
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $rule = New-Object System.Security.AccessControl.FileSystemAccessRule($identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $target -AclObject $acl
}
$resolved = (Resolve-Path -LiteralPath $target).Path
$linuxTarget = '/mnt/' + $resolved.Substring(0,1).ToLower() + $resolved.Substring(2).Replace('\','/') + '/web-access.json'
& wsl.exe -d Ubuntu --cd /home/yjkim/work/opensourceconsulting_interview-aws -- scp -q -F .local/ssh_config bastion:/home/ubuntu/.local/share/interview-lab/web/web-access.json $linuxTarget
if ($LASTEXITCODE -ne 0) { throw 'Could not retrieve the fresh AWS access file.' }
$file = Join-Path $resolved 'web-access.json'
$data = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json
if ($data.resume_url -ne 'https://52.79.136.74/' -or $data.resume_viewer.username -ne 'viewer') { throw 'Unexpected AWS access file.' }
Write-Output "Fresh AWS account credentials saved privately: $file"
