import re

MAX_DESTINATION_LENGTH = 255
COMPONENT = re.compile(r"[\w-](?:[\w. -]*[\w-])?")


def normalize_destination(value: object) -> str | None:
    """Parse a Transmission path without consulting either filesystem."""
    if not isinstance(value, str) or len(value) > MAX_DESTINATION_LENGTH:
        return None

    # Only trim ordinary spaces and a trailing slash. Never resolve dot segments,
    # decode escapes or convert Windows paths into a different destination.
    path = value.strip(" ").removesuffix("/")
    if not path.startswith("/") or not all(
        COMPONENT.fullmatch(part) for part in path[1:].split("/")
    ):
        return None
    return path
