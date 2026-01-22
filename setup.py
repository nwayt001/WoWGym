"""
WoWGym package setup
"""

from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="wowgym",
    version="0.1.0",
    author="Nicholas",
    author_email="your.email@example.com",
    description="OpenAI Gym environment for World of Warcraft",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/yourusername/wowgym",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Science/Research",
        "License :: OSI Approved :: MIT License",
        "Operating System :: POSIX :: Linux",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
        "Topic :: Games/Entertainment :: Role-Playing",
    ],
    python_requires=">=3.9",
    install_requires=[
        "gymnasium>=0.29.0",
        "numpy>=1.21.0",
        "opencv-python>=4.5.0",
        "mss>=6.0.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.0.0",
            "pytest-cov>=4.0.0",
            "black>=23.0.0",
            "isort>=5.12.0",
            "mypy>=1.0.0",
        ],
        "training": [
            "stable-baselines3>=2.0.0",
            "wandb>=0.15.0",
            "tensorboard>=2.12.0",
        ],
        "evdev": [
            "evdev>=1.6.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "wowgym-test=scripts.test_components:main",
        ],
    },
)
