"""Database models for the distributed systems monitor."""

from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """User model with role-based access control.

    Roles:
        'user'  — can see real-time cluster status and gauges
        'admin' — can additionally see historical charts, detailed breakdowns,
                   cluster comparisons, and trigger manual collection
    """
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(10), nullable=False, default='user')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def set_password(self, password):
        """Hash and store the password. Never store plaintext."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Verify a plaintext password against the stored hash."""
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self):
        """Convenience property for role checks."""
        return self.role == 'admin'

    def to_dict(self):
        """Serialize user info (never expose password hash)."""
        return {
            'id': self.id,
            'username': self.username,
            'role': self.role,
        }


class MetricSnapshot(db.Model):
    """A single metric collection from a single machine at a single point in time.

    Every metric field is nullable because:
    - If the machine is completely unreachable, all fields are NULL
    - If some charts succeed but others fail, we store what we got
    This ensures we never lose partial data.
    """
    __tablename__ = 'metric_snapshots'

    id = db.Column(db.Integer, primary_key=True)
    ip_address = db.Column(db.String(45), nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False,
                          default=lambda: datetime.now(timezone.utc))

    # CPU metrics (percentages from system.cpu chart)
    cpu_user = db.Column(db.Float, nullable=True)
    cpu_system = db.Column(db.Float, nullable=True)
    cpu_idle = db.Column(db.Float, nullable=True)

    # Memory metrics (MiB from system.ram chart)
    mem_used = db.Column(db.Float, nullable=True)
    mem_free = db.Column(db.Float, nullable=True)
    mem_cached = db.Column(db.Float, nullable=True)
    mem_buffers = db.Column(db.Float, nullable=True)

    # Disk I/O (KB/s from system.io chart)
    disk_read = db.Column(db.Float, nullable=True)
    disk_write = db.Column(db.Float, nullable=True)

    # Network (kilobits/s from system.net chart)
    net_received = db.Column(db.Float, nullable=True)
    net_sent = db.Column(db.Float, nullable=True)

    # Error tracking
    error_message = db.Column(db.Text, nullable=True)

    # Composite index: most queries filter by IP + time range
    __table_args__ = (
        db.Index('idx_ip_timestamp', 'ip_address', 'timestamp'),
    )

    def to_dict(self):
        """Serialize for JSON API responses."""
        return {
            'id': self.id,
            'ip_address': self.ip_address,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'cpu_user': self.cpu_user,
            'cpu_system': self.cpu_system,
            'cpu_idle': self.cpu_idle,
            'mem_used': self.mem_used,
            'mem_free': self.mem_free,
            'mem_cached': self.mem_cached,
            'mem_buffers': self.mem_buffers,
            'disk_read': self.disk_read,
            'disk_write': self.disk_write,
            'net_received': self.net_received,
            'net_sent': self.net_sent,
            'error_message': self.error_message,
        }
