# speak.ps1 — synthesize text with an installed Windows SAPI5 voice to a WAV file.
# Used by the Hermes "sapi5" TTS provider. Exit codes: 0 ok, 3 System.Speech missing,
# 4 text file missing, 5 empty text, 6 unknown voice, 7 no output written.
param(
    [Parameter(Mandatory = $true)][string]$TextPath,
    [Parameter(Mandatory = $true)][string]$OutPath,
    [string]$Voice = "",
    [double]$Speed = 1.0
)

$ErrorActionPreference = "Stop"

try {
    Add-Type -AssemblyName System.Speech
} catch {
    Write-Error "System.Speech unavailable: $($_.Exception.Message)"
    exit 3
}

if (-not (Test-Path -LiteralPath $TextPath)) {
    Write-Error "text file not found: $TextPath"
    exit 4
}

$text = [System.IO.File]::ReadAllText($TextPath, [System.Text.Encoding]::UTF8)
if ([string]::IsNullOrWhiteSpace($text)) {
    Write-Error "input text is empty"
    exit 5
}

$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $installed = @()
    foreach ($item in $synth.GetInstalledVoices()) {
        if ($item.Enabled) { $installed += $item.VoiceInfo.Name }
    }

    if ($Voice) {
        $chosen = $null
        if ($installed -contains $Voice) {
            $chosen = $Voice
        } else {
            $needle = $Voice.ToLowerInvariant()
            foreach ($name in $installed) {
                if ($name.ToLowerInvariant().Contains($needle)) { $chosen = $name; break }
            }
        }
        if (-not $chosen) {
            Write-Error ("voice not found: '" + $Voice + "'. Installed: " + ($installed -join " | "))
            exit 6
        }
        $synth.SelectVoice($chosen)
    }

    $rate = [int][Math]::Round(($Speed - 1.0) * 10.0)
    if ($rate -gt 10) { $rate = 10 }
    if ($rate -lt -10) { $rate = -10 }
    $synth.Rate = $rate

    $dir = Split-Path -Parent $OutPath
    if ($dir -and -not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
    if (Test-Path -LiteralPath $OutPath) {
        Remove-Item -LiteralPath $OutPath -Force
    }

    # System.Speech owns the file handle here; do not wrap it in manual stream disposal.
    $synth.SetOutputToWaveFile($OutPath)
    $synth.Speak($text)
} finally {
    try { $synth.Dispose() } catch { }
}

if (-not (Test-Path -LiteralPath $OutPath)) {
    Write-Error "no output file was written: $OutPath"
    exit 7
}

exit 0
