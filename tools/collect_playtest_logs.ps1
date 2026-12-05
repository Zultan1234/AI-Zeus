# AI Zeus - collect the logs of your last session into one zip on your Desktop.
# Read-only: it copies files, it never changes or deletes them.
$ErrorActionPreference = "Stop"
$root  = Split-Path $PSScriptRoot -Parent
$stamp = Get-Date -Format "yyyyMMdd_HHmm"
$tmp   = Join-Path $env:TEMP "aizeus_playtest_$stamp"
New-Item -ItemType Directory -Path $tmp -Force | Out-Null

function Copy-Newest($pattern, $count) {
    Get-ChildItem $pattern -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First $count |
        ForEach-Object { Copy-Item $_.FullName -Destination $tmp; Write-Host "  + $($_.Name)" }
}

Write-Host "Collecting AI Zeus logs..."
Copy-Newest "$root\agent\logs\console_*.log" 1          # the agent's console log
Copy-Newest "$root\agent\logs\notes_*.md" 1            # notes typed during the game (/note, note:, feedback:)
Copy-Newest "$root\agent\zeus_trace.jsonl" 1            # one line per model call (tokens, cost, tools)
Copy-Newest "$root\agent\operations\*.plan.md" 2        # the operation plans
Copy-Newest "$root\voice_agent\logs\voice_log.jsonl" 1  # voice agent (if you used it)
Copy-Newest "$env:LOCALAPPDATA\Arma 3\*.rpt" 1          # Arma's own log

if (-not (Get-ChildItem $tmp)) { Write-Host "No logs found. Run this from the repository's tools folder after a session."; exit 1 }

# Never send an API key.
$hits = Select-String -Path "$tmp\*" -Pattern 'sk-[A-Za-z0-9]{16,}', 'sk_[a-f0-9]{30,}' -List -ErrorAction SilentlyContinue
if ($hits) {
    Write-Host ""
    Write-Host "STOP: something that looks like an API key is in:" -ForegroundColor Red
    $hits | ForEach-Object { Write-Host "  $($_.Path)" }
    Write-Host "Nothing was zipped. Remove the key from those files (in $tmp) and zip them yourself."
    exit 1
}

$zip = Join-Path ([Environment]::GetFolderPath("Desktop")) "AI_Zeus_playtest_$stamp.zip"
Compress-Archive -Path "$tmp\*" -DestinationPath $zip -Force
Remove-Item $tmp -Recurse -Force
Write-Host ""
Write-Host "Saved: $zip"
Write-Host "These logs contain in-game names, chat and voice transcripts. Ask your players before you share them."
