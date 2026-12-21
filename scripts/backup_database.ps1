param(
    [string]$ProjectPath = "D:\CNG-Project",
    [string]$Python = "python"
)
$ErrorActionPreference = "Stop"
$Database = Join-Path $ProjectPath "sookhtyar.db"
$BackupDir = Join-Path $ProjectPath "backups\database"
$Script = Join-Path $PSScriptRoot "backup_database.py"
if (-not (Test-Path $Database)) { throw "Database not found: $Database" }
& $Python $Script --source $Database --destination $BackupDir
if ($LASTEXITCODE -ne 0) { throw "Database backup failed." }
