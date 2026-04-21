"""Dashboard blueprint: serves the main monitoring dashboard."""

from flask import Blueprint, render_template
from flask_login import login_required, current_user

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/')
@login_required
def index():
    """Render the main dashboard page.

    The template conditionally shows admin-only sections based on
    current_user.is_admin. All data is loaded dynamically via
    JavaScript polling the /api/ endpoints.
    """
    return render_template('dashboard.html', user=current_user)
