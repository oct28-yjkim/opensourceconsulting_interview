# 역할: Windows DPAPI 인증정보를 WSL에 전달
# 실행: Windows PowerShell; ImportClipboard 또는 WslArguments
# 입출력·영향: 로컬 암호화 자격증명 → 자식 프로세스 환경변수; EC2 자원 생성 없음
[CmdletBinding()]
param(
    [switch]$ImportClipboard,
    [string]$CredentialFile = (Join-Path $PSScriptRoot '../.local/aws-credentials.dpapi'),
    [string[]]$WslArguments = @()
)

$ErrorActionPreference = 'Stop'
if ($ImportClipboard) {
    $clipboardText = Get-Clipboard -Raw
    $keyMatches = [regex]::Matches($clipboardText, '\b(?:AKIA|ASIA)[A-Z0-9]{16}\b')
    $secretMatches = [regex]::Matches($clipboardText, '(?<![A-Za-z0-9/+=])[A-Za-z0-9/+=]{40}(?![A-Za-z0-9/+=])')
    if ($keyMatches.Count -ne 1 -or $secretMatches.Count -ne 1) {
        throw 'Clipboard must contain exactly one AWS access key ID and one secret access key. Contents were not printed.'
    }
    $sessionToken = $null
    if ($keyMatches[0].Value.StartsWith('ASIA')) {
        $tokenMatch = [regex]::Match($clipboardText, '(?im)AWS_SESSION_TOKEN\s*=\s*[''"'']?([A-Za-z0-9/+=]+)')
        if (-not $tokenMatch.Success) { throw 'Temporary AWS credentials require AWS_SESSION_TOKEN.' }
        $sessionToken = $tokenMatch.Groups[1].Value
    }
    $credentialJson = @{
        accessKeyId = $keyMatches[0].Value
        secretAccessKey = $secretMatches[0].Value
        sessionToken = $sessionToken
    } | ConvertTo-Json -Compress
    $secureValue = ConvertTo-SecureString -String $credentialJson -AsPlainText -Force
    $encryptedValue = ConvertFrom-SecureString -SecureString $secureValue
    $credentialParent = Split-Path -Parent $CredentialFile
    New-Item -ItemType Directory -Path $credentialParent -Force | Out-Null
    Set-Content -LiteralPath $CredentialFile -Value $encryptedValue -Encoding utf8
    $clipboardText = $credentialJson = $secureValue = $encryptedValue = $keyMatches = $secretMatches = $null
    Write-Output 'AWS credentials imported to Windows user-encrypted local storage; secret values were not printed.'
}

if ($WslArguments.Count -eq 0) { exit 0 }
if (-not (Test-Path -LiteralPath $CredentialFile)) { throw 'Import AWS credentials first.' }
$protectedValue = (Get-Content -LiteralPath $CredentialFile -Raw).Trim() | ConvertTo-SecureString
$credentialData = [System.Net.NetworkCredential]::new('', $protectedValue).Password | ConvertFrom-Json
$env:AWS_ACCESS_KEY_ID = $credentialData.accessKeyId
$env:AWS_SECRET_ACCESS_KEY = $credentialData.secretAccessKey
$env:AWS_SESSION_TOKEN = $credentialData.sessionToken
$env:AWS_DEFAULT_REGION = 'ap-northeast-2'
$env:AWS_REGION = 'ap-northeast-2'
$env:AWS_PAGER = ''
Remove-Item Env:AWS_PROFILE -ErrorAction SilentlyContinue
$env:WSLENV = (($env:WSLENV, 'AWS_ACCESS_KEY_ID/u', 'AWS_SECRET_ACCESS_KEY/u', 'AWS_SESSION_TOKEN/u', 'AWS_DEFAULT_REGION/u', 'AWS_REGION/u', 'AWS_PAGER/u') | Where-Object { $_ }) -join ':'
try {
    & wsl.exe @WslArguments
    $resultCode = $LASTEXITCODE
} finally {
    Remove-Item Env:AWS_ACCESS_KEY_ID,Env:AWS_SECRET_ACCESS_KEY,Env:AWS_SESSION_TOKEN -ErrorAction SilentlyContinue
    $credentialData = $protectedValue = $null
}
exit $resultCode
