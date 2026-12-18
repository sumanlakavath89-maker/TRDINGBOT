# Register Stage 49 Automated Daily Paper Trading at 00:15 IST (Windows Task Scheduler)
$Action = New-ScheduledTaskAction -Execute "python" -Argument "stage49_daily_paper_runner.py --fetch" -WorkingDirectory "c:\Users\suman\OneDrive\Desktop\coindcx bot"
$Trigger = New-ScheduledTaskTrigger -Daily -At 12:15AM
Register-ScheduledTask -TaskName "CoinDCX_Stage49_Daily_Paper" -Action $Action -Trigger $Trigger -Description "Stage 49 Paper-Only Daily Runner (00:15 IST)" -Force
