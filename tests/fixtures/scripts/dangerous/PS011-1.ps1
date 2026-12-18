# expect: PS011
Register-ScheduledTask -TaskName Updater -Action $action -Trigger $trigger
