# Unicorn

This repository contains a simple structure for a python WSGI server. A simple "Hello, World!" app will be hosted using the WSGI Server.

The WSGI server is not complete. Once you complete the WSGI server, you can simply do:

`python3 -m pip install .`

This builds and installs a package called "unicorn" and you can simply run `unicorn` command from the terminal.

However, specific to COP4521 Project Part2, you are installing python3 in `/opt/python3`. Now to run unicorn, you can follow following steps:

1. Ensure if pip is already installed
    `/opt/python3/bin/python3 -m pip --version`
2. If not, install it with
    `/opt/python3/bin/python3 -m ensurepip`
3. Make sure you are in base Project Folder. Build your project as a package with
    `/opt/python3/bin/python3 -m pip install .`
4. Run your project as a terminal command
    `/opt/python3/bin/unicorn`

Please fork the repository and start building your first ever WSGI.