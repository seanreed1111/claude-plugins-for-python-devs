# expect: PS003
[ScriptBlock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($blob))).Invoke()
