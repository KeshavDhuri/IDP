"""
Structured Application Logging Infrastructure.
Configures formatted console and file loggers with stage and duration tracking.
"""
import logging
import sys
from typing import Optional


class CustomColorFormatter(logging.Formatter):
    """
    Console log formatter that colorizes log levels for easier debugging in development.
    """
    # ANSI escape codes for colors
    GREY = "\x1b[38;20m"
    BLUE = "\x1b[34;20m"
    YELLOW = "\x1b[33;20m"
    RED = "\x1b[31;20m"
    BOLD_RED = "\x1b[31;1m"
    CYAN = "\x1b[36;20m"
    RESET = "\x1b[0m"

    FORMAT_TEMPLATE = (
        "%(asctime)s | %(levelname)-8s | %(name)s:%(funcName)s:%(lineno)d - %(message)s"
    )

    FORMATS = {
        logging.DEBUG: CYAN + FORMAT_TEMPLATE + RESET,
        logging.INFO: BLUE + FORMAT_TEMPLATE + RESET,
        logging.WARNING: YELLOW + FORMAT_TEMPLATE + RESET,
        logging.ERROR: RED + FORMAT_TEMPLATE + RESET,
        logging.CRITICAL: BOLD_RED + FORMAT_TEMPLATE + RESET,
    }

    def format(self, record: logging.LogRecord) -> str:
        log_fmt = self.FORMATS.get(record.levelno, self.FORMAT_TEMPLATE)
        formatter = logging.Formatter(log_fmt, datefmt="%Y-%m-%d %H:%M:%S")
        return formatter.format(record)


def setup_logging(debug: bool = True, log_level: Optional[int] = None) -> logging.Logger:
    """
    Initializes the root logger with clean formatting.
    """
    level = log_level or (logging.DEBUG if debug else logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Remove any existing handlers to prevent duplicate logs
    if root_logger.hasHandlers():
        root_logger.handlers.clear()

    # Create console handler with our custom color formatter
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(CustomColorFormatter())
    root_logger.addHandler(console_handler)

    # Suppress overly chatty third-party loggers
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)
    logging.getLogger("multipart").setLevel(logging.WARNING)

    logger = logging.getLogger("idp.system")
    logger.info("Logging infrastructure initialized successfully (Level: %s)", logging.getLevelName(level))
    return logger


def get_logger(name: str) -> logging.Logger:
    """
    Utility helper to get a named logger child under the 'idp' namespace.
    Usage:
        logger = get_logger(__name__)
    """
    return logging.getLogger(f"idp.{name}")
