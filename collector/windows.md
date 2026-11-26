
# Windows Metrics Collector

## Overview

The Windows Metrics Collector periodically collects server performance
metrics and submits them to a central metrics API.

The collector is designed for deployment across an Active Directory
domain-joined Windows Server estate.

Each server authenticates using its own Active Directory computer
account through Kerberos / Windows Integrated Authentication.

No individual user credentials or separately created service
accounts are required.

The collector is intended to run as:

    NT AUTHORITY\SYSTEM

When running as Local System on a domain-joined server, Windows
uses the computer account when authenticating to network resources.

## Features

- CPU utilisation monitoring
- Physical memory utilisation monitoring
- System drive utilisation monitoring
- Automatic server identity through Windows authentication
- Unique UUID for every submission
- UTC timestamps
- JSON payload submission
- Error handling and continued operation after failures
- No additional PowerShell modules required

## Compatibility

| Component | Requirement |
|---|---|
| Operating system | Windows Server 2012 R2 and later |
| PowerShell | Windows PowerShell 4.0 or later |
| Authentication | Active Directory / Kerberos |
| Execution account | NT AUTHORITY\SYSTEM |
| HTTP client | Invoke-RestMethod |
| Network | HTTPS connectivity to API |

The script uses standard Windows management facilities,
including WMI and Windows performance counters.

## Distribution contents

metrics-collector/
    metrics-collector.ps1
    README.md

## Configuration

The following settings are defined at the beginning of
metrics-collector.ps1.

### API endpoint

    $ApiUrl = "https://metrics.example.com/api/metrics"

Change this to the URL of the metrics API.

### Collection interval

    $IntervalSeconds = 60

Metrics are collected every 60 seconds.

### Logging

    $LogFile = "C:\ProgramData\MetricsCollector\collector.log"

The collector creates its log directory automatically.

The current implementation writes log entries to a single file.

Puppet should manage log retention if this script is used
for long-running production collection.

## Authentication

The collector uses Windows Integrated Authentication.

The HTTP request uses:

    -UseDefaultCredentials

The Windows security context is used to authenticate against
Apache.

### Computer account authentication

The collector must run under:

    NT AUTHORITY\SYSTEM

When a domain-joined Windows server accesses network resources
under Local System, it normally authenticates using its
Active Directory computer account.

For example:

    WINDOWS01$

    WINDOWS02$

    WINDOWS03$

No computer account name or password needs to be configured
in the PowerShell script.

### Verify Kerberos authentication

Check the available Kerberos tickets:

    klist

To test the HTTP service ticket:

    klist get HTTP/metrics.example.com

Perform the test under the Local System security context
when validating the scheduled task.

Confirm that Apache identifies the request as the expected
computer account.

## Installation

The recommended installation method is Puppet.

### Directory structure

Install the application into:

    C:\Program Files\MetricsCollector\

Logs are written to:

    C:\ProgramData\MetricsCollector\

### Permissions

Recommended permissions:

    C:\Program Files\MetricsCollector\
        Administrators: Full Control
        SYSTEM: Full Control

    C:\ProgramData\MetricsCollector\
        SYSTEM: Modify
        Administrators: Full Control

The script should not be writable by ordinary users.

Puppet should create the directories and apply the
appropriate ACLs.

### Manual installation for testing

Create the application directory:

    New-Item -ItemType Directory `
        -Path "C:\Program Files\MetricsCollector" `
        -Force

Create the logging directory:

    New-Item -ItemType Directory `
        -Path "C:\ProgramData\MetricsCollector" `
        -Force

Copy metrics-collector.ps1 into the application directory.

## Execution

The collector should run continuously as a scheduled task
under the Local System account.

Recommended Task Scheduler settings:

| Setting | Value |
|---|---|
| Account | NT AUTHORITY\SYSTEM |
| Trigger | At system startup |
| Run whether user logged on | Yes |
| Run with highest privileges | Yes |
| Restart on failure | Yes |
| Multiple instances | Do not start a new instance |

### Example scheduled task creation

