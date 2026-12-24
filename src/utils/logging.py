import logging

logger = logging.getLogger("transmission-discord-bot")
# Library messages may include command arguments, RPC payloads or HTTP errors.
library_logger = logging.getLogger("bot.dependencies")
library_logger.propagate = False
library_logger.addHandler(logging.NullHandler())


def setup_logging():
    logging.basicConfig(handlers=[logging.NullHandler()], force=True)
    logger.propagate = False
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(console)
