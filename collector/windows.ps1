
# metrics-collector.ps1

# ---------------- CONFIGURATION ----------------

$ApiUrl = "http://metrics.sccmlab.home.arpa/api/v1/metrics"
$IntervalSeconds = 60
$LogFile = "C:\ProgramData\MetricsCollector\collector.log"

# ------------------------------------------------

# Create log directory
$LogDirectory = Split-Path $LogFile

if (!(Test-Path $LogDirectory)) {
    New-Item -ItemType Directory -Path $LogDirectory -Force | Out-Null
}

function Write-Log {
    param([string]$Message)

    $Timestamp = (Get-Date).ToUniversalTime().ToString("o")
    Add-Content -Path $LogFile -Value "[$Timestamp] $Message"
}

function Get-Metrics {

    # CPU utilisation
    $Cpu = (Get-Counter '\Processor(_Total)\% Processor Time').CounterSamples.CookedValue

    # Memory utilisation
    $OS = Get-WmiObject Win32_OperatingSystem

    $TotalMemory = [double]$OS.TotalVisibleMemorySize
    $FreeMemory = [double]$OS.FreePhysicalMemory

    $Memory = (($TotalMemory - $FreeMemory) / $TotalMemory) * 100

    # System drive utilisation
    $SystemDrive = $env:SystemDrive

    $Disk = Get-WmiObject Win32_LogicalDisk `
        -Filter "DeviceID='$SystemDrive'"

    $DiskUsage = (($Disk.Size - $Disk.FreeSpace) / $Disk.Size) * 100

    return @{
        cpu    = [math]::Round($Cpu, 2)
        memory = [math]::Round($Memory, 2)
        disk   = [math]::Round($DiskUsage, 2)
    }
}

Write-Log "Metrics collector started"

while ($true) {

    try {

        $Metrics = Get-Metrics

        $Payload = @{
            id        = [guid]::NewGuid().ToString()
            timestamp = (Get-Date).ToUniversalTime().ToString("o")
            metrics   = $Metrics
        }

        $Json = $Payload | ConvertTo-Json -Depth 5

        # Use Windows integrated authentication (Kerberos/Negotiate)
        $Response = Invoke-RestMethod `
            -Uri $ApiUrl `
            -Method Post `
            -ContentType "application/json" `
            -UseDefaultCredentials `
            -Body $Json `
            -ErrorAction Stop

        Write-Log "Successfully submitted metrics: $($Json)"

    }
    catch {

        Write-Log "ERROR: $($_.Exception.Message)"

    }

    Start-Sleep -Seconds $IntervalSeconds
}