Run the following from an elevated PowerShell session:

    $Action = New-ScheduledTaskAction `
        -Execute "PowerShell.exe" `
        -Argument '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "C:\Program Files\MetricsCollector\metrics-collector.ps1"'

    $Trigger = New-ScheduledTaskTrigger -AtStartup

    $Principal = New-ScheduledTaskPrincipal `
        -UserId "SYSTEM" `
        -LogonType ServiceAccount `
        -RunLevel Highest

    $Settings = New-ScheduledTaskSettingsSet `
        -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 5) `
        -MultipleInstances IgnoreNew

    Register-ScheduledTask `
        -TaskName "MetricsCollector" `
        -Action $Action `
        -Trigger $Trigger `
        -Principal $Principal `
        -Settings $Settings `
        -Description "Collects and submits server metrics"

Puppet should manage the scheduled task and ensure that
the task is enabled.

## Testing

Before enabling the scheduled task through Puppet:

1. Verify domain membership.
2. Verify DNS resolution.
3. Verify time synchronisation.
4. Verify Kerberos authentication.
5. Verify connectivity to Apache.
6. Run the collector manually.
7. Confirm that messages arrive in the API and RabbitMQ.

Useful commands:

### Check domain membership

    Get-WmiObject Win32_ComputerSystem |
        Select-Object Name, Domain, PartOfDomain

### Check Kerberos tickets

    klist

### Request HTTP service ticket

    klist get HTTP/metrics.example.com

### Check CPU counter

    Get-Counter '\Processor(_Total)\% Processor Time'

### Check memory

    Get-WmiObject Win32_OperatingSystem |
        Select-Object TotalVisibleMemorySize, FreePhysicalMemory

### Check system drive

    Get-WmiObject Win32_LogicalDisk `
        -Filter "DeviceID='$env:SystemDrive'"

### Run collector manually

    & "C:\Program Files\MetricsCollector\metrics-collector.ps1"

For a meaningful authentication test, execute the collector
under the Local System account rather than an administrator's
interactive session.

## API payload

Each successful submission contains:

    {
        "id": "unique-guid",
        "timestamp": "2026-11-17T09:00:00.000000Z",
        "metrics": {
            "cpu": 25.4,
            "memory": 62.1,
            "disk": 71.8
        }
    }

The API / Apache integration is responsible for identifying
the authenticated server.

The client does not supply a trusted server identity.

## Logging

Log file:

    C:\ProgramData\MetricsCollector\collector.log

The collector records:

- Collector startup
- Successful metric submissions
- Collection failures
- HTTP submission failures

The current script does not implement automatic log rotation.

Puppet should configure log retention or a suitable
Windows log-management mechanism.

## Operational considerations

- The collector does not currently buffer failed submissions.
- Failed collection intervals are logged but not replayed.
- A new UUID is generated for every submission.
- The script uses the Windows computer account for authentication.
- The system drive is monitored rather than every mounted volume.
- The collector must be able to resolve and reach the Apache endpoint.
- Windows time synchronisation is important for Kerberos.

## Troubleshooting

### Authentication failure

Check:

- The server is domain joined.
- The Local System account is being used.
- DNS is resolving the Apache hostname correctly.
- The HTTP service principal name is registered correctly.
- The server clock is synchronised with the domain.
- Apache accepts the computer account identity.

### HTTP submission failure

Check:

- API URL.
- DNS resolution.
- Firewall rules.
- TLS certificate trust.
- Apache availability.
- API request schema.
- Apache authentication logs.

### Incorrect server identity

Check the authenticated principal in Apache.

Verify that the request is coming from the computer account,
not an interactive administrator account.

### Script execution failure

Check:

- PowerShell execution policy.
- Script permissions.
- Scheduled task configuration.
- Windows event logs.
- Collector log file.

## Puppet deployment recommendation

Puppet should manage:

- Application directory.
- PowerShell script.
- Directory permissions.
- Log directory.
- Scheduled task.
- Startup configuration.
- Script updates.
- Scheduled task configuration.

The scheduled task should run as Local System and start
automatically after a server reboot.

Puppet should restart the task when the script changes.

## Initial deployment

Deploy initially to one Windows Server.

Verify:

1. The scheduled task runs as Local System.
2. Kerberos authentication succeeds.
3. Apache sees the expected computer account.
4. Metrics arrive in the API.
5. Messages are stored in RabbitMQ.
6. Failures are logged appropriately.

Once validated, deploy to the remaining Windows Server estate.
