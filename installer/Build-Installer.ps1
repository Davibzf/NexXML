# Gera output/NexXML-Setup.exe, output/NexXML-Windows-x64.zip e output/SHA256SUMS.txt.
#
# Assinatura Authenticode (opcional): defina NEXXML_SIGN_PFX_BASE64 (certificado
# de assinatura de código em .pfx, em Base64) e NEXXML_SIGN_PFX_PASSWORD. Sem eles,
# a assinatura é pulada com aviso. Com NEXXML_REQUIRE_SIGNATURE=true, a falta do
# certificado interrompe o build. NEXXML_SIGN_TIMESTAMP_URL troca o servidor de
# carimbo de tempo (RFC 3161). As somas SHA-256 são calculadas depois da assinatura.
param([string]$OutputDirectory = "output")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

$script:SignThumbprint = $null
$script:SignTool = $null
$timestampUrl = if ($env:NEXXML_SIGN_TIMESTAMP_URL) { $env:NEXXML_SIGN_TIMESTAMP_URL } else { "http://timestamp.digicert.com" }

function Initialize-Signing {
    if (-not $env:NEXXML_SIGN_PFX_BASE64 -or -not $env:NEXXML_SIGN_PFX_PASSWORD) {
        if ($env:NEXXML_REQUIRE_SIGNATURE -eq "true") { throw "Assinatura exigida, mas o certificado não foi configurado." }
        Write-Warning "Certificado de assinatura não configurado: o instalador e o NexXML.exe saem SEM assinatura Authenticode."
        return
    }
    $script:SignTool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
    if (-not $script:SignTool) { throw "signtool.exe (Windows SDK) não encontrado." }
    $pfx = Join-Path ([IO.Path]::GetTempPath()) "nexxml-sign-$([guid]::NewGuid()).pfx"
    try {
        [IO.File]::WriteAllBytes($pfx, [Convert]::FromBase64String($env:NEXXML_SIGN_PFX_BASE64))
        $password = ConvertTo-SecureString $env:NEXXML_SIGN_PFX_PASSWORD -AsPlainText -Force
        $cert = Import-PfxCertificate -FilePath $pfx -CertStoreLocation Cert:\CurrentUser\My -Password $password
        $script:SignThumbprint = $cert.Thumbprint
    } finally {
        Remove-Item $pfx -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-Sign([string]$Path) {
    if (-not $script:SignThumbprint) { return }
    & $script:SignTool sign /sha1 $script:SignThumbprint /s My /fd SHA256 /tr $timestampUrl /td SHA256 /d "NexXML" $Path
    if ($LASTEXITCODE -ne 0) { throw "Falha ao assinar $(Split-Path $Path -Leaf)." }
    & $script:SignTool verify /pa /q $Path
    if ($LASTEXITCODE -ne 0) { throw "A assinatura de $(Split-Path $Path -Leaf) não foi validada." }
}

function Remove-SigningCertificate {
    if ($script:SignThumbprint) {
        Remove-Item "Cert:\CurrentUser\My\$($script:SignThumbprint)" -Force -ErrorAction SilentlyContinue
    }
}

Initialize-Signing
try {

$version = (Select-String -Path "nexxml/__init__.py" -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value
if (-not $version) { throw "Versão não encontrada em nexxml/__init__.py." }
$parts = ($version.Split(".") + @("0", "0", "0"))[0..3] -join ", "

New-Item -ItemType Directory -Force -Path build, $OutputDirectory | Out-Null
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($parts), prodvers=($parts)),
  kids=[
    StringFileInfo([StringTable('041604B0', [
      StringStruct('CompanyName', 'Bezratech'),
      StringStruct('FileDescription', 'NexXML - XML de NFC-e pelo portal da SVRS'),
      StringStruct('FileVersion', '$version'),
      StringStruct('InternalName', 'NexXML'),
      StringStruct('LegalCopyright', 'Davi Bezerra Fraga. Licença MIT.'),
      StringStruct('OriginalFilename', 'NexXML.exe'),
      StringStruct('ProductName', 'NexXML'),
      StringStruct('ProductVersion', '$version')])]),
    VarFileInfo([VarStruct('Translation', [1046, 1200])])
  ]
)
"@ | Set-Content -Encoding UTF8 build/version_info.txt

python -m PyInstaller --noconfirm --clean --distpath dist --workpath build/pyinstaller installer/NexXML.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller falhou." }
if (-not (Test-Path "dist/NexXML/NexXML.exe")) { throw "NexXML.exe não foi gerado." }
Invoke-Sign (Resolve-Path "dist/NexXML/NexXML.exe").Path

$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 não encontrado." }
& $iscc "/DAppVersion=$version" "/O$((Resolve-Path $OutputDirectory).Path)" installer/NexXML.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup falhou." }
Invoke-Sign (Resolve-Path (Join-Path $OutputDirectory "NexXML-Setup.exe")).Path

$zip = Join-Path $OutputDirectory "NexXML-Windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path "dist/NexXML" -DestinationPath $zip

Push-Location $OutputDirectory
Get-FileHash -Algorithm SHA256 NexXML-Setup.exe, NexXML-Windows-x64.zip |
  ForEach-Object { "{0}  {1}" -f $_.Hash.ToLower(), (Split-Path $_.Path -Leaf) } |
  Set-Content -Encoding ascii SHA256SUMS.txt
Pop-Location
} finally {
    Remove-SigningCertificate
}
$signed = if ($script:SignThumbprint) { "assinado" } else { "sem assinatura" }
Write-Host "NexXML $version pronto em $OutputDirectory ($signed)"
