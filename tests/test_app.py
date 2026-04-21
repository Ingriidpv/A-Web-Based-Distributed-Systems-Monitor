"""Unit tests for the COP4521 Distributed Systems Monitor."""

import pytest

from unicorn.flask_app import create_app
from unicorn.models import db, User, MetricSnapshot


# =========================================================================
# TEST FIXTURES
# =========================================================================

@pytest.fixture
def app():
    """Create a test application with an in-memory database.

    TESTING=True prevents the background scheduler from starting.
    SQLite :memory: gives us a fresh database for every test.
    """
    test_config = {
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SECRET_KEY': 'test-secret-key',
        'WTF_CSRF_ENABLED': False,
        'LOGIN_DISABLED': False,
    }
    application = create_app(config=test_config)

    with application.app_context():
        db.create_all()

        # Seed an admin user
        admin = User(username='testadmin', role='admin')
        admin.set_password('adminpass')
        db.session.add(admin)

        # Seed a regular user
        user = User(username='testuser', role='user')
        user.set_password('userpass')
        db.session.add(user)

        db.session.commit()

    yield application


@pytest.fixture
def client(app):
    """Flask test client — simulates HTTP requests."""
    return app.test_client()


def login(client, username, password):
    """Helper: POST to /login and return the response."""
    return client.post('/login', data={
        'username': username,
        'password': password,
    }, follow_redirects=True)


def logout(client):
    """Helper: GET /logout."""
    return client.get('/logout', follow_redirects=True)


# =========================================================================
# AUTHENTICATION TESTS
# =========================================================================

class TestAuth:
    """Test login, signup, and logout flows."""

    def test_login_page_loads(self, client):
        """GET /login should return 200 and show the login form."""
        resp = client.get('/login')
        assert resp.status_code == 200
        assert b'Log In' in resp.data

    def test_login_success(self, client):
        """Valid credentials should redirect to the dashboard."""
        resp = login(client, 'testuser', 'userpass')
        assert resp.status_code == 200
        # After successful login + redirect, we should see the dashboard
        assert b'Cluster Status' in resp.data or b'dashboard' in resp.data.lower()

    def test_login_failure_wrong_password(self, client):
        """Wrong password should show an error and stay on login page."""
        resp = login(client, 'testuser', 'wrongpassword')
        assert b'Invalid username or password' in resp.data

    def test_login_failure_nonexistent_user(self, client):
        """Non-existent username should show an error."""
        resp = login(client, 'nobody', 'nopass')
        assert b'Invalid username or password' in resp.data

    def test_signup_success(self, client):
        """Valid signup should create a user and redirect to login."""
        resp = client.post('/signup', data={
            'username': 'newuser',
            'password': 'newpass123',
            'confirm_password': 'newpass123',
        }, follow_redirects=True)
        assert b'Account created' in resp.data

    def test_signup_duplicate_username(self, client, app):
        """Signing up with an existing username should fail."""
        resp = client.post('/signup', data={
            'username': 'testuser',
            'password': 'somepass',
            'confirm_password': 'somepass',
        }, follow_redirects=True)
        assert b'Username already taken' in resp.data

    def test_signup_password_mismatch(self, client):
        """Mismatched passwords should show an error."""
        resp = client.post('/signup', data={
            'username': 'mismatch',
            'password': 'pass123',
            'confirm_password': 'pass456',
        }, follow_redirects=True)
        assert b'Passwords do not match' in resp.data

    def test_signup_short_password(self, client):
        """Passwords shorter than 6 chars should be rejected."""
        resp = client.post('/signup', data={
            'username': 'shortpw',
            'password': 'abc',
            'confirm_password': 'abc',
        }, follow_redirects=True)
        assert b'at least 6 characters' in resp.data

    def test_signup_creates_user_role(self, client, app):
        """New users via signup should always get role='user', never admin."""
        client.post('/signup', data={
            'username': 'rolecheck',
            'password': 'rolecheck123',
            'confirm_password': 'rolecheck123',
        })
        with app.app_context():
            user = User.query.filter_by(username='rolecheck').first()
            assert user is not None
            assert user.role == 'user'
            assert not user.is_admin

    def test_logout(self, client):
        """Logout should redirect to the login page."""
        login(client, 'testuser', 'userpass')
        resp = logout(client)
        assert b'Log In' in resp.data or b'logged out' in resp.data.lower()

    def test_dashboard_requires_login(self, client):
        """Accessing / without being logged in should redirect to login."""
        resp = client.get('/')
        assert resp.status_code == 302
        assert '/login' in resp.headers.get('Location', '')


