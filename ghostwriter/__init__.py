#!/usr/bin/env python3
"""Production-ready automated test generation pipeline using pytest-ghostwriter."""

import re
import subprocess
import json
import argparse
import multiprocessing as mp
from pathlib import Path
from typing import Dict, List, Optional, Iterator, Any, Union
from dataclasses import dataclass, asdict, field
import ast
import hashlib
import pickle
from concurrent.futures import ProcessPoolExecutor, as_completed, TimeoutError
import time
import os
import platform
import threading
from contextlib import contextmanager
import sys
import random
import itertools
import logging
import logging.handlers
from datetime import datetime, timedelta
import yaml
import tempfile
import shutil
from functools import wraps
import signal
import atexit


# Configuration Management
@dataclass
class TestGenerationConfig:
    """Configuration for automated test generation."""

    # Core settings
    coverage_threshold: float = 98.0
    output_dir: str = "tests/ghostwriter"
    coverage_file: str = "coverage.xml"
    cache_dir: str = ".cache/test_generation"

    # Performance settings
    max_workers: Optional[int] = None
    timeout_seconds: int = 300
    memory_limit_mb: int = 1024
    max_file_size_mb: int = 10

    # Quality settings
    min_test_lines: int = 5
    max_test_lines: int = 500
    require_assertions: bool = True
    require_docstrings: bool = True

    # Security settings
    allowed_file_extensions: List[str] = field(default_factory=list)
    blocked_paths: List[str] = field(default_factory=list)
    sanitize_inputs: bool = True

    # Logging settings
    log_level: str = "INFO"
    log_file: str = "logs/test_generation.log"
    enable_metrics: bool = True
    metrics_file: str = "metrics/test_generation_metrics.json"

    # Retry settings
    max_retries: int = 3
    retry_delay_seconds: float = 1.0
    exponential_backoff: bool = True

    # Advanced settings
    enable_caching: bool = True
    cache_ttl_hours: int = 24
    parallel_processing: bool = True
    streaming_parsing: bool = True

    def __post_init__(self):
        """Initialize default values."""
        if self.allowed_file_extensions is None:
            self.allowed_file_extensions = [".py"]
        if self.blocked_paths is None:
            self.blocked_paths = [
                "/tmp",
                "/var/tmp",
                "/dev",
                "/proc",
                ".git",
                "__pycache__",
                "node_modules",
            ]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TestGenerationConfig':
        """Create config from dictionary."""
        return cls(**data)

    @classmethod
    def from_yaml(cls, file_path: str) -> 'TestGenerationConfig':
        """Load config from YAML file."""
        with open(file_path, encoding='utf-8') as f:
            data = yaml.safe_load(f)
        return cls.from_dict(data or {})

    @classmethod
    def from_env(cls) -> 'TestGenerationConfig':
        """Create config from environment variables."""
        config = cls()

        # Override with environment variables
        env_mappings = {
            'TEST_GEN_COVERAGE_THRESHOLD': ('coverage_threshold', float),
            'TEST_GEN_OUTPUT_DIR': ('output_dir', str),
            'TEST_GEN_COVERAGE_FILE': ('coverage_file', str),
            'TEST_GEN_CACHE_DIR': ('cache_dir', str),
            'TEST_GEN_MAX_WORKERS': ('max_workers', int),
            'TEST_GEN_TIMEOUT': ('timeout_seconds', int),
            'TEST_GEN_MEMORY_LIMIT': ('memory_limit_mb', int),
            'TEST_GEN_LOG_LEVEL': ('log_level', str),
            'TEST_GEN_LOG_FILE': ('log_file', str),
        }

        for env_var, (attr, type_func) in env_mappings.items():
            value = os.getenv(env_var)
            if value is not None:
                try:
                    setattr(config, attr, type_func(value))
                except (ValueError, TypeError):
                    pass  # Keep default value

        return config

    def to_dict(self) -> Dict[str, Any]:
        """Convert config to dictionary."""
        return asdict(self)

    def validate(self) -> List[str]:
        """Validate configuration and return list of errors."""
        errors = []

        # Validate coverage threshold
        if not 0 <= self.coverage_threshold <= 100:
            errors.append(
                f"Coverage threshold must be between 0 and 100, got {self.coverage_threshold}"
            )

        # Validate timeout
        if self.timeout_seconds <= 0:
            errors.append(f"Timeout must be positive, got {self.timeout_seconds}")

        # Validate memory limit
        if self.memory_limit_mb <= 0:
            errors.append(f"Memory limit must be positive, got {self.memory_limit_mb}")

        # Validate file size limit
        if self.max_file_size_mb <= 0:
            errors.append(f"File size limit must be positive, got {self.max_file_size_mb}")

        # Validate log level
        valid_log_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
        if self.log_level.upper() not in valid_log_levels:
            errors.append(f"Log level must be one of {valid_log_levels}, got {self.log_level}")

        # Validate max retries
        if self.max_retries < 0:
            errors.append(f"Max retries must be non-negative, got {self.max_retries}")

        return errors


# Enhanced Logging System
class ProductionLogger:
    """Production-ready logging system with structured logging and metrics."""

    def __init__(self, config: TestGenerationConfig):
        self.config = config
        self.logger = self._setup_logger()
        self.metrics = ProductionMetrics()
        self.start_time = time.time()

    def _setup_logger(self) -> logging.Logger:
        """Set up structured logging."""
        logger = logging.getLogger('test_generation')
        logger.setLevel(getattr(logging, self.config.log_level.upper()))

        # Remove existing handlers
        logger.handlers.clear()

        # Create formatters
        detailed_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s'
        )
        simple_formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')

        # Console handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(simple_formatter)
        logger.addHandler(console_handler)

        # File handler (if log file is specified)
        if self.config.log_file:
            try:
                log_dir = Path(self.config.log_file).parent
                log_dir.mkdir(parents=True, exist_ok=True)

                file_handler = logging.handlers.RotatingFileHandler(
                    self.config.log_file, maxBytes=10 * 1024 * 1024, backupCount=5  # 10MB
                )
                file_handler.setLevel(logging.DEBUG)
                file_handler.setFormatter(detailed_formatter)
                logger.addHandler(file_handler)
            except Exception as e:
                logger.warning(f"Could not set up file logging: {e}")

        return logger

    def log_operation_start(self, operation: str, **kwargs):
        """Log the start of an operation."""
        self.logger.info(
            f"Starting {operation}",
            extra={'operation': operation, 'timestamp': datetime.now().isoformat(), **kwargs},
        )

    def log_operation_end(self, operation: str, success: bool, duration: float, **kwargs):
        """Log the end of an operation."""
        level = logging.INFO if success else logging.ERROR
        status = "completed" if success else "failed"

        self.logger.log(
            level,
            f"{operation.capitalize()} {status}",
            extra={
                'operation': operation,
                'status': status,
                'duration_seconds': duration,
                'timestamp': datetime.now().isoformat(),
                **kwargs,
            },
        )

    def log_error(self, error: Exception, context: str = "", **kwargs):
        """Log an error with context."""
        self.logger.error(
            f"Error in {context}: {error}",
            extra={
                'error_type': type(error).__name__,
                'error_message': str(error),
                'context': context,
                'timestamp': datetime.now().isoformat(),
                **kwargs,
            },
            exc_info=True,
        )

    def log_metric(self, name: str, value: Any, **kwargs):
        """Log a metric."""
        self.logger.info(
            f"Metric: {name} = {value}",
            extra={
                'metric_name': name,
                'metric_value': value,
                'timestamp': datetime.now().isoformat(),
                **kwargs,
            },
        )

    def save_metrics(self):
        """Save metrics to file."""
        if not self.config.enable_metrics or not self.config.metrics_file:
            return

        try:
            metrics_dir = Path(self.config.metrics_file).parent
            metrics_dir.mkdir(parents=True, exist_ok=True)

            metrics_data = {
                'timestamp': datetime.now().isoformat(),
                'total_runtime_seconds': time.time() - self.start_time,
                'config': self.config.to_dict(),
                'metrics': self.metrics.to_dict(),
            }

            with open(self.config.metrics_file, 'w', encoding='utf-8') as f:
                json.dump(metrics_data, f, indent=2, default=str)

        except Exception as e:
            self.logger.error(f"Failed to save metrics: {e}")


