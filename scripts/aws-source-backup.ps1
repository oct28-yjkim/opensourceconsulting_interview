$ErrorActionPreference='Stop'
$rootPath=Split-Path -Parent $PSScriptRoot
$backupPath=Join-Path $rootPath '.local/aws-migration'
New-Item -ItemType Directory -Path $backupPath -Force | Out-Null
$acl=Get-Acl -LiteralPath $backupPath
if (-not $acl.AreAccessRulesProtected) {
  $acl.SetAccessRuleProtection($true,$false)
  $identity=[System.Security.Principal.WindowsIdentity]::GetCurrent().User
  $rule=[System.Security.AccessControl.FileSystemAccessRule]::new($identity,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
  $acl.AddAccessRule($rule)
  Set-Acl -LiteralPath $backupPath -AclObject $acl
}
$sshPath='C:/Windows/System32/OpenSSH/ssh.exe'
$scpPath='C:/Windows/System32/OpenSSH/scp.exe'
$keyPath=Join-Path $env:LOCALAPPDATA 'InterviewLab/vagrant/.vagrant/machines/bastion/virtualbox/private_key'
$knownHosts=Join-Path $rootPath '.local/source-known-hosts'
$scriptText=Get-Content -LiteralPath (Join-Path $PSScriptRoot 'aws-source-backup.sh') -Raw
$scriptText | & $sshPath -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$knownHosts" -i $keyPath -p 2202 vagrant@127.0.0.1 'tr -d "\r" | bash'
if ($LASTEXITCODE -ne 0) { throw 'Source backup failed' }
foreach ($name in @('keycloak.dump','source-counts.txt','platform-secrets.json','resume-secrets.json')) {
  & $scpPath -q -o BatchMode=yes -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$knownHosts" -i $keyPath -P 2202 "vagrant@127.0.0.1:/home/vagrant/.local/share/interview-lab/web/aws-migration/$name" (Join-Path $backupPath $name)
  if ($LASTEXITCODE -ne 0) { throw 'Private source backup transfer failed' }
}
Write-Output 'Private migration backup copied to the access-restricted local folder; no credential values printed.'