# =========================================================================
# RBAC TESTS
# =========================================================================

class TestRBAC:
    """Test that admin-only endpoints return 403 for regular users."""

    def test_admin_can_access_history(self, client):
        """Admin users should be able to access /api/history/<ip>."""
        login(client, 'testadmin', 'adminpass')
        resp = client.get('/api/history/100.0.0.1')
        assert resp.status_code == 200
        data = resp.get_json()
        assert 'data' in data

    def test_user_cannot_access_history(self, client):
        """Regular users should get 403 on /api/history/<ip>."""
        login(client, 'testuser', 'userpass')
        resp = client.get('/api/history/100.0.0.1')
        assert resp.status_code == 403

    def test_admin_can_access_comparison(self, client):
        """Admin should be able to access /api/cluster/comparison."""
        login(client, 'testadmin', 'adminpass')
        resp = client.get('/api/cluster/comparison')
        assert resp.status_code == 200

    def test_user_cannot_access_comparison(self, client):
        """Regular users should get 403 on /api/cluster/comparison."""
        login(client, 'testuser', 'userpass')
        resp = client.get('/api/cluster/comparison')
        assert resp.status_code == 403

    def test_user_cannot_trigger_collection(self, client):
        """Regular users should get 403 on POST /api/collect."""
        login(client, 'testuser', 'userpass')
        resp = client.post('/api/collect')
        assert resp.status_code == 403

    def test_unauthenticated_cannot_access_api(self, client):
        """Unauthenticated requests to API should redirect to login."""
        resp = client.get('/api/realtime')
        assert resp.status_code == 302
        assert '/login' in resp.headers.get('Location', '')


# =========================================================================
# MODEL TESTS
# =========================================================================

class TestModels:
    """Test database model behavior."""

    def test_password_hashing(self, app):
        """Passwords should be hashed, not stored as plaintext."""
        with app.app_context():
            user = User(username='hashtest', role='user')
            user.set_password('mypassword')
            # The hash should NOT equal the plaintext
            assert user.password_hash != 'mypassword'
            # But check_password should still verify correctly
            assert user.check_password('mypassword')
            assert not user.check_password('wrongpassword')

    def test_user_serialization(self, app):
        """to_dict() should return user info without the password hash."""
        with app.app_context():
            user = User.query.filter_by(username='testadmin').first()
            d = user.to_dict()
            assert d['username'] == 'testadmin'
            assert d['role'] == 'admin'
            assert 'password_hash' not in d

    def test_metric_snapshot_nullable(self, app):
        """MetricSnapshot should accept NULL values for all metric fields."""
        with app.app_context():
            snap = MetricSnapshot(
                ip_address='100.0.0.1',
                error_message='Machine unreachable',
            )
            db.session.add(snap)
            db.session.commit()

            saved = MetricSnapshot.query.filter_by(ip_address='100.0.0.1').first()
            assert saved is not None
            assert saved.cpu_user is None
            assert saved.mem_used is None
            assert saved.error_message == 'Machine unreachable'

    def test_metric_snapshot_partial_data(self, app):
        """MetricSnapshot should store partial data correctly."""
        with app.app_context():
            snap = MetricSnapshot(
                ip_address='100.0.0.2',
                cpu_user=5.5,
                cpu_system=2.1,
                cpu_idle=92.4,
                # Memory fields left as None (simulating partial failure)
                error_message='Memory: connection timeout',
            )
            db.session.add(snap)
            db.session.commit()

            saved = MetricSnapshot.query.filter_by(ip_address='100.0.0.2').first()
            assert saved.cpu_user == 5.5
            assert saved.mem_used is None
            assert saved.error_message == 'Memory: connection timeout'

    def test_metric_snapshot_serialization(self, app):
        """to_dict() should include all fields."""
        with app.app_context():
            snap = MetricSnapshot(
                ip_address='100.0.0.3',
                cpu_user=10.0,
                disk_read=150.5,
            )
            db.session.add(snap)
            db.session.commit()

            d = snap.to_dict()
            assert d['ip_address'] == '100.0.0.3'
            assert d['cpu_user'] == 10.0
            assert d['disk_read'] == 150.5
            assert d['mem_used'] is None
            assert 'timestamp' in d

    def test_is_admin_property(self, app):
        """is_admin should return True for admin role, False otherwise."""
        with app.app_context():
            admin = User.query.filter_by(username='testadmin').first()
            user = User.query.filter_by(username='testuser').first()
            assert admin.is_admin is True
            assert user.is_admin is False