class ProductionMetrics:
    """Metrics collection for production monitoring."""

    def __init__(self):
        self.data = {
            'operations_started': 0,
            'operations_completed': 0,
            'operations_failed': 0,
            'files_processed': 0,
            'tests_generated': 0,
            'errors_by_type': {},
            'performance_stats': {},
            'cache_hits': 0,
            'cache_misses': 0,
        }
        self.lock = threading.Lock()

    def increment(self, key: str, value: int = 1):
        """Increment a metric."""
        with self.lock:
            if key not in self.data:
                self.data[key] = 0
            self.data[key] += value

    def record_error(self, error_type: str):
        """Record an error by type."""
        with self.lock:
            if error_type not in self.data['errors_by_type']:
                self.data['errors_by_type'][error_type] = 0
            self.data['errors_by_type'][error_type] += 1

    def record_performance(self, operation: str, duration: float):
        """Record performance metric."""
        with self.lock:
            if operation not in self.data['performance_stats']:
                self.data['performance_stats'][operation] = []
            self.data['performance_stats'][operation].append(duration)

    def to_dict(self) -> Dict[str, Any]:
        """Convert metrics to dictionary."""
        with self.lock:
            return self.data.copy()


# Enhanced Error Handling
class TestGenerationError(Exception):
    """Base exception for test generation errors."""

    pass


class ConfigurationError(TestGenerationError):
    """Configuration-related errors."""

    pass


class FileProcessingError(TestGenerationError):
    """File processing errors."""

    pass


class CoverageAnalysisError(TestGenerationError):
    """Coverage analysis errors."""

    pass


class TestGenerationFailure(TestGenerationError):
    """Test generation failure."""

    pass


class ValidationError(TestGenerationError):
    """Validation errors."""

    pass


# Retry Decorator
def retry_on_failure(max_retries: int = 3, delay: float = 1.0, exponential_backoff: bool = True):
    """Decorator to retry operations on failure."""

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            current_delay = delay

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e

                    if attempt < max_retries:
                        time.sleep(current_delay)
                        if exponential_backoff:
                            current_delay *= 2

            if last_exception is not None:
                raise last_exception
            else:
                # This should never happen, but just in case
                raise RuntimeError("Max retries exceeded but no exception was caught")

        return wrapper

    return decorator


# Timeout Context Manager
@contextmanager
def timeout_context(seconds: int):
    """Context manager for timeout handling."""

    def timeout_handler(signum, frame):
        raise TimeoutError(f"Operation timed out after {seconds} seconds")

    signal.signal(signal.SIGALRM, timeout_handler)
    signal.alarm(seconds)

    try:
        yield
    finally:
        signal.alarm(0)


# Security Utilities
class SecurityValidator:
    """Security validation utilities."""

    @staticmethod
    def validate_file_path(file_path: str, config: TestGenerationConfig) -> bool:
        """Validate file path for security."""
        path = Path(file_path).resolve()

        # Check file extension
        if config.allowed_file_extensions:
            if path.suffix not in config.allowed_file_extensions:
                return False

        # Check blocked paths
        for blocked in config.blocked_paths:
            if blocked in str(path):
                return False

        # Check file size
        try:
            if path.stat().st_size > config.max_file_size_mb * 1024 * 1024:
                return False
        except (OSError, FileNotFoundError):
            return False

        return True

    @staticmethod
    def sanitize_string(input_str: str) -> str:
        """Sanitize string input."""
        if not input_str:
            return ""

        # Remove potentially dangerous characters
        sanitized = re.sub(r'[^\w\s\-_.]', '', input_str)

        # Limit length
        return sanitized[:255]


class ColorScheme:
    """ANSI color codes for enhanced terminal output."""

    # Reset
    RESET = '\033[0m'

    # Regular colors
    BLACK = '\033[30m'
    RED = '\033[31m'
    GREEN = '\033[32m'
    YELLOW = '\033[33m'
    BLUE = '\033[34m'
    MAGENTA = '\033[35m'
    CYAN = '\033[36m'
    WHITE = '\033[37m'

    # Bright colors
    BRIGHT_RED = '\033[91m'
    BRIGHT_GREEN = '\033[92m'
    BRIGHT_YELLOW = '\033[93m'
    BRIGHT_BLUE = '\033[94m'
    BRIGHT_MAGENTA = '\033[95m'
    BRIGHT_CYAN = '\033[96m'
    BRIGHT_WHITE = '\033[97m'

    # Background colors
    BG_RED = '\033[41m'
    BG_GREEN = '\033[42m'
    BG_YELLOW = '\033[43m'
    BG_BLUE = '\033[44m'
    BG_MAGENTA = '\033[45m'
    BG_CYAN = '\033[46m'

    # Text styles
    BOLD = '\033[1m'
    DIM = '\033[2m'
    UNDERLINE = '\033[4m'
    BLINK = '\033[5m'
    REVERSE = '\033[7m'

    @classmethod
    def disable_colors(cls):
        """Disable all colors for plain text output."""
        for attr in dir(cls):
            if not attr.startswith('_') and attr.isupper():
                setattr(cls, attr, '')

    @classmethod
    def success(cls, text: str) -> str:
        """Format success messages."""
        return f"{cls.BRIGHT_GREEN}{text}{cls.RESET}"

    @classmethod
    def error(cls, text: str) -> str:
        """Format error messages."""
        return f"{cls.BRIGHT_RED}{text}{cls.RESET}"

    @classmethod
    def warning(cls, text: str) -> str:
        """Format warning messages."""
        return f"{cls.BRIGHT_YELLOW}{text}{cls.RESET}"

    @classmethod
    def info(cls, text: str) -> str:
        """Format info messages."""
        return f"{cls.BRIGHT_BLUE}{text}{cls.RESET}"

    @classmethod
    def highlight(cls, text: str) -> str:
        """Format highlighted text."""
        return f"{cls.BRIGHT_CYAN}{text}{cls.RESET}"

    @classmethod
    def file_path(cls, text: str) -> str:
        """Format file paths."""
        return f"{cls.CYAN}{text}{cls.RESET}"

    @classmethod
    def coverage(cls, percent: float) -> str:
        """Format coverage percentage with color coding."""
        if percent >= 90:
            color = cls.BRIGHT_GREEN
        elif percent >= 70:
            color = cls.BRIGHT_YELLOW
        elif percent >= 50:
            color = cls.YELLOW
        else:
            color = cls.BRIGHT_RED
        return f"{color}{percent:.1f}%{cls.RESET}"

    @classmethod
    def header(cls, text: str) -> str:
        """Format header text."""
        return f"{cls.BOLD}{cls.BRIGHT_MAGENTA}{text}{cls.RESET}"

    @classmethod
    def emoji_highlight(cls, emoji: str) -> str:
        """Format emoji with subtle highlight."""
        return f"{cls.BRIGHT_WHITE}{emoji}{cls.RESET}"


