
# Linux Metrics Collector

## Overview

The Linux Metrics Collector periodically collects server performance
metrics and submits them to a central metrics API.

The collector is designed for deployment across an Active Directory
domain-joined Linux estate, including older RHEL 6 installations.

Each server authenticates using its own Active Directory computer
account through Kerberos.

No individual user credentials or separately created service
accounts are required.

## Features

- CPU utilisation monitoring
- Physical memory utilisation monitoring
- Root filesystem utilisation monitoring
- Automatic hostname detection
- Automatic Kerberos principal discovery
- Kerberos authentication using the existing machine keytab
- Automatic Kerberos ticket acquisition
- Unique UUID for each submission
- UTC timestamps
- Automatic log rotation
- Error handling and continued operation after failures
- No third-party Python dependencies

## Compatibility

| Component | Requirement |
|---|---|
| Operating system | RHEL 6 and later |
| Python | 2.6, 2.7 or 3.x |
| Authentication | Kerberos / Active Directory |
| Keytab | /etc/krb5.keytab |
| HTTP client | curl with GSSAPI/SPNEGO |
| SELinux | Enforcing, permissive or disabled |

## Distribution contents

metrics-collector/
    metrics-collector.py
    README.md

## Configuration

The following settings are defined at the beginning of
metrics-collector.py.

### API endpoint

    API_URL = "https://metrics.example.com/api/metrics"

Change this to the URL of the metrics API.

### Kerberos keytab

    KERBEROS_KEYTAB = "/etc/krb5.keytab"

The collector uses the existing Linux machine keytab.

No individual credentials are stored in the script.

### Collection interval

    INTERVAL_SECONDS = 60

Metrics are collected every 60 seconds.

### CPU sampling

    CPU_SAMPLE_SECONDS = 1

CPU utilisation is calculated over a one-second sampling interval.

### Disk monitoring

    DISK_PATH = "/"

The collector currently monitors the root filesystem.

### Logging

    LOG_DIRECTORY = "/var/log/metrics-collector"

    LOG_MAX_BYTES = 5 * 1024 * 1024

    LOG_BACKUP_COUNT = 5

Logs are rotated automatically when they reach 5 MB.

Five previous log files are retained.

No external logrotate configuration is required.

## Prerequisites

The following components must be available:

- Python
- curl
- Kerberos client utilities
- A valid Active Directory machine keytab
- Network connectivity to the metrics API

On RHEL systems, the relevant packages are commonly:

    python
    curl
    krb5-workstation

Package names and Python versions depend on the operating system
release and enabled repositories.

### Verify curl Kerberos support

Run:

    curl --version

Check that GSSAPI/SPNEGO support is available.

The curl executable must support:

    --negotiate

### Verify the machine keytab

Run:

    klist -kte /etc/krb5.keytab

The keytab should contain a principal associated with the
local computer account.

The collector automatically discovers a matching principal
using the local hostname.

Principal selection preference:

1. COMPUTERNAME$@REALM
2. host/COMPUTERNAME@REALM
3. host/COMPUTERNAME.FQDN@REALM
4. RestrictedKrbHost equivalents

If no matching principal is found, the collector logs an error
and exits.

Note that host principals and computer-account principals
may appear differently to Apache. Verify the authenticated
identity during initial deployment.

## Installation

The recommended installation method is Puppet.

### Directory structure

Install the application into:

    /opt/metrics-collector/

Logs are written to:

    /var/log/metrics-collector/

### Permissions

Recommended permissions:

    /opt/metrics-collector/
        owner: root
        group: root
        mode: 0755

    metrics-collector.py
        owner: root
        group: root
        mode: 0750

    /var/log/metrics-collector/
        owner: root
        group: root
        mode: 0750

The collector should initially run as root.

This allows it to read the machine keytab and manage its log files.

The machine keytab must not be made world-readable.

### Manual installation for testing

Create the application directory:

    mkdir -p /opt/metrics-collector

Create the log directory:

    mkdir -p /var/log/metrics-collector

Install the Python script:

    chmod 750 /opt/metrics-collector/metrics-collector.py

Set ownership:

    chown -R root:root /opt/metrics-collector

    chown root:root /var/log/metrics-collector

Set log directory permissions:

    chmod 750 /var/log/metrics-collector

## Kerberos authentication

The collector automatically discovers its machine principal
from the local keytab.

It obtains a Kerberos ticket using:

    kinit -k -t /etc/krb5.keytab PRINCIPAL

The ticket is then used by curl to authenticate to Apache
using SPNEGO.

No interactive login is required.

