# Build Chira Launcher's Windows installer: PyInstaller bundles Python + Qt into one folder, Inno Setup packs it.
#
#   powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1 [-Python C:\path\python.exe]
#       -> dist\Chira_Launcher-<version>-x86_64-setup.exe and its .sha256
#
# Needs 64-bit Windows 10 or 11, Python 3.12+ and internet (pip; Inno Setup's compiler comes as a checked package,
# nothing is installed on the PC).
param([string]$Python = "python")
$ErrorActionPreference = "Stop"; $ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = "Tls12"
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
$Build = "$Root\build\windows"
$InnoUrl = "https://api.nuget.org/v3-flatcontainer/tools.innosetup/6.7.3/tools.innosetup.6.7.3.nupkg"
$InnoSha = "f780898e402ff80612cc8d9fcb8c6e02932bd1cb4c900ffdaa31f9341cfb49f4"

function Run { $exe, $rest = $args; $eap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
  & $exe @rest 2>&1 | ForEach-Object { "$_" }; $ErrorActionPreference = $eap
  if ($LASTEXITCODE) { throw "$exe failed with $LASTEXITCODE" } }

$Version = [regex]::Match((Get-Content "$Root\chira_settings.py" -Raw), '(?m)^APP_VERSION = "(\d+\.\d+\.\d+)"').Groups[1].Value
if (!$Version) { throw "APP_VERSION not found in chira_settings.py" }
if (Test-Path $Build) { Remove-Item -Recurse -Force $Build }
New-Item -ItemType Directory -Force $Build, "$Build\translations", "$Root\dist" | Out-Null

Write-Host "== Python environment"
Run $Python -m venv "$Build\venv"
$Bin = "$Build\venv\Scripts"
Run "$Bin\python.exe" -m pip install -q --disable-pip-version-check -r "$Root\requirements.txt" "pyinstaller>=6.10"

Write-Host "== Translations"
foreach ($ts in Get-ChildItem "$Root\translations\chira_*.ts") {
  if ($ts.BaseName -ne "chira_template") { Run "$Bin\pyside6-lrelease.exe" $ts.FullName -qm "$Build\translations\$($ts.BaseName).qm" | Out-Null }
}

Write-Host "== PyInstaller"
$V = $Version.Replace(".", ", ") + ", 0"
Set-Content "$Build\version.txt" -Encoding ascii @"
VSVersionInfo(ffi=FixedFileInfo(filevers=($V), prodvers=($V)), kids=[
  StringFileInfo([StringTable('040904B0', [StringStruct('CompanyName', 'malnon-labs'),
    StringStruct('FileDescription', 'Chira Launcher'), StringStruct('FileVersion', '$Version'),
    StringStruct('ProductName', 'Chira Launcher'), StringStruct('ProductVersion', '$Version'),
    StringStruct('OriginalFilename', 'chira.exe'), StringStruct('LegalCopyright', 'GPL-3.0-or-later')])]),
  VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"@
Run "$Bin\pyinstaller.exe" --noconfirm --clean --onedir --windowed --log-level WARN --name chira `
    --icon "$PSScriptRoot\chira.ico" --version-file "$Build\version.txt" `
    --distpath "$Build\dist" --workpath "$Build\work" --specpath $Build `
    --add-data "$Root\packaging\chira.png:." --add-data "$Root\icons:icons" --add-data "$Build\translations:translations" `
    --paths $Root "$Root\launcher.py"
Copy-Item "$Root\LICENSE" "$Build\dist\chira\LICENSE.txt"
Copy-Item "$Root\docs\THIRD-PARTY.md" "$Build\dist\chira\THIRD-PARTY.md"

Write-Host "== Installer"
Invoke-WebRequest $InnoUrl -OutFile "$Build\inno.zip" -UseBasicParsing
if ((Get-FileHash "$Build\inno.zip").Hash -ne $InnoSha) { throw "checksum mismatch: $InnoUrl" }
Expand-Archive "$Build\inno.zip" "$Build\inno"
Run "$Build\inno\tools\ISCC.exe" /Qp "/DVersion=$Version" "/DFrom=$Build\dist\chira" "/O$Root\dist" "$PSScriptRoot\chira.iss"
$Name = "Chira_Launcher-$Version-x86_64-setup.exe"
Set-Content "$Root\dist\$Name.sha256" ("{0}  {1}" -f (Get-FileHash "$Root\dist\$Name").Hash.ToLower(), $Name) -Encoding ascii
Write-Host ("== Done: dist\{0} ({1:n0} MB)" -f $Name, ((Get-Item "$Root\dist\$Name").Length / 1MB))
