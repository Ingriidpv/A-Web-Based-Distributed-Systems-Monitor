"""Entry point for the unicorn application."""

from .flask_app import create_app


def main():
    """Run the Flask development server."""
    app = create_app()
    app.run(host='0.0.0.0', port=5000, debug=True)


if __name__ == "__main__":
    main()
