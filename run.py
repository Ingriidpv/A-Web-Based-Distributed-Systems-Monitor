"""Development server entry point.

Usage: uv run python run.py
"""

from unicorn.flask_app import create_app

if __name__ == '__main__':
    app = create_app()
    app.run(host='0.0.0.0', port=5000, debug=True)
