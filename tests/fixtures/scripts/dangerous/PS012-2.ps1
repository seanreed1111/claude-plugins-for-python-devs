# expect: PS012
[Net.ServicePointManager]::ServerCertificateValidationCallback = { $true }
