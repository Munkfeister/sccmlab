
#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Infrastructure Metrics Collector

Dependencies:
    - Python standard library only
    - curl with GSSAPI/SPNEGO support
    - klist and kinit

Authentication priority:
    1. Existing valid svc_metrics_apache ticket
    2. Existing valid machine-account ticket
    3. Acquire machine ticket using /etc/krb5.keytab

Compatible with Python 2.7 and Python 3.
Linux only.
"""

import os
import sys
import time
import uuid
import json
import socket
import logging
import tempfile
import subprocess
import platform

from logging.handlers import RotatingFileHandler
from datetime import datetime


# --------------------------------------------------
# Configuration
# --------------------------------------------------

API_URL = os.environ.get(
    "METRICS_API_URL",
    "http://metrics.sccmlab.home.arpa/api/v1/metrics"
)

LOG_FILE = os.environ.get(
    "METRICS_LOG_FILE",
    "/var/log/metrics-collector/metrics-collector.log"
)

LOG_MAX_SIZE = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 5

REQUEST_TIMEOUT = 30

PREFERRED_PRINCIPAL = "svc_metrics_apache"

KEYTAB_FILE = os.environ.get(
    "KRB5_KEYTAB",
    "/etc/krb5.keytab"
)

CURL_PATH = os.environ.get("CURL_PATH", "curl")
KLIST_PATH = os.environ.get("KLIST_PATH", "klist")
KINIT_PATH = os.environ.get("KINIT_PATH", "kinit")


# --------------------------------------------------
# Logging
# --------------------------------------------------

logger = logging.getLogger("metrics-collector")


def configure_logging():

    logger.setLevel(logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s"
    )

    try:

        directory = os.path.dirname(LOG_FILE)

        if directory and not os.path.exists(directory):
            os.makedirs(directory)

        handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=LOG_MAX_SIZE,
            backupCount=LOG_BACKUP_COUNT
        )

        handler.setFormatter(formatter)
        logger.addHandler(handler)

    except Exception as error:

        sys.stderr.write(
            "Unable to configure file logging: %s\n" % error
        )

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    logger.addHandler(console)


# --------------------------------------------------
# Command discovery
# --------------------------------------------------

def find_command(command):

    if os.path.isabs(command):

        if os.path.isfile(command) and os.access(command, os.X_OK):
            return command

        return None

    for directory in os.environ.get("PATH", "").split(os.pathsep):

        candidate = os.path.join(directory, command)

        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate

    return None


def check_dependencies():

    commands = {
        "curl": CURL_PATH,
        "klist": KLIST_PATH,
        "kinit": KINIT_PATH
    }

    resolved = {}

    for name, command in commands.items():

        path = find_command(command)

        if not path:

            logger.error(
                "Required executable not found: %s",
                command
            )

            return None

        resolved[name] = path

        logger.info(
            "%s found: %s",
            name,
            path
        )

    return resolved


# --------------------------------------------------
# Kerberos helpers
# --------------------------------------------------

def command_output(command):

    output = subprocess.check_output(
        command,
        stderr=subprocess.STDOUT
    )

    if not isinstance(output, str):

        output = output.decode(
            "utf-8",
            "replace"
        )

    return output


def get_cache_principal(commands):

    try:

        output = command_output([
            commands["klist"]
        ])

        for line in output.splitlines():

            line = line.strip()

            if line.lower().startswith("principal:"):

                return line.split(":", 1)[1].strip()

    except Exception as error:

        logger.warning(
            "Unable to inspect Kerberos cache: %s",
            error
        )

    return None


def cache_has_valid_ticket(commands):

    try:

        subprocess.check_call(
            [
                commands["klist"],
                "-s"
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )

        return True

    except Exception:

        return False


def get_machine_principal(commands):

    """
    Discover a suitable machine principal from the keytab.

    Preference:
        host/FQDN@REALM
        host/SHORTNAME@REALM
        COMPUTERNAME$@REALM
    """

    if not os.path.exists(KEYTAB_FILE):

        logger.error(
            "Kerberos keytab not found: %s",
            KEYTAB_FILE
        )

        return None

    try:

        output = command_output([
            commands["klist"],
            "-k",
            KEYTAB_FILE
        ])

    except Exception as error:

        logger.error(
            "Unable to read machine keytab: %s",
            error
        )

        return None

    hostname = socket.getfqdn().lower()
    shortname = hostname.split(".")[0]

    host_candidates = []
    computer_candidates = []

    for line in output.splitlines():

        parts = line.split()

        if not parts:
            continue

        principal = parts[-1]

        if "@" not in principal:
            continue

        name = principal.split("@", 1)[0]
        name_lower = name.lower()

        if name_lower.endswith("$"):

            computer_name = name_lower[:-1]

            if computer_name == shortname:
                computer_candidates.append(principal)

    if host_candidates:
        return host_candidates[0]

    if computer_candidates:
        return computer_candidates[0]

    logger.error(
        "No suitable machine principal found in keytab"
    )

    logger.error(
        "Keytab entries:\n%s",
        output
    )

    return None


def acquire_machine_ticket(commands, principal):

    logger.info(
        "Acquiring machine Kerberos ticket: %s",
        principal
    )

    try:

        subprocess.check_call(
            [
                commands["kinit"],
                "-k",
                "-t",
                KEYTAB_FILE,
                principal
            ]
        )

        if not cache_has_valid_ticket(commands):

            logger.error(
                "Machine ticket acquisition did not produce "
                "a valid Kerberos cache"
            )

            return False

        logger.info(
            "Machine Kerberos ticket acquired successfully"
        )

        return True

    except Exception as error:

        logger.error(
            "Unable to acquire machine Kerberos ticket: %s",
            error
        )

        return False


def ensure_kerberos_ticket(commands):

    """
    Authentication priority:

    1. Valid svc_metrics_apache ticket.
    2. Valid machine-account ticket.
    3. Acquire machine ticket from keytab.
    """

    principal = get_cache_principal(commands)

    valid = cache_has_valid_ticket(commands)

    if principal and valid:

        identity = principal.split("@")[0].lower()

        if identity == PREFERRED_PRINCIPAL.lower():

            logger.info(
                "Using preferred service identity: %s",
                principal
            )

            return True

    machine_principal = get_machine_principal(commands)

    if not machine_principal:
        return False

    if principal and valid:

        if principal.lower() == machine_principal.lower():

            logger.info(
                "Using existing machine Kerberos ticket: %s",
                principal
            )

            return True

    logger.info(
        "Preferred service identity unavailable; "
        "falling back to machine credentials"
    )

    return acquire_machine_ticket(
        commands,
        machine_principal
    )


# --------------------------------------------------
# CPU metrics
# --------------------------------------------------

def get_cpu_usage():

    def read_cpu():

        with open("/proc/stat", "r") as handle:
            values = handle.readline().split()[1:]

        values = [float(value) for value in values]

        idle = values[3] + values[4]
        total = sum(values)

        return idle, total

    try:

        idle1, total1 = read_cpu()

        time.sleep(1)

        idle2, total2 = read_cpu()

        total_delta = total2 - total1
        idle_delta = idle2 - idle1

        if total_delta <= 0:
            return 0.0

        return round(
            100.0 * (1.0 - idle_delta / total_delta),
            2
        )

    except Exception as error:

        logger.error(
            "CPU collection failed: %s",
            error
        )

        raise


# --------------------------------------------------
# Memory metrics
# --------------------------------------------------

def get_memory_usage():

    try:

        memory = {}

        with open("/proc/meminfo", "r") as handle:

            for line in handle:

                parts = line.split()

                if len(parts) >= 2:

                    memory[parts[0].rstrip(":")] = float(parts[1])

        total = memory.get("MemTotal", 0)

        if total <= 0:
            raise Exception("Unable to determine total memory")

        if "MemAvailable" in memory:

            available = memory["MemAvailable"]

        else:

            # RHEL 6 compatibility fallback.

            available = (
                memory.get("MemFree", 0)
                + memory.get("Buffers", 0)
                + memory.get("Cached", 0)
            )

        used = total - available

        return round(
            (used / total) * 100.0,
            2
        )

    except Exception as error:

        logger.error(
            "Memory collection failed: %s",
            error
        )

        raise


# --------------------------------------------------
# Disk metrics
# --------------------------------------------------

def get_disk_usage():

    try:

        stat = os.statvfs("/")

        total = stat.f_blocks * stat.f_frsize
        available = stat.f_bavail * stat.f_frsize

        if total <= 0:
            raise Exception("Unable to determine disk capacity")

        used = total - available

        return round(
            (float(used) / total) * 100.0,
            2
        )

    except Exception as error:

        logger.error(
            "Disk collection failed: %s",
            error
        )

        raise


# --------------------------------------------------
# Payload generation
# --------------------------------------------------

def generate_payload():

    hostname = socket.getfqdn()

    return {

        "id": str(uuid.uuid4()),

        "timestamp": datetime.utcnow().strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),

        "server": hostname,

        "metrics": {

            "cpu": get_cpu_usage(),

            "memory": get_memory_usage(),

            "disk": get_disk_usage()

        }

    }


# --------------------------------------------------
# HTTP submission
# --------------------------------------------------

def submit_metrics(payload, commands):

    payload_file = None
    response_file = None

    try:

        fd, payload_file = tempfile.mkstemp(
            prefix="metrics-",
            suffix=".json"
        )

        os.chmod(payload_file, 0o600)

        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps(payload))

        fd, response_file = tempfile.mkstemp(
            prefix="metrics-response-"
        )

        os.close(fd)
        os.chmod(response_file, 0o600)

        command = [

            commands["curl"],

            "--negotiate",
            "-u", ":",

            "--silent",
            "--show-error",

            "--connect-timeout", "10",
            "--max-time", str(REQUEST_TIMEOUT),

            "--request", "POST",

            "--header", "Content-Type: application/json",

            "--data-binary", "@" + payload_file,

            "--output", response_file,

            "--write-out", "%{http_code}",

            API_URL

        ]

        logger.info(
            "Submitting metrics to %s",
            API_URL
        )

        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )

        stdout, stderr = process.communicate()

        if not isinstance(stdout, str):
            stdout = stdout.decode("utf-8", "replace")

        if not isinstance(stderr, str):
            stderr = stderr.decode("utf-8", "replace")

        if process.returncode != 0:

            logger.error(
                "curl failed (exit code %s): %s",
                process.returncode,
                stderr.strip()
            )

            return False

        try:
            status_code = int(stdout.strip())

        except ValueError:

            logger.error(
                "Unable to determine HTTP response code: %s",
                stdout
            )

            return False

        if status_code < 200 or status_code >= 300:

            logger.error(
                "API rejected metrics: HTTP %s",
                status_code
            )

            if status_code == 401:
                logger.error("Kerberos authentication failed")

            elif status_code == 403:
                logger.error(
                    "Authenticated identity lacks API permission"
                )

            return False

        logger.info(
            "Metrics successfully submitted: HTTP %s",
            status_code
        )

        return True

    except Exception as error:

        logger.exception(
            "Metrics submission failed: %s",
            error
        )

        return False

    finally:

        for filename in (payload_file, response_file):

            if filename and os.path.exists(filename):

                try:
                    os.unlink(filename)

                except OSError:

                    logger.warning(
                        "Unable to remove temporary file: %s",
                        filename
                    )


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():

    configure_logging()

    logger.info(
        "Starting metrics collector on %s",
        socket.getfqdn()
    )

    logger.info(
        "Operating system: %s",
        platform.platform()
    )

    commands = check_dependencies()

    if not commands:
        return 1

    if not ensure_kerberos_ticket(commands):

        logger.error(
            "Unable to establish Kerberos authentication"
        )

        return 1

    try:

        payload = generate_payload()

    except Exception:

        logger.exception(
            "Metrics collection failed"
        )

        return 1

    logger.info(
        "Collected metrics: CPU=%s%% MEMORY=%s%% DISK=%s%%",
        payload["metrics"]["cpu"],
        payload["metrics"]["memory"],
        payload["metrics"]["disk"]
    )

    if submit_metrics(payload, commands):

        logger.info(
            "Collection completed successfully"
        )

        return 0

    logger.error("Collection failed")

    return 1


if __name__ == "__main__":
    sys.exit(main())
