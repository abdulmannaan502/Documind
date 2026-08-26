"""Domain exceptions for authentication. Never carry a password/hash/token."""


class DuplicateEmailError(Exception):
    pass


class InvalidCredentialsError(Exception):
    """Deliberately generic — used for both 'no such user' and 'wrong
    password' so a login failure never reveals which one happened."""


class InactiveUserError(Exception):
    pass


class WeakPasswordError(Exception):
    pass
