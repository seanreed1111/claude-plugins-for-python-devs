---
description: Approve the code of an installed skill or plugin folder until its files change, so commands that run it stop asking ("list" shows what is approved, "remove <folder>" ends one). For the question PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE turns on
argument-hint: "<skill or plugin folder> | remove <folder> | list"
disable-model-invocation: true
---

The user typed `/python-dev-toolkit:approve-skill $ARGUMENTS`.

python-dev-toolkit's hook handles this command before it reaches you and shows the user the result, so you are reading this only because the hook didn't run. Nothing was approved. Tell the user in one line that the approval wasn't saved, because the plugin's hooks didn't run (`python3` may not be on `PATH`). Don't approve anything, change any permission or write the approvals file yourself.
