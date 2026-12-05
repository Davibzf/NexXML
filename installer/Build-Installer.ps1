# Gera output/NexXML-Setup.exe, output/NexXML-Windows-x64.zip e output/SHA256SUMS.txt.
param([string]$OutputDirectory = "output")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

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

$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 não encontrado." }
& $iscc "/DAppVersion=$version" "/O$((Resolve-Path $OutputDirectory).Path)" installer/NexXML.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup falhou." }

$zip = Join-Path $OutputDirectory "NexXML-Windows-x64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path "dist/NexXML" -DestinationPath $zip

Push-Location $OutputDirectory
Get-FileHash -Algorithm SHA256 NexXML-Setup.exe, NexXML-Windows-x64.zip |
  ForEach-Object { "{0}  {1}" -f $_.Hash.ToLower(), (Split-Path $_.Path -Leaf) } |
  Set-Content -Encoding ascii SHA256SUMS.txt
Pop-Location
Write-Host "NexXML $version pronto em $OutputDirectory"