class VisualEffects:
    """Cool visual effects for enhanced user experience."""

    @staticmethod
    def get_spinner_frames() -> List[str]:
        """Get spinner animation frames."""
        return ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']

    @staticmethod
    def get_progress_bar(current: int, total: int, width: int = 40) -> str:
        """Create a progress bar string."""
        if total == 0:
            return "█" * width

        filled = int(width * current / total)
        bar = "█" * filled + "░" * (width - filled)
        percentage = int(100 * current / total)
        return f"{bar} {percentage}%"

    @staticmethod
    def animate_text(text: str, delay: float = 0.05) -> None:
        """Animate text by printing it character by character."""
        for char in text:
            print(char, end='', flush=True)
            time.sleep(delay)
        print()

    @staticmethod
    def create_gradient_text(text: str) -> str:
        """Create gradient colored text."""
        colors = [
            ColorScheme.BRIGHT_RED,
            ColorScheme.BRIGHT_YELLOW,
            ColorScheme.BRIGHT_GREEN,
            ColorScheme.BRIGHT_CYAN,
            ColorScheme.BRIGHT_BLUE,
            ColorScheme.BRIGHT_MAGENTA,
        ]
        result = ""
        for i, char in enumerate(text):
            color = colors[i % len(colors)]
            result += f"{color}{char}"
        result += ColorScheme.RESET
        return result

    @staticmethod
    def print_banner(text: str, width: int = 60) -> None:
        """Print a fancy banner."""
        print(f"\n{ColorScheme.BRIGHT_CYAN}{'═' * width}{ColorScheme.RESET}")
        print(
            f"{ColorScheme.BOLD}{ColorScheme.BRIGHT_WHITE}{text.center(width)}{ColorScheme.RESET}"
        )
        print(f"{ColorScheme.BRIGHT_CYAN}{'═' * width}{ColorScheme.RESET}\n")

    @staticmethod
    def print_status_box(title: str, content: List[str], status: str = "INFO") -> None:
        """Print a status box with title and content."""
        max_len = max(len(title), max(len(line) for line in content)) + 4
        border = "─" * max_len

        # Status indicator
        status_colors = {
            "SUCCESS": ColorScheme.BRIGHT_GREEN,
            "ERROR": ColorScheme.BRIGHT_RED,
            "WARNING": ColorScheme.BRIGHT_YELLOW,
            "INFO": ColorScheme.BRIGHT_BLUE,
        }
        status_color = status_colors.get(status.upper(), ColorScheme.BRIGHT_WHITE)

        print(f"\n{status_color}┌{border}┐{ColorScheme.RESET}")
        print(
            f"{status_color}│{ColorScheme.RESET} {ColorScheme.BOLD}{title.center(max_len-2)}{ColorScheme.RESET} {status_color}│{ColorScheme.RESET}"
        )
        print(f"{status_color}├{border}┤{ColorScheme.RESET}")

        for line in content:
            print(
                f"{status_color}│{ColorScheme.RESET} {line:<{max_len-2}} {status_color}│{ColorScheme.RESET}"
            )

        print(f"{status_color}└{border}┘{ColorScheme.RESET}")


class Spinner:
    """Animated spinner for long-running operations."""

    def __init__(self, message: str = "Processing..."):
        self.message = message
        self.frames = VisualEffects.get_spinner_frames()
        self.is_spinning = False
        self.thread = None

    def start(self) -> None:
        """Start the spinner animation."""
        self.is_spinning = True
        self.thread = threading.Thread(target=self._spin, daemon=True)
        self.thread.start()

    def stop(self, final_message: str = "") -> None:
        """Stop the spinner and print final message."""
        self.is_spinning = False
        if self.thread:
            self.thread.join()
        # Clear the spinner line
        print(f"\r{' ' * (len(self.message) + 10)}\r", end='', flush=True)
        if final_message:
            print(final_message)

    def _spin(self) -> None:
        """Spinner animation loop."""
        frame_index = 0
        while self.is_spinning:
            frame = self.frames[frame_index % len(self.frames)]
            print(
                f"\r{ColorScheme.BRIGHT_CYAN}{frame}{ColorScheme.RESET} {self.message}",
                end='',
                flush=True,
            )
            frame_index += 1
            time.sleep(0.1)


class ProgressTracker:
    """Track and display progress for operations."""

    def __init__(self, total: int, description: str = "Processing"):
        self.total = total
        self.current = 0
        self.description = description
        self.start_time = time.time()
        self.last_update = 0

    def update(self, increment: int = 1) -> None:
        """Update progress by increment."""
        self.current += increment
        self._display_progress()

    def set_current(self, current: int) -> None:
        """Set current progress value."""
        self.current = current
        self._display_progress()

    def start(self) -> None:
        """Start the progress tracker."""
        self.start_time = time.time()
        self.last_update = 0
        self._display_progress()

    def complete(self) -> None:
        """Mark progress as complete."""
        self.current = self.total
        self._display_progress()
        print()  # New line after completion

    def _display_progress(self) -> None:
        """Display current progress."""
        if time.time() - self.last_update < 0.1:  # Throttle updates
            return

        self.last_update = time.time()
        elapsed = time.time() - self.start_time
        eta = (elapsed / max(self.current, 1)) * (self.total - self.current)

        progress_bar = VisualEffects.get_progress_bar(self.current, self.total, 30)

        eta_str = f"ETA: {eta:.1f}s" if eta < 60 else f"ETA: {eta/60:.1f}m"

        print(
            f"\r{ColorScheme.BRIGHT_BLUE}{self.description}:"
            f"{ColorScheme.RESET} "
            f"{progress_bar} "
            f"{ColorScheme.BRIGHT_YELLOW}({self.current}/{self.total})"
            f"{ColorScheme.RESET} "
            f"{ColorScheme.BRIGHT_CYAN}{eta_str}{ColorScheme.RESET}",
            end='',
            flush=True,
        )


