# COP4521 — Web-Based Distributed Systems Monitor

A web-based distributed systems monitoring dashboard built with Flask. The application monitors system metrics from multiple machines connected over a private Tailscale network, displaying real-time status information through an HTTPS-secured web interface.

## Project Structure

```
project3/
├── unicorn/
│   ├── __init__.py
│   ├── flask_app.py        # Flask application with dashboard route
│   └── unicorn.py          # WSGI server entry point
├── tests/                   # Unit tests
├── pyproject.toml           # Project metadata and dependencies
├── uv.lock                  # Dependency lockfile
├── LICENSE
└── README.md
```

## Prerequisites

- Ubuntu 24.04 (DigitalOcean droplet)
- Tailscale (joined to the class tailnet)
- Netdata (installed and configured)
- pyenv
- uv

## Installation

### 1. Install pyenv

Install build dependencies:

```bash
sudo apt update
sudo apt install -y make build-essential libssl-dev zlib1g-dev \
  libbz2-dev libreadline-dev libsqlite3-dev wget curl llvm \
  libncursesw5-dev xz-utils tk-dev libxml2-dev libxmlsec1-dev \
  libffi-dev liblzma-dev
```

Install pyenv:

```bash
curl https://pyenv.run | bash
```

Add to `~/.bashrc`:

```bash
export PYENV_ROOT="$HOME/.pyenv"
export PATH="$PYENV_ROOT/bin:$PATH"
eval "$(pyenv init -)"
```

Reload shell and install Python:

```bash
source ~/.bashrc
pyenv install 3.13
```

### 2. Install uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc
```

### 3. Clone and set up the project

```bash
git clone https://gitlab.com/Ingriidpv/project3-cop4521.git
cd project3
pyenv local 3.13
uv sync --all-extras
```

## Configuration

### Environment Variables

| Variable | Description |
|----------|-------------|
| `SECRET_KEY` | Flask secret key for session management |

### Tailscale

The application reads peers directly from `tailscale status --json`. Ensure your server is connected to the class tailnet.

### Netdata

Netdata must be configured to accept connections from Tailscale peers. In `/etc/netdata/netdata.conf`:

```ini
[web]
    bind to = *
    allow connections from = localhost 100.*
```

## Running the Application

### Development

```bash
uv run python -c "from unicorn.flask_app import app; app.run(host='0.0.0.0', port=5000, debug=True)"
```

### Production

The application is served via Gunicorn behind Nginx, managed by systemd:

```bash
sudo systemctl start project3
sudo systemctl status project3
```

Gunicorn binds to a Unix socket at `~/project3/project3.sock`, and Nginx proxies HTTPS requests to it.

## Running Tests

```bash
uv run pytest
```

With coverage:

```bash
uv run pytest --cov=unicorn
```

## Linting

```bash
uv run pylint unicorn/
```

## Deployment

The application runs on a DigitalOcean server with the following stack:

- **WSGI Server:** Gunicorn (via systemd service)
- **Reverse Proxy:** Nginx with HTTPS (Let's Encrypt via Certbot)
- **Network:** Tailscale mesh VPN for inter-machine communication
- **Monitoring Agent:** Netdata on port 19999 (Tailscale-only access)

### Accessing the Dashboard

Visit `https://ip22e.me` to view the distributed systems monitor dashboard.

## Security

- HTTPS enforced via Certbot/Let's Encrypt
- HTTP requests redirect to HTTPS
- Security headers configured in Nginx (Mozilla Observatory score: 80+)
- Server hardened with Lynis (score: 85+)
- Netdata accessible only from Tailscale IPs and localhost
- SSH on port 2048 with root login disabled
