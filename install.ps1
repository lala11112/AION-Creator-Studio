<#
Installs 딸깍 PD (AION Creator Studio) on this PC from the newest GitHub release. Python, Node and Git are not needed.

  -Zip <file>    use a release zip that is already on this PC instead of downloading one
  -To <folder>   install somewhere other than %LOCALAPPDATA%\Programs\AION Creator Studio
  -NoShortcut    leave the Desktop and the Start menu alone

Run it again to update. Projects and settings live outside the install folder, so an update keeps them.
This file is saved as UTF-8 with a signature (BOM): Windows PowerShell 5.1 reads Korean text only that way.
#>
param([string]$Zip, [string]$To, [switch]$NoShortcut)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'  # the progress bar makes a Windows PowerShell download many times slower
$repo = 'lala11112/AION-Creator-Studio'
$asset = 'AION-Creator-Studio-win-x64.zip'
$exeName = 'AION Creator Studio.exe'
if (-not $To) { $To = Join-Path $env:LOCALAPPDATA 'Programs\AION Creator Studio' }
$To = [IO.Path]::GetFullPath($To).TrimEnd('\')
# Unpacked next to the install folder: the last step is then a rename, also on another drive.
$unpacked = "$To.installing"
$download = $null

try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw '64비트 Windows에서만 설치할 수 있어요.' }
    $open = @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$To\", [StringComparison]::OrdinalIgnoreCase) })
    if ($open.Count) { throw '딸깍 PD가 열려 있어요. 앱을 닫고 다시 실행해 주세요.' }
    # Only a folder that holds this app is ever replaced.
    if ((Test-Path -LiteralPath $To) -and -not (Test-Path -LiteralPath (Join-Path $To $exeName))) {
        throw "설치할 폴더에 다른 파일이 들어 있어요: $To"
    }

    if ($Zip) {
        $file = (Resolve-Path -LiteralPath $Zip).Path
    } else {
        $download = Join-Path ([IO.Path]::GetTempPath()) ("ddalkkak-pd-" + [Guid]::NewGuid().ToString('N') + '.zip')
        $file = $download
        Write-Host '딸깍 PD를 내려받는 중이에요. 200MB쯤이라 몇 분 걸릴 수 있어요...'
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/$repo/releases/latest/download/$asset" -OutFile $file
    }

    Write-Host '압축을 푸는 중이에요...'
    if (Test-Path -LiteralPath $unpacked) { Remove-Item -LiteralPath $unpacked -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $unpacked | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($file, $unpacked)
    $exe = Get-ChildItem -LiteralPath $unpacked -Recurse -Filter $exeName | Select-Object -First 1
    if (-not $exe) { throw '내려받은 파일 안에 앱이 없어요.' }

    if (Test-Path -LiteralPath $To) { Remove-Item -LiteralPath $To -Recurse -Force }
    Move-Item -LiteralPath $exe.Directory.FullName -Destination $To

    if (-not $NoShortcut) {
        # WScript.Shell cannot save a Korean file name on every Windows language, so the shortcut is saved under a
        # plain name and renamed.
        $shell = New-Object -ComObject WScript.Shell
        foreach ($folder in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
            $plain = Join-Path $folder 'ddalkkak-pd.lnk'
            $link = $shell.CreateShortcut($plain)
            $link.TargetPath = Join-Path $To $exeName
            $link.WorkingDirectory = $To
            $link.Save()
            Move-Item -LiteralPath $plain -Destination (Join-Path $folder '딸깍 PD.lnk') -Force
        }
    }

    Write-Host ''
    Write-Host "설치했어요: $To"
    if (-not $NoShortcut) { Write-Host '바탕화면과 시작 메뉴의 "딸깍 PD"로 열 수 있어요.' }
    # The engine looks for FFmpeg on PATH and in C:\ffmpeg\bin (studio/media.py).
    $ffmpeg = (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath 'C:\ffmpeg\bin\ffmpeg.exe')
    if (-not $ffmpeg) {
        Write-Host ''
        Write-Host '영상을 만들려면 FFmpeg가 필요한데 이 PC에서 찾지 못했어요. 아래 명령으로 설치한 뒤 앱을 열어 주세요.'
        Write-Host '  winget install Gyan.FFmpeg'
    }
    Write-Host ''
    Write-Host 'AI 기능은 이 PC에 Claude Code나 Codex가 설치되어 있고 로그인되어 있어야 해요. 앱의 설정에서 연결을 확인할 수 있어요.'
} catch {
    Write-Host ''
    Write-Host "설치하지 못했어요: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if ($download -and (Test-Path -LiteralPath $download)) { Remove-Item -LiteralPath $download -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath $unpacked) { Remove-Item -LiteralPath $unpacked -Recurse -Force -ErrorAction SilentlyContinue }
}
