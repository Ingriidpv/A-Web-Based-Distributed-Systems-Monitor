"""API blueprint: JSON endpoints for dashboard data."""

from functools import wraps
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request, current_app
from flask_login import login_required, current_user

from .models import db, MetricSnapshot
from .collector import get_tailscale_peers, collect_machine, collect_all_machines

api_bp = Blueprint('api', __name__, url_prefix='/api')


def admin_required(func):
    """Decorator that enforces admin role at the API level.

    Returns 403 JSON for non-admin users. This is separate from
    template-level hiding — even if someone crafts a direct API
    request, they'll be blocked.
    """
    @wraps(func)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            return jsonify({'error': 'Admin access required'}), 403
        return func(*args, **kwargs)
    return wrapper


@api_bp.route('/realtime')
@login_required
def realtime():
    """Fetch live metrics from all machines via Netdata API.

    This does NOT read from the database — it queries Netdata directly
    so the dashboard always shows current data. The database is for
    historical storage only.

    Returns JSON: {machines: [{ip, hostname, online, metrics: {...}}, ...],
                   summary: {online, offline, total}}
    """
    peers = get_tailscale_peers()
    machines = []

    for peer in peers:
        ip = peer['ip']
        data = collect_machine(ip)

        # Determine if machine is online (at least one metric succeeded)
        online = data['error_message'] is None or any(
            data[k] is not None
            for k in ['cpu_user', 'mem_used', 'disk_read', 'net_received']
        )

        machine_info = {
            'ip': ip,
            'hostname': peer['hostname'],
            'online': online,
            'metrics': {
                'cpu_user': data['cpu_user'],
                'cpu_system': data['cpu_system'],
                'cpu_idle': data['cpu_idle'],
                'mem_used': data['mem_used'],
                'mem_free': data['mem_free'],
                'mem_cached': data['mem_cached'],
                'mem_buffers': data['mem_buffers'],
                'disk_read': data['disk_read'],
                'disk_write': data['disk_write'],
                'net_received': data['net_received'],
                'net_sent': data['net_sent'],
            },
            'error': data['error_message'],
            'last_seen': datetime.now(timezone.utc).isoformat() if online else None,
        }

        # Calculate convenience percentages
        if data['cpu_user'] is not None and data['cpu_idle'] is not None:
            machine_info['cpu_percent'] = round(100.0 - data['cpu_idle'], 1)
        else:
            machine_info['cpu_percent'] = None

        if data['mem_used'] is not None and data['mem_free'] is not None:
            total_mem = (data['mem_used'] or 0) + (data['mem_free'] or 0) + \
                        (data['mem_cached'] or 0) + (data['mem_buffers'] or 0)
            if total_mem > 0:
                machine_info['mem_percent'] = round(
                    (data['mem_used'] / total_mem) * 100, 1
                )
            else:
                machine_info['mem_percent'] = 0
        else:
            machine_info['mem_percent'] = None

        machines.append(machine_info)

    online_count = sum(1 for m in machines if m['online'])
    return jsonify({
        'machines': machines,
        'summary': {
            'online': online_count,
            'offline': len(machines) - online_count,
            'total': len(machines),
        }
    })


# ---------------------------------------------------------------------------
# Time range parsing for historical queries
# ---------------------------------------------------------------------------

RANGE_MAP = {
    '1h': timedelta(hours=1),
    '6h': timedelta(hours=6),
    '24h': timedelta(hours=24),
    '7d': timedelta(days=7),
    '30d': timedelta(days=30),
}


@api_bp.route('/history/<ip_address>')
@admin_required
def history(ip_address):
    """Return historical metrics for a specific machine.

    Query param 'range' determines the time window (default: 24h).
    Only accessible to admin users.

    The query filters by ip_address and timestamp, both of which are
    covered by our composite index, so this stays fast even with
    weeks of accumulated data.
    """
    time_range = request.args.get('range', '24h')
    delta = RANGE_MAP.get(time_range, timedelta(hours=24))
    since = datetime.now(timezone.utc) - delta

    snapshots = MetricSnapshot.query.filter(
        MetricSnapshot.ip_address == ip_address,
        MetricSnapshot.timestamp >= since,
    ).order_by(MetricSnapshot.timestamp.asc()).all()

    return jsonify({
        'ip_address': ip_address,
        'range': time_range,
        'data': [s.to_dict() for s in snapshots],
    })


@api_bp.route('/cluster/comparison')
@admin_required
def cluster_comparison():
    """Return average CPU and memory usage across all machines.

    Uses the most recent snapshot for each machine (subquery finds the
    max timestamp per IP, then we join back to get those rows).
    Admin-only.
    """
    # Subquery: latest timestamp per machine
    from sqlalchemy import func

    latest_subq = db.session.query(
        MetricSnapshot.ip_address,
        func.max(MetricSnapshot.timestamp).label('max_ts'),
    ).group_by(MetricSnapshot.ip_address).subquery()

    # Join to get the actual rows
    latest_snapshots = MetricSnapshot.query.join(
        latest_subq,
        db.and_(
            MetricSnapshot.ip_address == latest_subq.c.ip_address,
            MetricSnapshot.timestamp == latest_subq.c.max_ts,
        )
    ).all()

    comparison = []
    for snap in latest_snapshots:
        cpu_pct = None
        if snap.cpu_idle is not None:
            cpu_pct = round(100.0 - snap.cpu_idle, 1)

        mem_pct = None
        if snap.mem_used is not None and snap.mem_free is not None:
            total = (snap.mem_used or 0) + (snap.mem_free or 0) + \
                    (snap.mem_cached or 0) + (snap.mem_buffers or 0)
            if total > 0:
                mem_pct = round((snap.mem_used / total) * 100, 1)

        comparison.append({
            'ip_address': snap.ip_address,
            'cpu_percent': cpu_pct,
            'mem_percent': mem_pct,
            'timestamp': snap.timestamp.isoformat() if snap.timestamp else None,
        })

    return jsonify({'machines': comparison})


@api_bp.route('/collect', methods=['POST'])
@admin_required
def trigger_collection():
    """Manually trigger a metric collection round. Admin-only."""
    collect_all_machines(current_app._get_current_object())
    return jsonify({'status': 'Collection complete'})
