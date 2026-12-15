param(
    [string[]]$Videos = @(
        'https://www.youtube.com/watch?v=jRGrNDV2mKc',
        'https://www.youtube.com/watch?v=FdBqOCS8LmM'
    ),
    [string]$Cache = '',
    [ValidateSet('auto','software','qsv','vaapi')][string]$Encoder = 'auto',
    [double]$CacheGB = 4
)
$ErrorActionPreference = 'Stop'
$env:PYTHONPATH = Join-Path $PSScriptRoot 'src'
$argsList = @('-m', 'pqms.cli', '--encoder', $Encoder, '--cache-gb', "$CacheGB")
if ($Cache) { $argsList += @('--cache', $Cache) }
$argsList += $Videos
& py @argsList
if ($LASTEXITCODE -ne 0) { throw "MediaServer failed with exit code $LASTEXITCODE" }
