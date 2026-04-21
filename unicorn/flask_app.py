"""Flask application factory.

Uses the factory pattern so we can create different app configurations
for production vs testing. Extensions (SQLAlchemy, Login, Scheduler)
are initialized with the app instance inside create_app().
"""

import os
import logging

from flask import Flask
from flask_login import LoginManager
from flask_apscheduler import APScheduler

from .models import db, User
from .auth import auth_bp
from .api import api_bp
from .dashboard import dashboard_bp
from .collector import collect_all_machines

login_manager = LoginManager()
scheduler = APScheduler()


def create_app(config=None):
    """Create and configure the Flask application.

    Args:
        config: Optional dict of config overrides (used in testing).

    Returns:
        Configured Flask app instance.
    """
    app = Flask(__name__,
                template_folder='templates',
                static_folder='static')

    # --- Configuration ---
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-me')
    app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
        'DATABASE_URL', 'sqlite:///monitor.db'
    )
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    # APScheduler config
    app.config['SCHEDULER_API_ENABLED'] = False  # Don't expose scheduler REST API

    # Apply any test/override config
    if config:
        app.config.update(config)

    # --- Initialize extensions ---
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'  # Redirect here when @login_required fails
    login_manager.login_message_category = 'error'

    # --- Register blueprints ---
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(dashboard_bp)

    # --- User loader for Flask-Login ---
    @login_manager.user_loader
    def load_user(user_id):
        """Flask-Login calls this on every request to hydrate current_user.

        It receives the user ID that was stored in the session cookie
        during login_user(), and must return the User object or None.
        """
        return db.session.get(User, int(user_id))

    # --- Create tables and seed data ---
    with app.app_context():
        init_db(app)

    # --- Start the background scheduler ---
    # Only start if not in testing mode and not already running
    if not app.config.get('TESTING') and not scheduler.running:
        # Add the collection job: runs every 10 minutes
        scheduler.init_app(app)
        scheduler.add_job(
            id='collect_metrics',
            func=collect_all_machines,
            args=[app],
            trigger='interval',
            minutes=10,
            max_instances=1,  # Don't stack if a run takes too long
        )
        scheduler.start()
        app.logger.info("Background scheduler started — collecting every 10 minutes")

    return app


def init_db(app):
    """Create database tables and seed an admin user if none exists.

    This runs once at startup. If the admin user already exists, it's a no-op.
    The default admin credentials should be changed in production.
    """
    db.create_all()

    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = User(username='admin', role='admin')
        admin.set_password(os.environ.get('ADMIN_PASSWORD', 'admin123'))
        db.session.add(admin)
        db.session.commit()
        app.logger.info("Created default admin user")


# Convenience: create a default app instance for Gunicorn
# Gunicorn loads this as: gunicorn unicorn.flask_app:app
app = create_app()