The collector acquires a ticket before each submission.

The service must run under an account that can read the
keytab and use its Kerberos credential cache.

For the initial deployment, root is recommended.

### Manual Kerberos testing

Identify the principal:

    klist -kte /etc/krb5.keytab

Acquire a ticket:

    kinit -k -t /etc/krb5.keytab 'SERVERNAME$@REALM'

Check the ticket:

    klist

Test connectivity and authentication against the API.

Use an appropriate test POST payload rather than a GET request
if the API only supports POST.

## Service management

Puppet should manage the collector as a continuously running
service.

Recommended service name:

    metrics-collector

The service should:

- Start automatically at system startup.
- Run continuously.
- Restart after unexpected termination.
- Run as root initially.
- Be stopped cleanly during Puppet-managed upgrades.

For RHEL 7 and later, use a systemd service.

For RHEL 6, use a SysV init script.

Puppet should select the appropriate service implementation
based on the operating system release.

## SELinux

The collector is designed to run using the existing SELinux
policy and execution domain.

No custom SELinux policy module is required.

SELinux should remain enforcing.

Puppet should:

- Create the application and log directories.
- Preserve appropriate default SELinux file contexts.
- Run restorecon when required.
- Avoid changing the context of /etc/krb5.keytab.
- Avoid enabling broad SELinux network permissions.

Check the current SELinux state:

    getenforce

Inspect file contexts:

    ls -Zd /opt/metrics-collector
    ls -Zd /var/log/metrics-collector
    ls -Z /etc/krb5.keytab

Restore default contexts where appropriate:

    restorecon -Rv /opt/metrics-collector
    restorecon -Rv /var/log/metrics-collector

Do not assign arbitrary SELinux types.

### SELinux troubleshooting

If the collector cannot access a resource, inspect AVC denials:

    ausearch -m AVC -ts recent

On systems where available:

    audit2why

Investigate the actual denial before making policy changes.

Do not disable SELinux to resolve application problems.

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

    /var/log/metrics-collector/metrics-collector.log

Rotation:

    Maximum file size: 5 MB
    Backup files: 5

Rotation is handled internally by Python's
RotatingFileHandler.

No logrotate configuration is necessary.

Logs include:

- Collector startup
- Detected hostname
- Discovered Kerberos principal
- Kerberos authentication results
- Successful metric submissions
- Collection failures
- HTTP submission failures
- Fatal startup errors

View current logs:

    tail -f /var/log/metrics-collector/metrics-collector.log

## Testing

Before enabling the service through Puppet:

1. Verify the machine hostname.
2. Verify the machine keytab.
3. Verify Kerberos authentication.
4. Verify curl GSSAPI support.
5. Verify connectivity to Apache.
6. Verify SELinux has not blocked required operations.
7. Run the collector manually.
8. Verify that messages arrive in the API/RabbitMQ.

Useful commands:

    hostname -f

    klist -kte /etc/krb5.keytab

    curl --version

    getenforce

    tail -f /var/log/metrics-collector/metrics-collector.log

## Troubleshooting

### No matching machine principal found

Check:

    hostname -f

    klist -kte /etc/krb5.keytab

The machine hostname and keytab principal must correspond.

### Kerberos authentication failed

Check:

- System time synchronisation.
- DNS resolution.
- Domain controller connectivity.
- Keytab validity.
- Kerberos realm configuration.
- Machine account password/keytab synchronisation.

### curl authentication failed

Check that curl has GSSAPI support.

Check that the Kerberos ticket was successfully acquired.

Check that Apache accepts the principal and that the HTTP
service SPN is configured correctly.

### HTTP submission failed

Check:

- API URL.
- DNS resolution.
- Firewall rules.
- TLS certificate trust.
- Apache availability.
- API request schema.
- Apache authentication logs.

### Permission denied

Check filesystem permissions and SELinux AVC records.

Do not disable SELinux as a workaround.

## Operational considerations

- The collector does not currently buffer failed submissions.
- Failed collection intervals are logged but not replayed.
- A new UUID is generated for every submission.
- Kerberos credentials are acquired before each submission.
- The collector currently monitors only the root filesystem.
- Memory calculations on older RHEL 6 kernels use an approximation
  based on MemFree, Buffers and Cached.

## Deployment recommendation

Deploy initially to:

1. One RHEL 6 server.
2. One newer RHEL server.

Verify that both authenticate successfully using their
own computer accounts.

Confirm the authenticated identity in Apache and verify
that messages are arriving in RabbitMQ.

Once validated, deploy across the remaining Linux estate
using Puppet.
