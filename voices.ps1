# voices.ps1 — emit the enabled SAPI5 voices as a compact JSON array.
# Used by the Hermes "sapi5" TTS provider for list_voices()/the voice picker.
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

try {
    Add-Type -AssemblyName System.Speech
} catch {
    Write-Error "System.Speech unavailable: $($_.Exception.Message)"
    exit 3
}

$rows = @()
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    foreach ($item in $synth.GetInstalledVoices()) {
        if (-not $item.Enabled) { continue }
        $info = $item.VoiceInfo
        $rows += [pscustomobject]@{
            name    = $info.Name
            culture = $info.Culture.Name
            gender  = [string]$info.Gender
        }
    }
} finally {
    try { $synth.Dispose() } catch { }
}

if ($rows.Count -eq 0) {
    "[]"
    exit 0
}

ConvertTo-Json -InputObject @($rows) -Compress
exit 0