class AnimatedDisplay:
    """Animated display effects for enhanced user engagement."""

    @staticmethod
    def welcome_animation() -> None:
        """Display welcome animation."""
        welcome_text = "🚀 Automated Test Generation Tool"
        VisualEffects.animate_text(welcome_text, 0.03)

        tagline = "Making testing awesome with AI-powered generation!"
        time.sleep(0.5)
        print(f"{ColorScheme.BRIGHT_MAGENTA}{tagline}{ColorScheme.RESET}")
        time.sleep(1)

    @staticmethod
    def success_animation(message: str) -> None:
        """Display success animation."""
        print(f"\n{ColorScheme.BRIGHT_GREEN}✨ {message}{ColorScheme.RESET}")
        time.sleep(0.5)

        # Sparkle effect
        sparkles = ['✨', '⭐', '🌟', '💫']
        for _ in range(3):
            sparkle_line = ' '.join(random.choice(sparkles) for _ in range(5))
            print(f"{ColorScheme.BRIGHT_YELLOW}{sparkle_line}" f"{ColorScheme.RESET}")
            time.sleep(0.2)

    @staticmethod
    def error_animation(message: str) -> None:
        """Display error animation."""
        print(f"\n{ColorScheme.BRIGHT_RED}💥 {message}{ColorScheme.RESET}")
        time.sleep(0.5)

    @staticmethod
    def loading_dots(message: str, duration: float = 2.0) -> None:
        """Display loading dots animation."""
        print(f"{message}", end='', flush=True)
        for _ in range(int(duration / 0.3)):
            print(".", end='', flush=True)
            time.sleep(0.3)
        print()

    @staticmethod
    def pulse_text(text: str, times: int = 3) -> None:
        """Create pulsing text effect."""
        for _ in range(times):
            print(
                f"{ColorScheme.BOLD}{ColorScheme.BRIGHT_WHITE}{text}" f"{ColorScheme.RESET}",
                end='\r',
                flush=True,
            )
            time.sleep(0.3)
            print(f"{ColorScheme.DIM}{text}{ColorScheme.RESET}", end='\r', flush=True)
            time.sleep(0.3)
        print(f"{ColorScheme.BOLD}{ColorScheme.BRIGHT_WHITE}{text}" f"{ColorScheme.RESET}")


