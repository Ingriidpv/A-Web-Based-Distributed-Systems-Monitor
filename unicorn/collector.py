"""Netdata metric collection and storage.

This module queries the Netdata HTTP API on each machine in the Tailscale
network, parses the JSON responses, and stores the results as MetricSnapshot
rows in the database.
"""

import json
import subprocess
import logging
from datetime import datetime, timezone

import requests

from .models import db, MetricSnapshot

logger = logging.getLogger(__name__)

# Netdata API query parameters:
#   chart  = which metric (system.cpu, system.ram, etc.)
#   after  = -1 means "latest single second of data"
#   points = 1 means "aggregate into one data point"
#   format = json
NETDATA_PORT = 19999
REQUEST_TIMEOUT = 2  # seconds — keep short so one slow peer doesn't block

# Maps each metric group to its Netdata chart name
CHART_MAP = {
    'cpu': 'system.cpu',
    'ram': 'system.ram',
    'io': 'system.io',
    'net': 'system.net',
}


def get_tailscale_peers():
    """Discover all machines on the Tailscale network.

    Runs 'tailscale status --json' and parses the output.
    Returns a list of dicts: [{'ip': '100.x.y.z', 'hostname': 'server1'}, ...]
    Includes self (your own machine) as the first entry.
    """
    try:
        result = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True, text=True, timeout=10,
            check=False
        )
        if result.returncode != 0:
            logger.error("tailscale status failed: %s", result.stderr)
            return []

        data = json.loads(result.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        logger.error("Failed to get tailscale peers: %s", exc)
        return []

    peers = []

    # Add self
    self_node = data.get("Self", {})
    if self_node:
        addrs = self_node.get("TailscaleIPs", [])
        if addrs:
            peers.append({
                'ip': addrs[0],
                'hostname': self_node.get("HostName", "unknown"),
            })

    # Add all peers
    peer_map = data.get("Peer", {})
    for peer in peer_map.values():
        addrs = peer.get("TailscaleIPs", [])
        if addrs:
            peers.append({
                'ip': addrs[0],
                'hostname': peer.get("HostName", "unknown"),
            })

    return peers


def fetch_chart(ip, chart_name):
    """Fetch a single Netdata chart from a machine.

    Args:
        ip: Tailscale IP address (e.g., '100.72.5.10')
        chart_name: Netdata chart identifier (e.g., 'system.cpu')

    Returns:
        dict mapping label names to values, e.g.:
        {'user': 5.2, 'system': 3.1, 'idle': 91.7}

    Raises:
        requests.RequestException: if the request fails
        (KeyError, IndexError, ValueError): if the response is malformed

    The Netdata JSON response looks like:
        {"labels": ["time", "user", "system", "idle"],
         "data": [[1713600000, 5.2, 3.1, 91.7]]}
    We zip labels[1:] with data[0][1:] to skip the "time" column.
    """
    url = f"http://{ip}:{NETDATA_PORT}/api/v1/data"
    params = {
        'chart': chart_name,
        'after': -1,
        'points': 1,
        'format': 'json',
        'options': 'absolute',
    }
    resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()

    labels = payload['labels']   # ["time", "user", "system", "idle", ...]
    values = payload['data'][0]  # [timestamp, 5.2, 3.1, 91.7, ...]

    # Skip index 0 (time), zip the rest into a dict
    return dict(zip(labels[1:], values[1:]))


def collect_machine(ip):
    """Collect all four metric groups from a single machine.

    Returns a dict ready to be passed to MetricSnapshot(**result).
    If the machine is completely unreachable, all metric values are None
    and error_message describes the problem.
    If individual charts fail, those fields are None but others are populated.
    """
    now = datetime.now(timezone.utc)
    result = {
        'ip_address': ip,
        'timestamp': now,
        'cpu_user': None, 'cpu_system': None, 'cpu_idle': None,
        'mem_used': None, 'mem_free': None, 'mem_cached': None, 'mem_buffers': None,
        'disk_read': None, 'disk_write': None,
        'net_received': None, 'net_sent': None,
        'error_message': None,
    }
    errors = []

    # CPU — system.cpu chart
    try:
        cpu = fetch_chart(ip, CHART_MAP['cpu'])
        # Sum all non-idle fields to get total CPU usage
        # Chart returns: user, system, nice, iowait, irq, softirq, steal, guest, idle
        result['cpu_user'] = cpu.get('user', 0)
        result['cpu_system'] = cpu.get('system', 0)
        result['cpu_idle'] = cpu.get('idle', 0)
    except Exception as exc:
        errors.append(f"CPU: {exc}")
        logger.warning("Failed to collect CPU from %s: %s", ip, exc)

    # Memory — system.ram chart
    try:
        ram = fetch_chart(ip, CHART_MAP['ram'])
        result['mem_used'] = ram.get('used', 0)
        result['mem_free'] = ram.get('free', 0)
        result['mem_cached'] = ram.get('cached', 0)
        result['mem_buffers'] = ram.get('buffers', 0)
    except Exception as exc:
        errors.append(f"Memory: {exc}")
        logger.warning("Failed to collect Memory from %s: %s", ip, exc)

    # Disk I/O — system.io chart
    try:
        io_data = fetch_chart(ip, CHART_MAP['io'])
        result['disk_read'] = abs(io_data.get('in', 0))
        result['disk_write'] = abs(io_data.get('out', 0))
    except Exception as exc:
        errors.append(f"Disk: {exc}")
        logger.warning("Failed to collect Disk I/O from %s: %s", ip, exc)

    # Network — system.net chart
    try:
        net = fetch_chart(ip, CHART_MAP['net'])
        result['net_received'] = abs(net.get('received', 0))
        result['net_sent'] = abs(net.get('sent', 0))
    except Exception as exc:
        errors.append(f"Network: {exc}")
        logger.warning("Failed to collect Network from %s: %s", ip, exc)

    if errors:
        result['error_message'] = "; ".join(errors)

    return result


def collect_all_machines(app):
    """Run a full collection round across all machines.

    This is the function called by APScheduler every 10 minutes.
    It must run inside an application context because it accesses the database.

    Critical design decisions:
    - Each machine is wrapped in its own try/except so one failure
      never stops collection from the remaining machines.
    - Results are committed in a single batch at the end for efficiency.
    """
    with app.app_context():
        peers = get_tailscale_peers()
        if not peers:
            logger.warning("No Tailscale peers found, skipping collection")
            return

        logger.info("Starting metric collection for %d machines", len(peers))
        snapshots = []

        for peer in peers:
            ip = peer['ip']
            try:
                result = collect_machine(ip)
                snapshot = MetricSnapshot(**result)
                snapshots.append(snapshot)
            except Exception as exc:
                # Absolute last resort: if even creating the snapshot fails,
                # store a minimal error record
                logger.error("Unexpected error collecting from %s: %s", ip, exc)
                snapshot = MetricSnapshot(
                    ip_address=ip,
                    timestamp=datetime.now(timezone.utc),
                    error_message=f"Collection failed: {exc}"
                )
                snapshots.append(snapshot)

        # Batch insert all snapshots
        try:
            db.session.add_all(snapshots)
            db.session.commit()
            logger.info("Stored %d metric snapshots", len(snapshots))
        except Exception as exc:
            db.session.rollback()
            logger.error("Failed to commit snapshots: %s", exc)
