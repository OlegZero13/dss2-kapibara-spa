import hmac
import re
import secrets

ADJECTIVES = [
    "SWIFT", "SLEEPY", "MIGHTY", "FUZZY", "BRAVE", "SNEAKY", "JOLLY", "GOLDEN",
    "LUCKY", "CRISPY", "WOBBLY", "COSMIC", "HUMBLE", "ROYAL", "SPICY", "DREAMY",
    "NOBLE", "CHEEKY", "FANCY", "GRUMPY", "ZESTY", "BREEZY", "DIZZY", "STURDY",
]

NOUNS = [
    "BEAVER", "OTTER", "WALRUS", "PENGUIN", "BADGER", "LLAMA", "PELICAN", "HEDGEHOG",
    "MOOSE", "PANDA", "TOUCAN", "IGUANA", "FERRET", "NARWHAL", "WOMBAT", "LOBSTER",
    "GECKO", "BISON", "FALCON", "MARMOT", "ALPACA", "OCTOPUS", "PUFFIN", "KOALA",
]

_rng = secrets.SystemRandom()


def new_code() -> str:
    return f"{_rng.choice(ADJECTIVES)}-{_rng.choice(NOUNS)}-{_rng.randint(10, 99)}"


def normalize(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def matches(submitted: str, code: str) -> bool:
    return hmac.compare_digest(normalize(submitted).encode(), normalize(code).encode())


def parts(code: str) -> list[str]:
    return code.split("-")


def redact(text: str, code: str) -> str:
    return text.replace(code, "[SECRET]")