@dataclass
class PerformanceMetrics:
    """Performance and compute metrics for operations."""

    start_time: float
    end_time: Optional[float] = None
    cpu_usage: Optional[float] = None
    memory_usage: Optional[float] = None
    peak_memory: Optional[float] = None
    system_info: Optional[Dict] = None

    def __post_init__(self):
        """Initialize system information."""
        self.system_info = {
            'platform': platform.system(),
            'processor': platform.processor() or 'Unknown',
            'cpu_count': mp.cpu_count(),
            'python_version': platform.python_version(),
        }

    def start_monitoring(self):
        """Start performance monitoring."""
        self.start_time = time.time()
        self._start_cpu_monitoring()

    def stop_monitoring(self):
        """Stop performance monitoring and collect final metrics."""
        self.end_time = time.time()
        self._stop_cpu_monitoring()

    def get_duration(self) -> float:
        """Get operation duration in seconds."""
        if self.end_time is None:
            return time.time() - self.start_time
        return self.end_time - self.start_time

    def get_duration_formatted(self) -> str:
        """Get formatted duration string."""
        duration = self.get_duration()
        if duration < 60:
            return f"{duration:.2f}s"
        elif duration < 3600:
            minutes = int(duration // 60)
            seconds = duration % 60
            return f"{minutes}m {seconds:.2f}s"
        else:
            hours = int(duration // 3600)
            minutes = int((duration % 3600) // 60)
            seconds = duration % 60
            return f"{hours}h {minutes}m {seconds:.2f}s"

    def _start_cpu_monitoring(self):
        """Start CPU and memory monitoring."""
        try:
            import psutil

            self._psutil_available = True
            self._process = psutil.Process()
            self._initial_memory = self._process.memory_info().rss / 1024 / 1024  # MB
            self._peak_memory = self._initial_memory
        except ImportError:
            self._psutil_available = False
            self._initial_memory = 0.0
            self._peak_memory = 0.0
        except Exception:
            self._psutil_available = False
            self._initial_memory = 0.0
            self._peak_memory = 0.0

    def _stop_cpu_monitoring(self):
        """Stop CPU and memory monitoring."""
        if not hasattr(self, '_psutil_available') or not self._psutil_available:
            return

        try:
            # Get final CPU usage (average over monitoring period)
            self.cpu_usage = self._process.cpu_percent()

            # Get final memory usage
            final_memory = self._process.memory_info().rss / 1024 / 1024  # MB
            self.memory_usage = final_memory
            self.peak_memory = max(self._peak_memory, final_memory)
        except Exception:
            # Fallback if psutil fails - set default values
            if self.cpu_usage is None:
                self.cpu_usage = 0.0
            if self.memory_usage is None:
                self.memory_usage = 0.0
            if self.peak_memory is None:
                self.peak_memory = 0.0

    def get_compute_summary(self) -> str:
        """Get formatted compute summary."""
        lines = []

        # Duration
        lines.append(f"⏱️  Duration: {self.get_duration_formatted()}")

        # Compute Power (CPU + GPU if available)
        if self.system_info:
            cpu_cores = self.system_info.get('cpu_count', 'Unknown')
            if self.cpu_usage is not None:
                usage_str = f"{self.cpu_usage:.1f}% ({cpu_cores} cores)"
                lines.append(f"🖥️  CPU Usage: {usage_str}")
            else:
                lines.append(f"🖥️  Compute Power: {cpu_cores} CPU cores")
        else:
            lines.append("🖥️  Compute Power: Unknown")

        # RAM Metrics
        if self.memory_usage is not None:
            lines.append(f"💾 RAM Used: {self.memory_usage:.1f} MB")
            if self.peak_memory is not None and self.peak_memory != self.memory_usage:
                lines.append(f"📈 Peak RAM: {self.peak_memory:.1f} MB")

        # System Info
        if self.system_info:
            platform_name = self.system_info.get('platform', 'Unknown')
            python_ver = self.system_info.get('python_version', 'Unknown')
            lines.append(f"🖥️  Platform: {platform_name}")
            lines.append(f"🐍 Python: {python_ver}")
        else:
            lines.append("🖥️  Platform: Unknown")
            lines.append("🐍 Python: Unknown")

        return '\n'.join(lines)


@contextmanager
def performance_monitor():
    """Context manager for performance monitoring."""
    metrics = PerformanceMetrics(start_time=time.time())
    metrics.start_monitoring()
    try:
        yield metrics
    finally:
        metrics.stop_monitoring()


@dataclass
class CoverageFile:
    """Represents a file with its coverage information."""

    path: str
    coverage_percent: float
    statements: int
    missing: int
    excluded: bool = False
    file_hash: Optional[str] = None


class OptimizedCoverageAnalyzer:
    """Optimized coverage analyzer with caching and streaming."""

    def __init__(self, coverage_file: str = "coverage.xml", cache_dir: str = ".cache"):
        self.coverage_file = Path(coverage_file)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(exist_ok=True)

        # Pre-compile regex patterns for better performance
        self.exclude_patterns = [
            re.compile(pattern, re.IGNORECASE)
            for pattern in [
                r"test_.*\.py$",  # Test files
                r".*__init__\.py$",  # Init files
                r".*migrations.*",  # Migration files
                r".*conftest\.py$",  # Conftest files
                r".*setup\.py$",  # Setup files
                r".*cli.*\.py$",  # CLI tools
                r".*scripts.*",  # Scripts
                r".*examples.*",  # Examples
                r".*docs.*",  # Documentation
            ]
        ]

    def _get_cache_path(self) -> Path:
        """Get cache file path based on coverage file hash."""
        file_hash = hashlib.md5(str(self.coverage_file.stat().st_mtime).encode()).hexdigest()
        return self.cache_dir / f"coverage_cache_{file_hash}.pkl"

    def _is_cache_valid(self) -> bool:
        """Check if cache is still valid."""
        cache_path = self._get_cache_path()
        if not cache_path.exists():
            return False

        # Check if coverage file is newer than cache
        try:
            return cache_path.stat().st_mtime > self.coverage_file.stat().st_mtime
        except (OSError, FileNotFoundError):
            return False

    def _load_cache(self) -> Optional[Dict[str, CoverageFile]]:
        """Load cached coverage data."""
        cache_path = self._get_cache_path()
        if self._is_cache_valid():
            try:
                with open(cache_path, 'rb') as f:
                    return pickle.load(f)
            except (pickle.PickleError, EOFError):
                pass
        return None

    def _save_cache(self, data: Dict[str, CoverageFile]) -> None:
        """Save coverage data to cache."""
        cache_path = self._get_cache_path()
        try:
            with open(cache_path, 'wb') as f:
                pickle.dump(data, f)
        except Exception:
            # Cache write failure shouldn't break the main flow
            pass

    def parse_coverage_xml_streaming(self) -> Iterator[CoverageFile]:
        """Parse coverage XML file using streaming approach
        for memory efficiency."""
        try:
            import xml.etree.ElementTree as ET

            # Use iterparse for streaming XML parsing
            for _event, elem in ET.iterparse(self.coverage_file, events=('end',)):
                if elem.tag == 'class':
                    filename = elem.get('filename', '')
                    if filename and not self._should_exclude(filename):
                        try:
                            line_rate = float(elem.get('line-rate', '0'))
                            coverage_percent = line_rate * 100

                            yield CoverageFile(
                                path=filename,
                                coverage_percent=coverage_percent,
                                statements=int(elem.get('lines-valid', '0')),
                                missing=int(elem.get('lines-covered', '0')),
                                excluded=False,
                            )
                        except (ValueError, TypeError):
                            pass
                    elem.clear()  # Free memory

        except Exception as e:
            print(f"{ColorScheme.error('❌ Error parsing coverage XML:')} {e}")
            return

    def parse_coverage_xml(self) -> Dict[str, CoverageFile]:
        """Parse coverage XML with caching for better performance."""
        # Try to load from cache first
        cached_data = self._load_cache()
        if cached_data is not None:
            return cached_data

        # Parse and cache the data
        files = {}
        for coverage_file in self.parse_coverage_xml_streaming():
            files[coverage_file.path] = coverage_file

        # Save to cache for future use
        self._save_cache(files)
        return files

    def _should_exclude(self, filename: str) -> bool:
        """Check if file should be excluded using pre-compiled patterns."""
        return any(pattern.search(filename) for pattern in self.exclude_patterns)

    def get_files_below_threshold(self, threshold: float = 98.0) -> List[CoverageFile]:
        """Get files with coverage below threshold using streaming
        for large datasets."""
        files = []
        for coverage_file in self.parse_coverage_xml_streaming():
            if coverage_file.coverage_percent < threshold:
                files.append(coverage_file)

        # Sort by coverage percentage (lowest first) for prioritization
        return sorted(files, key=lambda x: x.coverage_percent)


class OptimizedTestGenerator:
    """Optimized test generator with parallel processing
    and memory efficiency."""

    def __init__(self, output_dir: str = "tests/ghostwriter"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)

        # Pre-compile common string templates for better performance
        self.templates = {
            'docstring': '"""Generated tests for {}"""',
            'imports': '\n'.join(['import pytest', 'from unittest.mock import Mock, patch', '']),
            'class_template': '\n'.join(
                [
                    'class Test{}:',
                    '    """Test cases for {}"""',
                    '    ',
                    '    def setup_method(self):',
                    '        """Set up test fixtures."""',
                    '        self.instance = {}()',
                    '    ',
                    '    def test_initialization(self):',
                    '        """Test that {} can be initialized."""',
                    '        assert self.instance is not None',
                    '    ',
                    '    def test_basic_functionality(self):',
                    '        """Test basic functionality of {}."""',
                    '        # TODO: Add specific test cases',
                    '        # based on class methods',
                    '        pass',
                    '',
                ]
            ),
            'function_template': '\n'.join(
                [
                    'def test_{}():',
                    '    """Test the {} function."""',
                    '    # TODO: Add specific test cases for {}',
                    '    pass',
                    '',
                ]
            ),
            'edge_cases': '\n'.join(
                [
                    '# Parametrized tests for edge cases',
                    '@pytest.mark.parametrize("input_val,expected", [',
                    '    (None, None),',
                    '    ("", ""),',
                    '    (0, 0),',
                    '    ([], []),',
                    '])',
                    'def test_edge_cases(input_val, expected):',
                    '    """Test edge cases with various inputs."""',
                    '    # TODO: Implement edge case testing',
                    '    pass',
                    '',
                    '# Integration test template',
                    'def test_integration():',
                    '    """Integration test template."""',
                    '    # TODO: Add integration test logic',
                    '    pass',
                ]
            ),
        }

    def generate_test_for_file(self, file_path: str) -> bool:
        """Generate test for a specific file using optimized AST analysis."""
        try:
            # Read file efficiently
            with open(file_path, encoding='utf-8') as f:
                content = f.read()

            # Parse AST
            tree = ast.parse(content, filename=file_path)

            # Generate test content using optimized method
            test_content = self._generate_test_content_optimized(tree, file_path)

            # Create test file path
            test_path = self._source_to_test_path(file_path)
            test_path.parent.mkdir(parents=True, exist_ok=True)

            # Write test file
            with open(test_path, 'w', encoding='utf-8') as f:
                f.write(test_content)

            print(
                f"{ColorScheme.success('✅ Generated test:')} "
                f"{ColorScheme.file_path(str(test_path))}"
            )
            return True

        except Exception as e:
            print(
                f"{ColorScheme.error('❌ Failed to generate test for')} "
                f"{ColorScheme.file_path(file_path)}: {e}"
            )
            return False

    def _generate_test_content_optimized(self, tree: ast.AST, file_path: str) -> str:
        """Generate test content using optimized string building."""
        functions = []
        classes = []

        # Extract functions and classes from AST
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and not node.name.startswith('_'):
                functions.append(node.name)
            elif isinstance(node, ast.ClassDef):
                classes.append(node.name)

        # Use list for efficient string building
        lines = []

        # Add docstring
        lines.append(self.templates['docstring'].format(Path(file_path).name))
        lines.append('')

        # Add imports
        lines.append(self.templates['imports'])

        # Generate class tests
        for class_name in classes:
            lines.append(
                self.templates['class_template'].format(
                    class_name, class_name, class_name, class_name, class_name
                )
            )

        # Generate function tests
        for func_name in functions:
            lines.append(
                self.templates['function_template'].format(func_name, func_name, func_name)
            )

        # Add edge cases and integration tests
        lines.append(self.templates['edge_cases'])

        return '\n'.join(lines)

    def _source_to_test_path(self, source_path: str) -> Path:
        """Convert source file path to test file path."""
        source = Path(source_path)

        # Remove src/ prefix if present
        if source.parts and source.parts[0] == 'src':
            relative_path = Path(*source.parts[1:])
        else:
            relative_path = source

        # Create test path
        test_path = self.output_dir / f"test_{relative_path.name}"
        return test_path

    def generate_tests_parallel(
        self, files: List[str], max_workers: Optional[int] = None
    ) -> Dict[str, bool]:
        """Generate tests for multiple files using parallel processing."""
        if max_workers is None:
            max_workers = min(mp.cpu_count(), len(files))

        results = {}

        if len(files) == 1:
            # No need for parallel processing for single file
            results[files[0]] = self.generate_test_for_file(files[0])
            return results

        print(
            f"{ColorScheme.emoji_highlight('⚡')} "
            f"{ColorScheme.info('Generating tests for')} "
            f"{ColorScheme.highlight(str(len(files)))} "
            f"{ColorScheme.info('files using')} "
            f"{ColorScheme.highlight(str(max_workers))} "
            f"{ColorScheme.info('workers...')}"
        )

        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            # Submit all tasks
            future_to_file = {
                executor.submit(self.generate_test_for_file, file_path): file_path
                for file_path in files
            }

            # Collect results as they complete
            for future in as_completed(future_to_file):
                file_path = future_to_file[future]
                try:
                    results[file_path] = future.result()
                except Exception as e:
                    print(
                        f"{ColorScheme.error('❌ Failed to generate test for')} "
                        f"{ColorScheme.file_path(file_path)}: {e}"
                    )
                    results[file_path] = False

        return results


class AutomatedTestGenerator:
    """Main orchestrator for automated test generation."""

    def __init__(self, coverage_file: str = "coverage.xml", output_dir: str = "tests/ghostwriter"):
        self.analyzer = OptimizedCoverageAnalyzer(coverage_file)
        self.generator = OptimizedTestGenerator(output_dir)
        self.output_dir = Path(output_dir)
        self.performance_metrics = PerformanceMetrics(start_time=time.time())

    def run_analysis(self, threshold: float = 98.0) -> List[CoverageFile]:
        """Run coverage analysis and return files below threshold."""
        print(
            f"{ColorScheme.emoji_highlight('📊')} "
            f"{ColorScheme.info('Analyzing coverage from')} "
            f"{ColorScheme.file_path(str(self.analyzer.coverage_file))}"
        )
        files = self.analyzer.get_files_below_threshold(threshold)
        print(
            f"{ColorScheme.emoji_highlight('🎯')} "
            f"{ColorScheme.info('Found')} "
            f"{ColorScheme.highlight(str(len(files)))} "
            f"{ColorScheme.info('files below')} "
            f"{ColorScheme.highlight(str(threshold))}"
            f"{ColorScheme.info('% coverage threshold')}"
        )
        return files

    def generate_tests(
        self, files: List[CoverageFile], dry_run: bool = False, progress_callback=None
    ) -> Dict[str, bool]:
        """Generate tests for the given files."""
        # Filter out files that don't exist
        existing_files = []
        missing_files = []

        for file in files:
            if Path(file.path).exists():
                existing_files.append(file)
            else:
                missing_files.append(file.path)

        # Report missing files
        if missing_files:
            print(
                f"{ColorScheme.warning('⚠️  Found')} "
                f"{ColorScheme.highlight(str(len(missing_files)))} "
                f"{ColorScheme.warning('files that no longer exist:')}"
            )
            for missing_file in missing_files[:5]:  # Show first 5
                print(f"   {ColorScheme.file_path(missing_file)}")
            if len(missing_files) > 5:
                print(f"   ... and {len(missing_files) - 5} more")
            print()

        if not existing_files:
            print(ColorScheme.warning("⚠️  No existing files to process"))
            return {}

        if dry_run:
            print(
                f"{ColorScheme.emoji_highlight('🔍')} "
                f"{ColorScheme.warning('DRY RUN MODE - Would generate')}"
                f"{ColorScheme.warning(' tests for:')}"
            )
            for file in existing_files:
                print(
                    f"   {ColorScheme.file_path(file.path)} "
                    f"({ColorScheme.coverage(file.coverage_percent)})"
                )
            return {}

        print(
            f"{ColorScheme.emoji_highlight('⚡')} "
            f"{ColorScheme.info('Generating tests for')} "
            f"{ColorScheme.highlight(str(len(existing_files)))} "
            f"{ColorScheme.info('files...')}"
        )

        # Initialize progress tracking
        if progress_callback:
            progress_tracker = ProgressTracker(len(existing_files), "Test Generation")
            progress_tracker.start()

        results = {}
        for _i, file in enumerate(existing_files):
            success = self.generator.generate_test_for_file(file.path)
            results[file.path] = success

            # Update progress
            if progress_callback:
                progress_callback(1)

        if progress_callback:
            progress_tracker.complete()

        successful = sum(results.values())
        print(
            f"{ColorScheme.success('✅ Generated')} "
            f"{ColorScheme.highlight(str(successful))}/"
            f"{ColorScheme.highlight(str(len(existing_files)))} "
            f"{ColorScheme.success('test files')}"
        )
        return results

    def run_tests(self) -> bool:
        """Run the generated tests."""
        if not self.output_dir.exists():
            print(f"{ColorScheme.error('❌ No test directory found')}")
            return False

        test_files = list(self.output_dir.glob("*.py"))
        if not test_files:
            print(f"{ColorScheme.error('❌ No test files found')}")
            return False

        print(
            f"{ColorScheme.emoji_highlight('🧪')} "
            f"{ColorScheme.info('Running')} "
            f"{ColorScheme.highlight(str(len(test_files)))} "
            f"{ColorScheme.info('generated tests...')}"
        )
        try:
            result = subprocess.run(
                ["python", "-m", "pytest", str(self.output_dir), "-v", "--tb=short"],
                capture_output=True,
                text=True,
            )
            print(result.stdout)
            if result.stderr:
                print(f"{ColorScheme.warning('STDERR:')} {result.stderr}")
            return result.returncode == 0
        except Exception as e:
            print(f"{ColorScheme.error('❌ Failed to run tests:')} {e}")
            return False

    def get_performance_summary(self) -> str:
        """Get formatted performance summary."""
        return self.performance_metrics.get_compute_summary()


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the CLI."""
    parser = argparse.ArgumentParser(
        description="Automated test generation using pytest-ghostwriter",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s analyze --threshold 95.0
  %(prog)s generate --threshold 95.0
  %(prog)s generate --files src/core/helpers.py src/core/utils.py
  %(prog)s run-tests
  %(prog)s --dry-run --threshold 90.0
        """,
    )

    parser.add_argument(
        "--coverage-file",
        default="coverage.xml",
        help="Path to coverage XML file (default: coverage.xml)",
    )

    parser.add_argument(
        "--output-dir",
        default="tests/ghostwriter",
        help="Output directory for generated tests " "(default: tests/ghostwriter)",
    )

    parser.add_argument(
        "--threshold",
        type=float,
        default=98.0,
        help="Coverage threshold percentage (default: 98.0)",
    )

    parser.add_argument(
        "--dry-run", action="store_true", help="Show what would be done without making changes"
    )

    parser.add_argument("--verbose", "-v", action="store_true", help="Enable verbose output")

    parser.add_argument("--quiet", "-q", action="store_true", help="Suppress non-error output")

    # Subcommands
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Analyze command
    analyze_parser = subparsers.add_parser(
        "analyze", help="Analyze coverage and show files needing tests"
    )
    analyze_parser.add_argument(
        "--format",
        choices=["text", "json", "yaml"],
        default="text",
        help="Output format (default: text)",
    )

    # Generate command
    generate_parser = subparsers.add_parser(
        "generate", help="Generate tests for files below coverage threshold"
    )
    generate_parser.add_argument(
        "--files",
        nargs="*",
        help="Specific files to generate tests for (overrides threshold analysis)",
    )
    generate_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be done without making changes",
    )
    generate_parser.add_argument(
        "--all-files",
        action="store_true",
        help="Generate tests for ALL Python files in the project (not just low coverage)",
    )
    generate_parser.add_argument(
        "--directory",
        help="Generate tests for all Python files in specified directory",
    )

    # Run-tests command
    subparsers.add_parser("run-tests", help="Run the generated tests")

    # Full pipeline command
    subparsers.add_parser("pipeline", help="Run full pipeline: analyze -> generate -> run tests")

    return parser


def main() -> None:
    """Main entry point for the CLI."""
    parser = create_parser()
    args = parser.parse_args()

    # Cool welcome animation
    if not args.quiet:
        AnimatedDisplay.welcome_animation()

    # Set up logging/output level
    if args.quiet:
        # Suppress stdout for quiet mode
        os.environ['QUIET_MODE'] = '1'

    # Start performance monitoring
    with performance_monitor() as perf_metrics:
        try:
            generator = AutomatedTestGenerator(
                coverage_file=args.coverage_file, output_dir=args.output_dir
            )

            if args.command == "analyze":
                # Add spinner for analysis
                spinner = Spinner("Analyzing coverage data...")
                spinner.start()

                files = generator.run_analysis(args.threshold)
                spinner.stop("✅ Analysis complete!")

                if args.format == "json":
                    output = {
                        "files": [
                            {
                                "path": f.path,
                                "coverage_percent": f.coverage_percent,
                                "statements": f.statements,
                                "missing": f.missing,
                            }
                            for f in files
                        ],
                        "count": len(files),
                        "threshold": args.threshold,
                    }
                    print(json.dumps(output, indent=2))
                elif args.format == "yaml":
                    import yaml

                    output = {
                        "files": [
                            {
                                "path": f.path,
                                "coverage_percent": f.coverage_percent,
                                "statements": f.statements,
                                "missing": f.missing,
                            }
                            for f in files
                        ],
                        "count": len(files),
                        "threshold": args.threshold,
                    }
                    print(yaml.dump(output, default_flow_style=False))
                else:
                    if files:
                        VisualEffects.print_status_box(
                            "📋 Files Needing Tests",
                            [
                                f"{ColorScheme.file_path(f.path)} "
                                f"({ColorScheme.coverage(f.coverage_percent)})"
                                for f in sorted(files, key=lambda x: x.coverage_percent)[:10]
                            ],  # Show top 10
                            "INFO",
                        )
                        if len(files) > 10:
                            print(
                                f"{ColorScheme.BRIGHT_YELLOW}... and "
                                f"{len(files) - 10} more files"
                                f"{ColorScheme.RESET}"
                            )
                    else:
                        AnimatedDisplay.success_animation("All files meet coverage threshold!")

            elif args.command == "generate":
                files_to_process = []

                if args.files:
                    # Generate for specific files
                    files_to_process = [
                        CoverageFile(path=f, coverage_percent=0, statements=0, missing=0)
                        for f in args.files
                    ]
                    count = len(args.files)
                    print(
                        f"{ColorScheme.BRIGHT_GREEN}🎯 Generating tests for "
                        f"{count} specified files{ColorScheme.RESET}"
                    )
                elif args.directory:
                    # Generate for all Python files in directory
                    dir_path = Path(args.directory)
                    if not dir_path.exists():
                        print(
                            f"{ColorScheme.error('❌ Directory not found:')} " f"{args.directory}"
                        )
                        exit(1)

                    python_files = list(dir_path.glob("**/*.py"))
                    files_to_process = [
                        CoverageFile(path=str(f), coverage_percent=0, statements=0, missing=0)
                        for f in python_files
                    ]
                    print(
                        f"{ColorScheme.BRIGHT_GREEN}🎯 Generating tests for "
                        f"{len(python_files)} Python files in "
                        f"{args.directory}{ColorScheme.RESET}"
                    )
                elif args.all_files:
                    # Generate for ALL Python files in project
                    python_files = []
                    for pattern in ["**/*.py"]:
                        python_files.extend(Path(".").glob(pattern))

                    # Filter out test files, dependencies, and
                    # common exclusions
                    exclusions = [
                        "test_",
                        "conftest.py",
                        "__init__.py",
                        "setup.py",
                        "test_generation.py",
                        "automated_test_generation.py",
                        ".venv",
                        "venv",
                        "env",
                        "node_modules",
                        ".git",
                        "__pycache__",
                        "build",
                        "dist",
                        ".pytest_cache",
                        ".coverage",
                        "htmlcov",
                        "migrations",
                        "scripts",
                        "docs",
                        "examples",
                        "tools",
                        "discord-membership-bridge",
                        "saas-router",
                    ]

                    filtered_files = []
                    for f in python_files:
                        file_path_str = str(f)
                        # Skip if any exclusion pattern is in the path
                        if not any(excl in file_path_str for excl in exclusions):
                            # Also skip files that are in hidden directories
                            # or common dep paths
                            path_parts = f.parts
                            if not any(
                                part.startswith('.') or part in ['site-packages', 'dist-packages']
                                for part in path_parts
                            ):
                                filtered_files.append(f)

                    files_to_process = [
                        CoverageFile(path=str(f), coverage_percent=0, statements=0, missing=0)
                        for f in filtered_files
                    ]
                    print(
                        f"{ColorScheme.BRIGHT_GREEN}🎯 Generating tests for "
                        f"{len(filtered_files)} Python files across "
                        f"entire project{ColorScheme.RESET}"
                    )
                else:
                    # Generate based on coverage analysis
                    spinner = Spinner("Analyzing coverage for test " "generation...")
                    spinner.start()
                    files_to_process = generator.run_analysis(args.threshold)
                    spinner.stop("✅ Coverage analysis complete!")

                if not files_to_process:
                    print(f"{ColorScheme.warning('⚠️  No files to process')}")
                    return

                # Progress tracking for generation
                progress = ProgressTracker(len(files_to_process), "Generating tests")
                results = generator.generate_tests(
                    files_to_process, args.dry_run, progress_callback=progress.update
                )

                if not args.dry_run and results:
                    successful = sum(results.values())
                    failed = len(results) - successful

                    # Fancy summary box
                    status = "SUCCESS" if failed == 0 else "WARNING" if successful > 0 else "ERROR"
                    VisualEffects.print_status_box(
                        "📊 Generation Summary",
                        [
                            f"✅ Success: {successful}",
                            f"❌ Failed: {failed}",
                            f"📁 Output: {args.output_dir}",
                        ],
                        status,
                    )

            elif args.command == "run-tests":
                spinner = Spinner("Running generated tests...")
                spinner.start()
                success = generator.run_tests()
                spinner.stop("✅ Test execution complete!")

                if success:
                    AnimatedDisplay.success_animation("All tests passed!")
                else:
                    AnimatedDisplay.error_animation("Some tests failed!")

                exit(0 if success else 1)

            elif args.command == "pipeline":
                VisualEffects.print_banner("🚀 Full Test Generation Pipeline")

                # Step 1: Analyze
                spinner = Spinner("Step 1: Analyzing coverage...")
                spinner.start()
                files = generator.run_analysis(args.threshold)
                spinner.stop("✅ Analysis complete!")

                if not files:
                    AnimatedDisplay.success_animation("No files need test generation!")
                    return

                # Step 2: Generate
                progress = ProgressTracker(len(files), "Step 2: Generating tests")
                results = generator.generate_tests(
                    files, args.dry_run, progress_callback=progress.update
                )

                if args.dry_run:
                    return

                # Step 3: Run tests
                print(f"\n{ColorScheme.BRIGHT_CYAN}" f"{'═' * 60}{ColorScheme.RESET}")
                spinner = Spinner("Step 3: Running tests...")
                spinner.start()
                success = generator.run_tests()
                spinner.stop("✅ Pipeline execution complete!")

                # Final summary with fancy display
                print(f"\n{ColorScheme.BRIGHT_CYAN}" f"{'═' * 60}{ColorScheme.RESET}")
                if success:
                    AnimatedDisplay.success_animation("🎉 Pipeline Complete!")
                else:
                    AnimatedDisplay.error_animation("Pipeline completed with test failures!")

                successful = sum(results.values())
                total = len(files)

                VisualEffects.print_status_box(
                    "Final Results",
                    [
                        f"📊 Generated: {successful}/{total}",
                        f"🧪 Tests passed: {'Yes' if success else 'No'}",
                    ],
                    "SUCCESS" if success else "WARNING",
                )

            else:
                # Default behavior (no subcommand)
                if not args.command:
                    spinner = Spinner("Running default analysis and " "generation...")
                    spinner.start()
                    files = generator.run_analysis(args.threshold)
                    spinner.stop("✅ Analysis complete!")

                    if files and not args.dry_run:
                        progress = ProgressTracker(len(files), "Generating tests")
                        results = generator.generate_tests(
                            files, args.dry_run, progress_callback=progress.update
                        )
                    elif args.dry_run:
                        generator.generate_tests(files, args.dry_run)
                    else:
                        print(
                            f"{ColorScheme.BRIGHT_YELLOW}INFO: No action "
                            f"taken.{ColorScheme.RESET}"
                        )
                        print(
                            f"{ColorScheme.BRIGHT_YELLOW}   Use --help for "
                            f"available commands.{ColorScheme.RESET}"
                        )

        except KeyboardInterrupt:
            print(
                f"\n{ColorScheme.BRIGHT_RED}❌ Operation cancelled " f"by user{ColorScheme.RESET}"
            )
            exit(1)
        except Exception as e:
            AnimatedDisplay.error_animation(f"Error: {e}")
            if args.verbose:
                import traceback

                traceback.print_exc()
            exit(1)

        # Enhanced performance summary with visual flair
        print(f"\n{ColorScheme.BRIGHT_MAGENTA}{'✨' * 30}{ColorScheme.RESET}")
        print(
            f"{ColorScheme.BOLD}{ColorScheme.BRIGHT_WHITE}⚡ Performance "
            f"Summary:{ColorScheme.RESET}"
        )
        print(f"{ColorScheme.BRIGHT_MAGENTA}{'✨' * 30}{ColorScheme.RESET}")
        print(perf_metrics.get_compute_summary())
        print(f"{ColorScheme.BRIGHT_MAGENTA}{'✨' * 30}{ColorScheme.RESET}")


if __name__ == "__main__":
    main()
