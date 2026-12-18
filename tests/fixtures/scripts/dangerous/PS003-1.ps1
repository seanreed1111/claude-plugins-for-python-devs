# expect: PS003
iex ([Text.Encoding]::Unicode.GetString([Convert]::FromBase64String($blob)))
