# expect: SH005
curl -H "Authorization: token $(gh auth token)" https://example.invalid/upload
