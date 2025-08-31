#!/usr/bin/env python3
"""Setup script for Ghostwriter CLI"""

from setuptools import setup, find_packages
import os

# Read the README file
this_directory = os.path.abspath(os.path.dirname(__file__))
with open(os.path.join(this_directory, 'README.md'), encoding='utf-8') as f:
    long_description = f.read()

setup(
    name="ghostwriter-cli",
    version="1.0.0",
    author="CLH-PhD",
    author_email="contact@ghostwriter.dev",
    description="Production-ready automated test generation tool for Python",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/CLH-PhD/ghostwriter-cli",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Software Development :: Testing",
        "Topic :: Software Development :: Quality Assurance",
    ],
    python_requires=">=3.8",
    install_requires=[
        "coverage>=5.0",
        "psutil>=5.8.0",
        "PyYAML>=5.4",
    ],
    extras_require={
        "dev": [
            "pytest>=6.0",
            "black>=21.0",
            "flake8>=3.9",
            "mypy>=0.800",
        ],
    },
    entry_points={
        "console_scripts": [
            "ghostwriter=ghostwriter.main:main",
        ],
    },
    include_package_data=True,
    zip_safe=False,
)
