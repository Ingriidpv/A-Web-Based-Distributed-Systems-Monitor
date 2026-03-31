import subprocess
import requests
from flask import Flask, render_template_string

app = Flask(__name__)

TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>COP4521 Distributed Systems Monitor</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 40px; background: #f5f5f5; }
        h1 { color: #333; }
        .summary { margin: 20px 0; }
        .badge { display: inline-block; padding: 6px 14px; border-radius: 12px; color: white; font-weight: bold; margin-right: 10px; }
        .badge-online { background: #28a745; }
        .badge-offline { background: #dc3545; }
        .badge-total { background: #007bff; }
        table { border-collapse: collapse; width: 100%; background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
        th, td { padding: 12px 16px; text-align: left; border-bottom: 1px solid #ddd; }
        th { background: #343a40; color: white; }
        tr:hover { background: #f1f1f1; }
        .dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 8px; }
        .dot-green { background: #28a745; }
        .dot-red { background: #dc3545; }
        .tag { padding: 3px 10px; border-radius: 8px; color: white; font-size: 0.85em; font-weight: bold; }
        .tag-up { background: #28a745; }
        .tag-down { background: #dc3545; }
    </style>
</head>
<body>
    <h1>COP4521 Distributed Systems Monitor</h1>
    <p>Machine: {{ my_ip }} ({{ my_hostname }})</p>

    <div class="summary">
        <span class="badge badge-online">Online: {{ online }}</span>
        <span class="badge badge-offline">Offline: {{ offline }}</span>
        <span class="badge badge-total">Total: {{ total }}</span>
    </div>

    <table>
        <tr>
            <th>Status</th>
            <th>Tailscale IP</th>
            <th>Hostname</th>
            <th>Netdata</th>
        </tr>
        {% for peer in peers %}
        <tr>
            <td>
                <span class="dot {{ 'dot-green' if peer.netdata_up else 'dot-red' }}"></span>
                <span class="tag {{ 'tag-up' if peer.netdata_up else 'tag-down' }}">{{ 'UP' if peer.netdata_up else 'DOWN' }}</span>
            </td>
            <td>{{ peer.ip }}</td>
            <td>{{ peer.hostname }}</td>
            <td>{{ peer.netdata_info }}</td>
        </tr>
        {% endfor %}
    </table>
</body>
</html>
"""

def get_tailscale_peers():
    result = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True)
    if result.returncode != 0:
        return [], "", ""

    import json
    data = json.loads(result.stdout)

    my_ip = ""
    my_hostname = ""
    self_node = data.get("Self", {})
    if self_node:
        addrs = self_node.get("TailscaleIPs", [])
        my_ip = addrs[0] if addrs else ""
        my_hostname = self_node.get("HostName", "")

    peers = []
    peer_map = data.get("Peer", {})
    for key, peer in peer_map.items():
        addrs = peer.get("TailscaleIPs", [])
        ip = addrs[0] if addrs else "unknown"
        hostname = peer.get("HostName", "unknown")
        peers.append({"ip": ip, "hostname": hostname})

    # Also include self
    if my_ip:
        peers.insert(0, {"ip": my_ip, "hostname": my_hostname})

    return peers, my_ip, my_hostname

def check_netdata(ip):
    try:
        r = requests.get(f"http://{ip}:19999/api/v1/info", timeout=3)
        if r.status_code == 200:
            return True, "Responding"
    except Exception:
        pass
    return False, "Unreachable"

@app.route("/")
def dashboard():
    peers, my_ip, my_hostname = get_tailscale_peers()

    for peer in peers:
        up, info = check_netdata(peer["ip"])
        peer["netdata_up"] = up
        peer["netdata_info"] = info

    online = sum(1 for p in peers if p["netdata_up"])
    offline = len(peers) - online
    total = len(peers)

    return render_template_string(TEMPLATE,
        peers=peers,
        my_ip=my_ip,
        my_hostname=my_hostname,
        online=online,
        offline=offline,
        total=total
    )
